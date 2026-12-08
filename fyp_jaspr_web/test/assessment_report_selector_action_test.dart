import 'package:jaspr/jaspr.dart' show DomElement;
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_selector_page.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_selector_view.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/report_action.dart';

AssessmentListItem _item(ReportAction action) => AssessmentListItem(
  id: 'a-1',
  businessName: 'Cafe A',
  status: AssessmentStatus.inProgress,
  updatedAtUtc: DateTime.utc(2026, 12, 8),
  updatedAtLabel: '8 Dec 2026',
  createdAtLabel: '1 Dec 2026',
  createdByLabel: 'Your account',
  currentStageLabel: 'Review & Publish',
  completedStages: 4,
  progressPercent: 80,
  businessProfileCount: 1,
  respondentCount: 0,
  responseCount: 0,
  externalSourceCount: 0,
  reportAccess: ReportAccess.unavailable,
  reportAction: action,
);

const _capability = AssessmentCapability(available: false);
const _capabilities = AssessmentCapabilities(
  model: _capability,
  explanation: _capability,
  report: _capability,
);

AssessmentRecord _record() => AssessmentRecord(
  assessmentId: 'a-1',
  propertyId: 'p-1',
  status: 'in_progress',
  currentStage: 5,
  currentStageKey: 'assessment_report',
  completedStages: 4,
  totalStages: 5,
  progressPercent: 80,
  reportAvailable: false,
  requirements: null,
  requirementsVersion: 1,
  capabilities: _capabilities,
  nextAction: const AssessmentNextAction(
    kind: 'continue',
    stageKey: 'assessment_report',
    label: '',
  ),
  property: null,
  stages: const [],
);

void main() {
  group('Assessment List report action wiring', () {
    test('authoritative facts are attached to each selector row', () {
      const facts = ReportActionFacts(
        published: true,
        targetNotConfigured: true,
      );
      final items = selectorItemsFrom(
        [_record()],
        reportActions: {'a-1': facts},
      );
      expect(deriveReportAction(facts), ReportAction.setTarget);
      expect(items.single.reportAction, ReportAction.setTarget);
    });

    test('Set Respondent Target opens Stage 5 of the owned workspace', () {
      expect(
        respondentTargetHref([_record()], 'a-1'),
        '/entrepreneur/assessments?id=p-1&stage=assessment_report',
      );
      expect(respondentTargetHref([_record()], 'not-mine'), isNull);
    });

    testComponents('setTarget renders and invokes the target callback', (
      tester,
    ) async {
      final targets = <String>[];
      tester.pumpComponent(
        AssessmentReportSelectorPage(
          assessments: [_item(ReportAction.setTarget)],
          onSetTarget: targets.add,
        ),
      );
      await tester.pump();

      expect(find.text('Set Respondent Target'), findsOneComponent);
      await tester.click(
        find.ancestor(
          of: find.text('Set Respondent Target'),
          matching: find.tag('button'),
        ),
      );
      expect(targets, ['a-1']);
    });

    testComponents('Check Status only invokes the status refresh callback', (
      tester,
    ) async {
      final checked = <String>[];
      final reports = <String>[];
      tester.pumpComponent(
        AssessmentReportSelectorPage(
          assessments: [_item(ReportAction.checkStatus)],
          onCheckStatus: checked.add,
          onViewReport: reports.add,
        ),
      );
      await tester.pump();

      expect(find.text('Check Status'), findsOneComponent);
      await tester.click(
        find.ancestor(
          of: find.text('Check Status'),
          matching: find.tag('button'),
        ),
      );
      expect(checked, ['a-1']);
      expect(reports, isEmpty);
    });

    testComponents('viewDisabled never calls the report callback', (tester) async {
      final reports = <String>[];
      tester.pumpComponent(
        AssessmentReportSelectorPage(
          assessments: [_item(ReportAction.viewDisabled)],
          onViewReport: reports.add,
        ),
      );
      await tester.pump();

      expect(find.text('View Report'), findsOneComponent);
      final buttonFinder = find.ancestor(
        of: find.text('View Report'),
        matching: find.tag('button'),
      );
      final button = buttonFinder.evaluate().single as DomElement;
      expect(button.component.attributes?['disabled'], isNotNull);
      await tester.click(buttonFinder);
      expect(reports, isEmpty);
    });
  });
}
