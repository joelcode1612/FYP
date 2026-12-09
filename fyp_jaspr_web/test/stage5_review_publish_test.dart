/// Regression checks for the Stage 5 Review & Publish replacement.
///
/// These pin the new single-page structure rather than the old development
/// workspace: one heading, one summary, one authoritative question list, one
/// readiness rail, and none of the preparation or collection controls that used
/// to be mounted here.
library;

import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_collection_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_questionnaire.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_publication_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/customer_questionnaire_step5.dart';

import 'fixtures/stage5_composed_fixtures.dart';

class _M2 extends ApiClient {
  @override
  Future<Map<String, dynamic>> get(String path,
      {Map<String, String>? query}) async {
    if (path ==
        '/api/v1/m2/assessments/by-marketplace/$stage5MarketplaceAssessmentId') {
      return stage5LinkPayload();
    }
    if (path == '/api/v1/m2/assessments/$stage5M2AssessmentId') {
      return stage5M2DraftPayload();
    }
    if (path ==
        '/api/v1/m2/assessments/$stage5M2AssessmentId/confirmation-current') {
      return stage5ConfirmationPayload();
    }
    if (path ==
        '/api/v1/m2/assessments/$stage5M2AssessmentId/confirmations/'
            '$stage5ConfirmationId/business-context-status') {
      return stage5ContextStatusPayload();
    }
    throw StateError('Unexpected GET $path');
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError('Unexpected M2 write');
}

class _Composed implements Stage5ComposedPort {
  @override
  Future<ApiResult<ComposedQuestionnaire>> read({
    required String assessmentId,
    required int expectedRevision,
    required String confirmationId,
  }) async =>
      ApiResult<ComposedQuestionnaire>.success(
        ComposedQuestionnaire.fromJson(stage5ComposedDocument()),
      );
}

class _Publication implements Stage5PublicationPort {
  @override
  Future<ApiResult<PublicationReport>> preview(
      {required String assessmentId}) async {
    return ApiResult<PublicationReport>.error(
      const AssessmentFailure(
        status: 503,
        code: 'PUBLICATION_UNAVAILABLE',
        message: 'The publication service is unavailable.',
      ),
    );
  }

  @override
  Future<ApiResult<PublicationReport>> publish({
    required String assessmentId,
    int? expectedRevision,
    String? expectedManifestHash,
  }) async =>
      throw StateError('This regression must not publish.');
}

class _Collection implements Stage5CollectionPort {
  @override
  Future<ApiResult<CollectionSnapshot>> read(
      {required String assessmentId}) async {
    return ApiResult<CollectionSnapshot>.error(
      const AssessmentFailure(
        status: 404,
        code: 'CQ_COLLECTION_CAMPAIGN_NOT_FOUND',
        message: 'No campaign is open.',
      ),
    );
  }

  @override
  Future<ApiResult<CollectionSnapshot>> setTarget({
    required String assessmentId,
    required int target,
    required String requestId,
  }) async =>
      throw StateError('No target write from the review page.');

  @override
  Future<ApiResult<CollectionSnapshot>> endCollection({
    required String assessmentId,
    required String requestId,
    required String completionPolicy,
    required String inProgressDisposition,
    String? reason,
  }) async =>
      throw StateError('No collection write from the review page.');
}

void main() {
  late ApiM2Repository original;
  setUp(() => original = AppLocator.m2);
  tearDown(() => AppLocator.m2 = original);

  Component panel() => CustomerQuestionnaireStep5(
    assessmentId: stage5MarketplaceAssessmentId,
    m2AssessmentId: stage5M2AssessmentId,
    api: _Composed(),
    publication: _Publication(),
    collection: _Collection(),
    onBack: () {},
  );

  testComponents('the finished page has one review heading and the new summary',
      (tester) async {
    AppLocator.m2 = ApiM2Repository(_M2());
    tester.pumpComponent(panel());
    for (var i = 0; i < 8; i++) {
      await tester.pump();
    }
    expect(find.text('Review & Publish Questionnaire'), findsOneComponent);
    expect(
      find.text('Review your finalized customer questionnaire before publishing.'),
      findsOneComponent,
    );
    for (final label in const [
      'Included questions',
      'Permanent objectives represented',
      'Additional objectives represented',
    ]) {
      expect(find.text(label), findsOneComponent);
    }
    for (final old in const [
      'Question pool',
      'Authorized',
      'Objectives mapped',
      'Routing status',
    ]) {
      expect(find.text(old), findsNothing);
    }
  });

  testComponents('no preparation, mapping or collection panel is mounted',
      (tester) async {
    AppLocator.m2 = ApiM2Repository(_M2());
    tester.pumpComponent(panel());
    for (var i = 0; i < 8; i++) {
      await tester.pump();
    }
    for (final obsolete in const [
      'Research objective mapping',
      'Core questions',
      'Additional questions',
      'Adaptive questionnaire design',
      'Review evidence requirements and EGD-CS policy',
      'Approve & Enable Customer Collection',
      'Excluded questions',
      'Questionnaire requirements',
    ]) {
      expect(find.textContaining(obsolete), findsNothing);
    }
    // The respondent target is no longer an obsolete collection-era panel: it is
    // PUB-V2-07, one of the seven publication requirements, and the owner has to
    // configure it here before the questionnaire can be published. It renders as
    // a single control whose pre-publication and post-publication states are
    // mutually exclusive, so exactly one form is ever mounted.
    expect(find.text('Respondent Target'), findsOneComponent);
    expect(find.text('Customer Questionnaire'), findsNComponents(2));
    expect(find.text('Publication Readiness'), findsOneComponent);
    expect(find.text('Questionnaire Flow'), findsOneComponent);
    expect(find.text('Preview as Respondent'), findsOneComponent);
    expect(find.text('Back to Stage 4'), findsOneComponent);
  });

  testComponents('one objective filter does not change the questionnaire',
      (tester) async {
    AppLocator.m2 = ApiM2Repository(_M2());
    final port = _Composed();
    tester.pumpComponent(CustomerQuestionnaireStep5(
      assessmentId: stage5MarketplaceAssessmentId,
      m2AssessmentId: stage5M2AssessmentId,
      api: port,
      publication: _Publication(),
      collection: _Collection(),
    ));
    for (var i = 0; i < 8; i++) {
      await tester.pump();
    }
    final before = find.byElementPredicate(
      (element) => element is DomElement &&
          (element.component.classes ?? '').split(' ').contains('cqr-row'),
    ).evaluate().length;
    for (final label in const [
      'Permanent objectives',
      'Additional objectives',
      'All objectives',
    ]) {
      await tester.click(find.ancestor(
        of: find.text(label),
        matching: find.tag('button'),
      ));
      await tester.pump();
    }
    final after = find.byElementPredicate(
      (element) => element is DomElement &&
          (element.component.classes ?? '').split(' ').contains('cqr-row'),
    ).evaluate().length;
    expect(after, before);
  });
}
