import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_router/jaspr_router.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_collection_api.dart'
    show
        ReportEligibilitySnapshot,
        Stage5CollectionCodes,
        Stage5ReportEligibilityApi;
import 'package:sitewise_jaspr_web/features/recommendations/application/full_analysis_format.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';
import 'assessment_report_selector_page.dart';
import 'report_action.dart'
    show
        ReportAction,
        ReportActionFacts,
        deriveReportAction,
        reportActionFactsFromEligibilityPayload;

/// The gate that now opens at `/entrepreneur/cafe-report`.
///
/// It renders the approved "Select Assessment to View Report" screen inside the
/// existing [AppLayout] (which supplies the top navigation and the signed-in
/// shell — this page adds no sidebar, root or auth bootstrap of its own).
///
/// Choosing a row hands off to the existing location ReportPage at
/// `/entrepreneur/report?id=<property_id>`, as assessment history already does.
/// The separate R01–R12 research-report admission route is not this report.
///
/// The list is read from `GET /api/v1/assessments/me` on every visit — the same
/// endpoint the assessment-history page uses — so nothing here is seeded from
/// demonstration data. Report actions are then read one-by-one from the
/// authoritative `GET .../collection/report-eligibility` endpoint; this view
/// never admits evidence, grants authorization or starts a paid generation.
final class _ReportSelectorLoad {
  const _ReportSelectorLoad({
    required this.history,
    required this.actions,
  });

  final ApiResult<AssessmentHistory> history;
  final Map<String, ReportActionFacts> actions;
}

@client
class AssessmentReportSelectorView extends StatefulComponent {
  const AssessmentReportSelectorView({super.key});

  @override
  State<AssessmentReportSelectorView> createState() =>
      _AssessmentReportSelectorViewState();
}

class _AssessmentReportSelectorViewState
    extends State<AssessmentReportSelectorView> {
  static const _api = AssessmentApi();
  static const _eligibilityApi = Stage5ReportEligibilityApi();

  void _assessmentChanged() {
    if (mounted) _reload();
  }

  @override
  void initState() {
    super.initState();
    AssessmentChangeBus.instance.attachAll(_assessmentChanged);
  }

  @override
  void dispose() {
    AssessmentChangeBus.instance.detachAll(_assessmentChanged);
    super.dispose();
  }

  late Future<_ReportSelectorLoad> _future = _load();

  void _reload() => setState(() => _future = _load());

  Future<_ReportSelectorLoad> _load() async {
    final history = await _api.history();
    final records = history.value?.items ?? const <AssessmentRecord>[];
    final actions = <String, ReportActionFacts>{};
    // Sequential and read-only: the eligibility endpoint is authoritative and
    // this page must not fan out paid or state-changing requests.
    for (final record in records) {
      final result = await _eligibilityApi.read(
        assessmentId: record.assessmentId,
      );
      actions[record.assessmentId] = _reportActionFacts(result);
    }
    return _ReportSelectorLoad(history: history, actions: actions);
  }

  /// Translates one authoritative read into state-machine facts.
  ///
  /// A missing campaign means there is nothing published to act on. Any other
  /// failure leaves the page able to re-read status but never to claim an
  /// eligibility decision of its own.
  ReportActionFacts _reportActionFacts(
    ApiResult<ReportEligibilitySnapshot> result,
  ) {
    final value = result.value;
    if (result.ok && value != null) {
      return reportActionFactsFromEligibilityPayload(value.raw);
    }
    if (result.failure?.code == Stage5CollectionCodes.campaignNotFound) {
      return const ReportActionFacts(published: false);
    }
    return const ReportActionFacts(
      published: true,
      eligibilityUnavailable: true,
    );
  }

  @override
  Component build(BuildContext context) {
    return AppLayout(
      role: AppRole.entrepreneur,
      currentRoute: '/entrepreneur/cafe-report',
      title: 'Select assessment to view report',
      // The selector supplies its own breadcrumb, heading and subtitle, so the
      // shell must not print a second copy above it.
      showPageHead: false,
      showBreadcrumbs: false,
      child: FutureBuilder<_ReportSelectorLoad>(
        future: _future,
        builder: (context, snapshot) {
          if (snapshot.connectionState != ConnectionState.done) {
            return const SectionCard(
              title: 'Loading your assessments',
              child: Skeleton(variant: 'row', count: 5),
            );
          }

          final load = snapshot.data;
          final result = load?.history;
          if (result == null || !result.ok) {
            return EmptyState(
              title: 'The assessment list did not load',
              body:
                  result?.failure?.message ??
                  'No response came back from the assessment service.',
              action: ActionButton('Try again', onClick: _reload),
            );
          }

          final items = selectorItemsFrom(
            result.value!.items,
            reportActions: load!.actions,
          );
          if (items.isEmpty) {
            // Same honest empty state as the report directory: no assessment
            // is invented here, but the reader gets a real next step instead
            // of a dead end — the workspace is where assessments are created.
            return EmptyState(
              title: 'No assessments yet',
              body:
                  'Assessments saved to your account appear here with the '
                  'report that belongs to each one. Complete an assessment '
                  'and its report view will open from this page.',
              action: ActionLink(
                'Start an assessment',
                href: '/entrepreneur/assessments',
                variant: 'primary',
              ),
            );
          }

          return AssessmentReportSelectorPage(
            assessments: items,
            // The hand-off the whole gate exists for: back to the original page.
            onViewReport: (assessmentId) {
              final href = assessmentReportHref(
                result.value!.items,
                assessmentId,
              );
              if (href != null) context.push(href);
            },
            // Set Respondent Target navigates to the saved Stage 5 control;
            // it does not write a target from this list.
            onSetTarget: (assessmentId) {
              final href = respondentTargetHref(
                result.value!.items,
                assessmentId,
              );
              if (href != null) context.push(href);
            },
            // Check Status / Retry Status only repeat the authoritative GET.
            onCheckStatus: (_) => _reload(),
            // A rental row opens that listing's detail page — the only
            // per-rental screen this app has. `View all rental details` has no
            // aggregate route, so it stays disabled rather than inventing one.
            onViewRental: (assessmentId, rentalId) => context.push(
              '/entrepreneur/property-detail?id=${Uri.encodeQueryComponent(rentalId)}',
            ),
          );
        },
      ),
    );
  }
}

