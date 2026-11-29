import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';

/// Read-only report directory for the signed-in entrepreneur.
///
/// The existing `/entrepreneur/report?id=...` is a property-specific report;
/// a top-level navbar link cannot use that route without a property id.
/// This page lists only real persisted assessments, and enables the report
/// link when the backend says the report page can render the record
/// (`report_access.page_accessible`). It is deliberately not gated on
/// `report_available`: that flag means a frozen snapshot exists, and this
/// workflow composes the report on read, so no record would ever qualify.
@client
class ReportsPage extends StatefulComponent {
  const ReportsPage({super.key});

  @override
  State<ReportsPage> createState() => _ReportsPageState();
}

class _ReportsPageState extends State<ReportsPage> {
  static const _api = AssessmentApi();
  static const _pageSize = 50;

  int _offset = 0;
  late Future<ApiResult<AssessmentHistory>> _future = _load(0);

  static Future<ApiResult<AssessmentHistory>> _load(int offset) =>
      _api.history(limit: _pageSize, offset: offset);

  void _reload([int? offset]) {
    final target = offset ?? _offset;
    setState(() {
      _offset = target;
      _future = _load(target);
    });
  }

  @override
  Component build(BuildContext context) => AppLayout(
    role: AppRole.entrepreneur,
    currentRoute: '/entrepreneur/reports',
    title: 'Reports',
    eyebrow: 'Location intelligence',
    subtitle:
        'Review reports from your saved property assessments, or continue an assessment to generate one.',
    actions: const [
      // The directory is the flat, paginated view of the same records the
      // selector gate presents. Both are reachable; the gate is the sidebar
      // destination because it scopes a report to one assessment before
      // opening it.
      ActionLink(
        'Select assessment',
        href: '/entrepreneur/cafe-report',
        variant: 'secondary',
      ),
    ],
    child: FutureBuilder<ApiResult<AssessmentHistory>>(
      future: _future,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const SectionCard(
            title: 'Loading assessment reports',
            child: Skeleton(variant: 'row', count: 5),
          );
        }
        final result = snapshot.data;
        if (result == null || !result.ok) {
          final failure = result?.failure;
          if (failure?.kind == AssessmentFailureKind.unauthorized) {
            return const EmptyState(
              title: 'Sign in to view reports',
              body: 'Only your own saved assessment reports are shown here.',
              action: ActionLink(
                'Go to sign in',
                href: '/login',
                variant: 'primary',
              ),
            );
          }
          return EmptyState(
            title: 'Reports could not be loaded',
            body: failure?.message ?? 'The assessment service did not respond.',
            action: ActionButton('Try again', onClick: _reload),
          );
        }

        final history = result.value;
        if (history == null || history.items.isEmpty) {
          if (_offset > 0) {
            return EmptyState(
              title: 'No further assessments',
              body: 'This page of the report directory is empty.',
              action: ActionButton('Back to first page', onClick: () => _reload(0)),
            );
          }
          return const EmptyState(
            title: 'No assessments or reports yet',
            body:
                'Start a property assessment. Once a property is selected, its report can be opened '
                'here and composed from the evidence stored for that assessment.',
            action: ActionLink(
              'Start an assessment',
              href: '/entrepreneur/assessments',
              variant: 'primary',
            ),
          );
        }
        return _table(history);
      },
    ),
  );

  Component _table(AssessmentHistory history) {
    // "Openable" is `report_page_accessible`, not "a snapshot was frozen":
    // the report is composed from stored evidence on read, so the frozen-
    // snapshot flag is false for every record and counting it reported zero
    // ready reports on a page where every report opens.
    final openableOnPage = history.items
        .where((x) => x.reportPageAccessible)
        .length;
    final frozenOnPage = history.items
        .where((x) => x.reportSnapshotPersisted)
        .length;
    final remaining = history.total - _offset - history.items.length;
    return div(classes: 'stack stack--md', [
      SectionCard(
        title:
            '$openableOnPage openable on this page'
            '${frozenOnPage > 0 ? ' · $frozenOnPage frozen' : ''}'
            ' · ${history.total} saved assessments',
        flush: true,
        child: div(classes: 'table-scroll', [
          table(classes: 'audit-table', [
            thead([
              tr([
                th([Component.text('Property')]),
                th([Component.text('Assessment')]),
                th([Component.text('Report')]),
                th([Component.text('Action')]),
              ]),
            ]),
            tbody([for (final assessment in history.items) _row(assessment)]),
          ]),
        ]),
      ),
      if (remaining > 0)
        div(classes: 'actions-row', [
          ActionButton(
            'Next ${remaining > _pageSize ? _pageSize : remaining} assessments',
            variant: 'secondary',
            onClick: () => _reload(_offset + _pageSize),
          ),
        ]),
      p(classes: 'disclaimer', [
        Component.text(
          'Opening a report does not create one. The report is composed from the evidence already stored '
          'for the assessment; a section whose source is absent, withheld or not yet authorized says so '
          'in place. A report is listed as "Frozen" only when a persisted snapshot exists.',
        ),
      ]),
    ]);
  }

  Component _row(AssessmentRecord record) {
    final property = record.property;
    final encodedId = Uri.encodeComponent(record.propertyId);
    return tr([
      td([
        span(classes: 'who', [
          Component.text(property?.title ?? 'Property ${record.propertyId}'),
        ]),
        span(classes: 'sub', [
          Component.text(property == null
              ? 'Catalogue property unavailable'
              : '${property.city}, ${property.state}'),
        ]),
      ]),
      td([
        StatusBadge(
          record.isCompleted ? 'Completed' : 'In progress',
          tone: record.isCompleted ? 'success' : 'action',
        ),
      ]),
      td([
        if (record.reportSnapshotPersisted)
          const StatusBadge('Frozen', tone: 'success')
        else if (record.reportPageAccessible)
          const StatusBadge('Composed on open', tone: 'info')
        else
          span(classes: 'small asw-muted', [
            Component.text(
              record.capabilities.report.reason ?? 'Not generated yet',
            ),
          ]),
      ]),
      td([
        if (record.reportPageAccessible)
          AppLink(
            // The assessment report is addressed by assessment id. The property
            // report at `/entrepreneur/report?id=` takes a *property* id and
            // summarises the imported workbook — a different document.
            to:
                '/entrepreneur/assessment-report'
                '?assessment=${Uri.encodeComponent(record.assessmentId)}',
            classes: 'text-action',
            children: [
              Component.text(
                record.reportSnapshotPersisted
                    ? 'View report'
                    : 'Open report',
              ),
            ],
          )
        else
          AppLink(
            to: '/entrepreneur/assessments?id=$encodedId',
            classes: 'text-action',
            children: [Component.text('Continue assessment')],
          ),
      ]),
    ]);
  }
}
