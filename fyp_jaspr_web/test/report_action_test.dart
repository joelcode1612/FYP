import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/report_action.dart';

void main() {
  group('Assessment List report action state machine', () {
    test('unpublished questionnaire disables View Report', () {
      const facts = ReportActionFacts(published: false);
      expect(deriveReportAction(facts), ReportAction.viewDisabled);
      expect(reportActionView(ReportAction.viewDisabled).enabled, isFalse);
    });

    test('target not configured offers Set Respondent Target', () {
      const facts = ReportActionFacts(
        published: true,
        targetNotConfigured: true,
      );
      expect(deriveReportAction(facts), ReportAction.setTarget);
    });

    test('target not reached disables View Report', () {
      const facts = ReportActionFacts(published: true, targetNotReached: true);
      final action = deriveReportAction(facts);
      expect(action, ReportAction.viewDisabled);
      expect(reportActionView(action).label, 'View Report');
      expect(reportActionView(action).enabled, isFalse);
    });

    test('all requirements satisfied enables View Report', () {
      const facts = ReportActionFacts(
        published: true,
        allRequirementsSatisfied: true,
      );
      final action = deriveReportAction(facts);
      expect(action, ReportAction.viewReport);
      expect(reportActionView(action).enabled, isTrue);
    });

    test('eligibility failure offers Retry Status', () {
      const facts = ReportActionFacts(
        published: true,
        eligibilityUnavailable: true,
      );
      expect(deriveReportAction(facts), ReportAction.retryStatus);
      expect(reportActionView(ReportAction.retryStatus).label, 'Retry Status');
    });

    test('admission or authorization pending uses Check Status', () {
      const facts = ReportActionFacts(
        published: true,
        authorizationOrAdmissionPending: true,
      );
      final action = deriveReportAction(facts);
      expect(action, ReportAction.checkStatus);
      expect(reportActionView(action).label, 'Check Status');
    });

    test('no legitimate preparation operation is invented', () {
      // Neither a failed governed preparation nor an unknown pending state may
      // surface Prepare/Retry Report: this build has no authorized operation.
      const facts = ReportActionFacts(
        published: true,
        preparationFailedRetryAuthorized: true,
      );
      expect(deriveReportAction(facts), ReportAction.checkStatus);
      for (final action in ReportAction.values) {
        if (action == ReportAction.prepareReport ||
            action == ReportAction.retryReport) {
          expect(
            deriveReportAction(
              const ReportActionFacts(published: true),
            ),
            isNot(action),
          );
        }
      }
    });

    test('preparing renders a disabled in-progress label', () {
      expect(
        reportActionView(ReportAction.preparing).label,
        'Preparing Report…',
      );
      expect(reportActionView(ReportAction.preparing).enabled, isFalse);
    });

    test('a successful eligibility body becomes facts unchanged', () {
      final facts = reportActionFactsFromEligibilityPayload({
        'view_report_available': false,
        'reasons': ['COLLECTION_TARGET_NOT_SET', 'MEASUREMENT_NOT_COMPUTED'],
      });
      expect(facts.published, isTrue);
      expect(facts.targetNotConfigured, isTrue);
      expect(
        deriveReportAction(facts),
        ReportAction.setTarget,
        reason: 'the first authoritative reason decides the next action',
      );
    });

    test('a target-not-reached body disables the report action', () {
      final facts = reportActionFactsFromEligibilityPayload({
        'view_report_available': false,
        'reasons': ['COLLECTION_TARGET_NOT_REACHED'],
      });
      expect(deriveReportAction(facts), ReportAction.viewDisabled);
    });

    test('an available report becomes View Report', () {
      final facts = reportActionFactsFromEligibilityPayload({
        'view_report_available': true,
        'reasons': <String>[],
      });
      expect(deriveReportAction(facts), ReportAction.viewReport);
    });

    test('post-target gates use Check Status, never preparation', () {
      final facts = reportActionFactsFromEligibilityPayload({
        'view_report_available': false,
        'reasons': ['SCIENTIFIC_AUTHORITY_UNVERIFIED'],
      });
      expect(deriveReportAction(facts), ReportAction.checkStatus);
    });

    test('notes never promise a paid or unauthorized operation', () {
      for (final action in ReportAction.values) {
        final note = reportActionNote(action) ?? '';
        expect(note, isNot(contains('Prepare Report')));
        expect(note, isNot(contains('Retry Report')));
        expect(note, isNot(contains('will generate')));
      }
    });
  });
}
