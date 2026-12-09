import 'package:shared_logic/shared_logic.dart' show M2Draft;
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'assessment_api.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

/// Read-only confirmed sources; no inferred catalogue admission or coverage.
class Stage3EvidenceReview {
  final String assessmentId, propertyId;
  final M2Draft? confirmedDraft;
  final Map<String, dynamic>? confirmation, contextStatus;
  final Map<String, dynamic>? restoredReview;
  final EvidencePayload? evidence;
  final List<Map<String, dynamic>>? savedObjectives;
  final List<String> notices;
  const Stage3EvidenceReview({
    required this.assessmentId,
    required this.propertyId,
    this.confirmedDraft,
    this.confirmation,
    this.evidence,
    this.contextStatus,
    this.restoredReview,
    this.savedObjectives,
    this.notices = const [],
  });
  bool get contextCurrent =>
      contextStatus?['status'] == 'PERSISTED' &&
      contextStatus?['source_is_current'] == true;
  bool get knownDeclaration =>
      confirmedDraft != null &&
      confirmation?['assessment_id'] == confirmedDraft!.id &&
      confirmation?['assessment_revision'] == confirmedDraft!.revision &&
      confirmation?['is_current'] != false &&
      confirmedDraft!.data['instrument']?['version_tag'] == 'M2V2-20261122-1';

  String declaration(String key, {String? field}) {
    if (!knownDeclaration) {
      return 'Not available from current confirmed declarations';
    }
    final answer = confirmedDraft!.answers[key];
    if (answer?['answer_state'] != 'ANSWERED') {
      return 'Not reported in an answered declaration';
    }
    dynamic value = answer?['value_json'];
    if (field != null) value = value is Map ? value[field] : null;
    if (value == null || value == '' || value is List && value.isEmpty) {
      return 'Not reported';
    }
    final item = confirmedDraft!.items
        .where((i) => i['item_key'] == key)
        .firstOrNull;
    final options =
        item?['effective_options'] ??
        (item?['option_values'] as Map?)?['options'];
    final labels = <String, String>{
      if (item?['option_labels'] is Map)
        for (final entry in (item!['option_labels'] as Map).entries)
          if (entry.key is String && entry.value is String)
            entry.key as String: entry.value as String,
      if (options is List)
        for (final option in options.whereType<Map>())
          if (option['code'] is String && option['label'] is String)
            option['code'] as String: option['label'] as String,
    };
    String label(dynamic code) =>
        labels['$code'] ?? '$code'.replaceAll('_', ' ').toLowerCase();
    if (value is List) return value.map(label).join(', ');
    if (value is Map) return 'Structured declaration recorded';
    return label(value);
  }

  String get competitorEvidence {
    final matches =
        evidence?.groups
            .expand((g) => g.metrics)
            .where((m) => m.key == 'competitor_count_500m') ??
        const <EvidenceMetric>[];
    for (final metric in matches) {
      final value = metric.value;
      if (evidence?.available == true &&
          metric.isAvailable &&
          value != null &&
          value.isFinite &&
          value >= 0 &&
          value % 1 == 0 &&
          metric.unit == 'count') {
        return '${value.toInt()} mapped F&B outlets within 500 m of the selected property';
      }
    }
    return 'A verified 500 m competitor count is not available';
  }

  String sourceRef(String key) {
    final draft = confirmedDraft, answer = confirmedDraft?.answers[key];
    if (!knownDeclaration || answer == null) {
      return 'No current confirmed source for this field';
    }
    return '$key · answer ${answer['id'] ?? 'reference unavailable'} · revision ${draft!.revision} · confirmation ${confirmation?['id'] ?? 'unavailable'}';
  }
}