/// Resolve the selected owned record to the standalone assessment report.
///
/// This used to hand back `/entrepreneur/report?id=<property_id>` — the property
/// location report. The gate is called "Select assessment" and its rows are
/// assessments, so handing the reader a different document (one that has no
/// findings, no question decisions and no questionnaire coverage) made the
/// selection look like it had been ignored. The report route is now addressed by
/// the assessment's own id.
///
/// Returns `null` when the id is not exactly one of the caller's own records:
/// the route would otherwise resolve nothing and render its failure state, which
/// reads as "your report is broken" rather than "that row is not yours".
String? assessmentReportHref(
  List<AssessmentRecord> records,
  String assessmentId,
) {
  final matches = records.where((r) => r.assessmentId == assessmentId).toList();
  if (matches.length != 1 || matches.single.assessmentId.isEmpty) return null;
  return '/entrepreneur/assessment-report'
      '?assessment=${Uri.encodeQueryComponent(matches.single.assessmentId)}';
}

/// Opens Stage 5 of the owning assessment's workspace, where the respondent
/// target is saved through its own governed endpoint.
///
/// The selector only navigates. It never writes a target and never infers one.
String? respondentTargetHref(
  List<AssessmentRecord> records,
  String assessmentId,
) {
  final matches = records.where((r) => r.assessmentId == assessmentId).toList();
  if (matches.length != 1 || matches.single.propertyId.isEmpty) return null;
  return '/entrepreneur/assessments'
      '?id=${Uri.encodeQueryComponent(matches.single.propertyId)}'
      '&stage=assessment_report';
}

/// Projects the API's assessment records onto the selector's read model.
///
/// Every value comes from the record the server returned:
///
///   * the three participation counters (`respondentCount`, `responseCount`,
///     `externalSourceCount`) pass straight through from the parsed record —
///     they are null when the backend response does not carry them, and the
///     page renders "—" for null. They are never coerced to 0, which would
///     read as "zero were recorded";
///   * report access is taken from the server's `report_access` facts — the
///     snapshot, page-accessibility and release flags are read separately, so
///     "a frozen report exists" and "the report can be opened" cannot be
///     confused — and never guessed from the client;
///   * the context-sensitive [ReportActionFacts] are passed in unchanged from
///     the report-eligibility endpoint. When absent, the page keeps the legacy
///     read-model behaviour instead of inventing a new gate.
List<AssessmentListItem> selectorItemsFrom(
  List<AssessmentRecord> records, {
  Map<String, ReportActionFacts> reportActions = const {},
}) => [
  for (final record in records)
    _selectorItem(
      record,
      reportAction: reportActions[record.assessmentId] == null
          ? null
          : deriveReportAction(reportActions[record.assessmentId]!),
    ),
];