/// Existing authenticated GET routes only. Never initializes links, builds
/// context, dispatches BDJ or changes objectives/stage completion.
Future<Stage3EvidenceReview> loadStage3EvidenceReview(
  String assessmentId,
) async {
  const api = AssessmentApi();
  final owned = await api.byId(assessmentId);
  if (!owned.ok || owned.value == null) {
    throw StateError(
      owned.failure?.userMessage ?? 'Assessment could not be read.',
    );
  }
  final record = owned.value!;
  if (record.assessmentId != assessmentId) {
    throw StateError('Assessment source mismatch. Reload this stage.');
  }
  final notices = <String>[];
  // CP04: the link lookup does not depend on the property-evidence read below,
  // so it is issued first and awaited after that read — one round-trip instead
  // of two. Evidence never throws (it reports `ok`), so this future is always
  // awaited and cannot leak.
  final linkFuture = AppLocator.m2.linkForMarketplace(assessmentId);
  EvidencePayload? evidence;
  if (record.propertyId.isNotEmpty) {
    final result = await api.evidence(record.propertyId);
    if (result.ok && result.value?.propertyId == record.propertyId) {
      evidence = result.value;
      if (evidence?.available != true) {
        notices.add(
          evidence?.reason ?? 'Location measurements are unavailable.',
        );
      }
    } else {
      notices.add(
        'Location measurements could not be retrieved. No geographic values have been substituted.',
      );
    }
  }
  M2Draft? draft;
  Map<String, dynamic>? confirmation, context;
  List<Map<String, dynamic>>? objectives;
  final link = await linkFuture;
  final m2Id = link?['m2_assessment_id'];
  if (m2Id is String && m2Id.isNotEmpty) {
    if (record.m2AssessmentId != null && record.m2AssessmentId != m2Id) {
      throw StateError(
        'The assessment link changed. Reload before reviewing evidence.',
      );
    }
    // CP04: both reads are bound to the same m2Id and neither needs the other,
    // so they run together. `Future.wait` reports a failure from either as the
    // single error and keeps the sibling from surfacing unhandled.
    final pair = await Future.wait<Object?>([
      AppLocator.m2.read(m2Id),
      AppLocator.m2.currentConfirmation(m2Id),
    ]);
    final current = pair[0] as M2Draft;
    final conf = pair[1] as Map<String, dynamic>?;
    if (current.data['instrument']?['version_tag'] ==
        'M2V3-RESTORED-06c074e10dc6') {
      final response = await WebAuth.requestDetailed(
        '/api/v1/m2/assessments/$m2Id/restored-v3-review',
      );
      // A failed read is a backend/transport execution failure, not a missing
      // confirmation. The real outcome is carried as data so the view can
      // show an accurate state and offer a retry; no business status or
      // validation code is invented for a response that never arrived.
      final Map<String, dynamic> reviewed;
      if (response['ok'] == true && response['body'] is Map<String, dynamic>) {
        reviewed = response['body'] as Map<String, dynamic>;
      } else {
        reviewed = <String, dynamic>{
          'status': 'UNAVAILABLE',
          'code': 'V3_REVIEW_UNAVAILABLE',
          'assessment_id': m2Id,
          'history_available': false,
          'failure_kind': 'BACKEND_ERROR',
          'http_status': response['status'],
          'failure_message': response['message'],
        };
      }
      final finalLink = await AppLocator.m2.linkForMarketplace(assessmentId);
      if (finalLink?['m2_assessment_id'] != m2Id) {
        throw StateError(
          'The questionnaire binding changed. Reload before reviewing.',
        );
      }
      return Stage3EvidenceReview(
        assessmentId: assessmentId,
        propertyId: record.propertyId,
        confirmedDraft: current,
        confirmation: conf,
        restoredReview: reviewed,
      );
    }
    if (conf != null && conf['assessment_revision'] == current.revision) {
      draft = current;
      confirmation = conf;
      try {
        context = await AppLocator.m2.contextStatus(
          m2Id,
          conf['id'] as String,
          current.revision,
        );
      } catch (_) {
        notices.add('Current business-context status could not be verified.');
      }
      try {
        final workspace = await AppLocator.m2.readResearchWorkspace(
          m2Id,
          conf['id'] as String,
          current.revision,
        );
        objectives = workspace.rows
            .where(
              (r) =>
                  r['approval_status'] == 'CONFIRMED_BY_OWNER' &&
                  r['owner_decision'] == 'CONFIRMED',
            )
            .toList();
      } catch (_) {
        notices.add(
          'Saved objective decisions could not be retrieved. Their count is unknown.',
        );
      }
      // CP04: these are two consistency re-reads, not a dependency chain.
      final finalPair = await Future.wait<Object?>([
        AppLocator.m2.linkForMarketplace(assessmentId),
        AppLocator.m2.read(m2Id),
      ]);
      final finalLink = finalPair[0] as Map<String, dynamic>?;
      final finalDraft = finalPair[1] as M2Draft;
      if (finalLink?['m2_assessment_id'] != m2Id ||
          finalDraft.revision != current.revision) {
        throw StateError(
          'The declaration changed during this review. Reload to use its current confirmation.',
        );
      }
    } else {
      notices.add(
        'Confirm the current M2 revision before its declarations can be used as evidence.',
      );
    }
  } else {
    notices.add(
      'No M2 record is linked. No declaration evidence has been inferred.',
    );
  }
  return Stage3EvidenceReview(
    assessmentId: assessmentId,
    propertyId: record.propertyId,
    confirmedDraft: draft,
    confirmation: confirmation,
    evidence: evidence,
    contextStatus: context,
    savedObjectives: objectives,
    notices: notices,
  );
}