AssessmentListItem _selectorItem(
  AssessmentRecord record, {
  ReportAction? reportAction,
}) {
  final property = record.property;
  final updated = record.updatedAt;
  final created = record.createdAt;
  final stage = record.stageByKey(record.currentStageKey);
  final requirementsSaved = record.requirementsVersion > 0;

  return AssessmentListItem(
    id: record.assessmentId,
    businessName: property?.title ?? 'Property ${record.propertyId}',
    status: record.isCompleted
        ? AssessmentStatus.completed
        : AssessmentStatus.inProgress,
    updatedAtUtc:
        DateTime.tryParse(updated ?? '')?.toUtc() ??
        DateTime.fromMillisecondsSinceEpoch(0, isUtc: true),
    updatedAtLabel: _dayLabel(updated),
    createdAtLabel: _dayLabel(created),
    // These rows come from `/assessments/me`, so the reader is the owner.
    createdByLabel: 'Your account',
    // The server sends the stage *key* and its own title; the reader-facing
    // name comes from `stage_labels.dart`, so the dashboard card cannot print
    // "Location evidence" while the workspace stepper says "Research
    // Objectives" for the same step.
    currentStageLabel: stage == null
        ? stageDisplayLabel(record.currentStageKey, record.currentStageKey)
        : stageDisplayLabel(stage.key, stage.title),
    completedStages: record.completedStages,
    totalStages: record.totalStages,
    progressPercent: record.progressPercent,
    // A saved business-requirements payload is the one profile this workflow
    // stores; nothing else is counted here.
    businessProfileCount: requirementsSaved ? 1 : 0,
    // Counts come from the record when the backend provides them; when the
    // deployed API omits the fields the parser yields null and the tiles
    // render "—" — never a fabricated 0.
    respondentCount: record.respondentCount,
    responseCount: record.responseCount,
    externalSourceCount: record.externalSourceCount,
    reportAccess: _reportAccess(record),
    reportAction: reportAction,
    selectedRentals: property == null
        ? const []
        : [
            RentalSelectionSummary(
              // The catalogue id, so a rental row can open its detail page.
              id: property.id,
              title: property.title,
              locality: _localityOf(property),
              areaLabel: property.sizeSqft > 0
                  ? '${faNum(property.sizeSqft)} sq ft'
                  : 'Not recorded',
              monthlyRentLabel: property.rentalRm > 0
                  ? property.rentalDisplay
                  : 'Not recorded',
              availabilityLabel: _orNotRecorded(property.availability),
              thumbnailUrl: property.imageUrl,
            ),
          ],
  );
}

/// Access is derived from what the server reported, not from progress alone.
/// These are location-report flags, not scientific or A10 research admission.
///
///   * `admitted` — a frozen report document exists (`snapshot_persisted`);
///   * `draftPreview` — no frozen document, but the report route can render
///     this record (`page_accessible`), so the composed read-only report is
///     reachable and is labelled as a preview;
///   * `unavailable` — the record has no report subject yet, so there is
///     nothing to open. The backend independently re-authorizes every report
///     read, so this label only decides which button state the screen shows.
///
/// `page_accessible` is what makes the report reachable. Gating the button on
/// `snapshot_persisted` instead made the report unreachable for every record:
/// the report-page workflow composes the nine sections on read and never
/// writes `report_generated_at`, so that flag is false across the whole
/// assessment table.
ReportAccess _reportAccess(AssessmentRecord record) {
  if (record.reportSnapshotPersisted) return ReportAccess.admitted;
  if (record.reportPageAccessible) return ReportAccess.draftPreview;
  return ReportAccess.unavailable;
}

String _localityOf(CommercialProperty property) {
  final city = property.city.trim();
  final state = property.state.trim();
  if (city.isEmpty) return state.isEmpty ? 'Not recorded' : state;
  if (state.isEmpty || state == city) return city;
  return '$city, $state';
}

String _orNotRecorded(String? value) {
  final text = value?.trim() ?? '';
  return text.isEmpty ? 'Not recorded' : text;
}

const _monthNames = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/// `12 Nov 2026` in local time, or "Not recorded" — never a wrong date.
String _dayLabel(String? iso) {
  final parsed = iso == null ? null : DateTime.tryParse(iso);
  if (parsed == null) return 'Not recorded';
  final local = parsed.toLocal();
  return '${local.day} ${_monthNames[local.month - 1]} ${local.year}';
}