class Stage3ResearchCandidate {
  final String id, label, title, objective, method, prerequisite;
  const Stage3ResearchCandidate(
    this.id,
    this.label,
    this.title,
    this.objective,
    this.method,
    this.prerequisite,
  );
}

/// Display proposals only, not a registered persistence/selection catalogue.
const stage3ResearchCandidates = [
  Stage3ResearchCandidate(
    'AO01',
    'Switching Intention',
    'Competitive differentiation needs investigation',
    'Investigate customers’ stated intention to choose the proposed business over existing alternatives.',
    'Customer survey and separate competitor analysis',
    'Comparable purchasing alternatives and an eligible respondent screen are required.',
  ),
  Stage3ResearchCandidate(
    'AO02',
    'Journey Purchase Intention',
    'Purchasing during a journey needs investigation',
    'Investigate stated purchase intention during customers’ existing relevant journeys.',
    'Customer survey with an existing-journey screen',
    'Relevant journeys, location and a feasible offer must be specified; journeys cannot be assumed from an area label.',
  ),
  Stage3ResearchCandidate(
    'AO03',
    'Accessibility Barriers',
    'Possible access barriers need investigation',
    'Identify perceived location-related barriers to visiting the proposed business.',
    'Customer survey and separate site inspection',
    'A physical visit/service context is required. Perceived barriers are not verified physical obstacles.',
  ),
  Stage3ResearchCandidate(
    'AO04',
    'Ordering Preference',
    'Ordering arrangements need investigation',
    'Understand preferences among specified feasible ordering arrangements.',
    'Customer survey comparing explicit arrangements',
    'Feasible ordering alternatives and their terms are required; a planned feature alone is insufficient.',
  ),
  Stage3ResearchCandidate(
    'AO05',
    'Prepayment Acceptance',
    'Prepayment terms need investigation',
    'Investigate stated acceptance of a specified prepayment arrangement.',
    'Customer survey using a defined prepayment scenario',
    'Amount, timing and refund terms are required. Stated acceptance is not actual payment.',
  ),
  Stage3ResearchCandidate(
    'AO06',
    'Reservation Acceptance',
    'Reservation conditions need investigation',
    'Investigate stated acceptance of specified reservation conditions.',
    'Customer survey using defined reservation terms',
    'Booking, hold, cancellation and fee conditions are required. Interest is not an actual reservation.',
  ),
  Stage3ResearchCandidate(
    'AO07',
    'Product Substitution',
    'Product substitution remains in the backlog',
    'Explore stated acceptance of a named alternative product.',
    'Not scheduled for the current catalogue',
    'Disabled backlog: named primary and substitute products and comparable terms are not approved for this workflow.',
  ),
];
