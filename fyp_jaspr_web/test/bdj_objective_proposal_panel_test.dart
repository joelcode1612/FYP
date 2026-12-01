import 'dart:async';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/bdj_objective_proposal_panel.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

import 'fixtures/bdj_objective_fixtures.dart';

/// The generate control, found by the handler it does or does not carry.
///
/// Under `bdj-objective-generation/2` the panel draws the control **always** and
/// withholds it by removing its handler, because a control that vanishes reads
/// as "the feature is gone" rather than "this is why you cannot use it". So the
/// assertion is about capability, not presence: `findsNothing` would pass for a
/// panel that had deleted the control altogether, which is the bug this guards.
Finder _generateControl({required bool enabled}) => find.byComponentPredicate(
  (component) =>
      component is ActionButton &&
      component.label == 'Generate research objectives' &&
      (component.onClick != null) == enabled,
  description: enabled
      ? 'an enabled generate research objectives control'
      : 'a withheld generate research objectives control',
);

/// Transport double for the four M2 reads the panel performs before it is
/// allowed to show a proposal. It serves the same payloads the verified
/// Gate B/C run recorded, so the panel exercises its real resolution order:
/// link → draft → current confirmation → business-context status.
class _FakeM2Client extends ApiClient {
  final paths = <String>[];

  /// When set, `confirmation-current` answers with this revision, which lets a
  /// test make the confirmation disagree with the draft.
  int? confirmationRevisionOverride;

  Map<String, dynamic>? statusOverride;

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    paths.add(path);
    if (path == '/api/v1/m2/assessments/by-marketplace/$marketplaceAssessmentId') {
      return linkPayload();
    }
    if (path == '/api/v1/m2/assessments/$m2AssessmentId') {
      return m2DraftPayload();
    }
    if (path == '/api/v1/m2/assessments/$m2AssessmentId/confirmation-current') {
      return confirmationPayload(
        revision: confirmationRevisionOverride ?? confirmationRevision,
      );
    }
    if (path ==
        '/api/v1/m2/assessments/$m2AssessmentId/confirmations/'
            '$confirmationId/business-context-status') {
      return statusOverride ?? contextStatusPayload();
    }
    throw StateError('Unexpected GET $path');
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError('The panel must not write to the M2 transport.');
}

/// Serves fixed [ApiResult] values so each render state can be reached without
/// a browser session or a live backend.
class _FakeProposalPort implements BdjObjectiveProposalPort {
  ApiResult<BdjObjectiveProposalList>? listResult;
  ApiResult<BdjObjectiveDecision>? readDecisionResult;
  ApiResult<BdjObjectiveDecision>? decideResult;

  /// Overrides the evaluate envelope so a LIVE TokenHarbour pass can be tested
  /// without changing the shared simulated fixture used by other assertions.
  Map<String, dynamic>? evaluationOverride;

  /// Holds the evaluate response open so the panel can be observed while a pass
  /// is genuinely in flight. Without this the double answers within one
  /// microtask and the "a request is processing" refusal is never reachable.
  Completer<void>? evaluateGate;

  final listCalls = <String>[];
  final decideCalls = <String>[];

  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async {
    listCalls.add('$assessmentId|$expectedRevision|$contextId');
    return listResult!;
  }

  @override
  Future<ApiResult<BdjObjectiveDecision>> readDecision({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  }) async => readDecisionResult!;

  @override
  Future<ApiResult<BdjObjectiveDecision>> decide({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    required String decision,
  }) async {
    decideCalls.add('$proposalId|$decision');
    return decideResult!;
  }

  @override
  Future<ApiResult<BdjObjectiveEvaluation>> evaluate({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async {
    final gate = evaluateGate;
    if (gate != null) await gate.future;
    return ApiResult.success(
      BdjObjectiveEvaluation.fromJson(
        evaluationOverride ?? evaluationPayload(),
      ),
    );
  }

  @override
  Future<ApiResult<BdjProposalReadback>> read({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  }) async => throw StateError('The panel reads the list, not one proposal.');

  /// Admission is a write, and most fixtures in this file never reach it.
  ///
  /// It has to be declared: the port gained `admit` when the "Admit objective"
  /// control was added, and an `implements` double without it does not compile —
  /// which is why this whole file failed to *load* rather than failing an
  /// assertion. The default throws so a test that starts admitting by accident
  /// gets a loud error; the selector test below installs [admitResult] first.
  @override
  Future<ApiResult<Map<String, dynamic>>> admit({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    String? objectiveId,
  }) async {
    admitCalls.add('$proposalId|${objectiveId ?? 'auto'}');
    final result = admitResult;
    if (result == null) {
      throw StateError('No fixture in this file admits an objective.');
    }
    return result;
  }

  /// Every recorded admit: `'proposalId|objective'`, `auto` when no objective
  /// was sent. The selector test asserts the declared objective reaches the
  /// body verbatim.
  final List<String> admitCalls = <String>[];

  /// When non-null, [admit] resolves with this envelope instead of throwing.
  ApiResult<Map<String, dynamic>>? admitResult;
}

/// `GET …/objective-proposals` reads persisted rows and, per the contract,
/// carries no execution block. The fixture keeps one because it mirrors the
/// evaluate envelope, so it is stripped here to keep the double faithful.
///
/// The eligibility block is added when the payload does not carry one. The panel
/// now draws its generate control from the server's answer alone, so a fixture
/// without it would render a page that can never generate — which is a real
/// state, and is asserted separately, but not the state most tests mean.
ApiResult<BdjObjectiveProposalList> _listed(Map<String, dynamic> payload) {
  final body = Map<String, dynamic>.from(payload)..remove('execution');
  body.putIfAbsent('generation', generationPayload);
  return ApiResult.success(BdjObjectiveProposalList.fromJson(body));
}

void main() {
  late ApiM2Repository originalM2;
  late _FakeM2Client client;
  late _FakeProposalPort port;

  setUp(() {
    originalM2 = AppLocator.m2;
    client = _FakeM2Client();
    port = _FakeProposalPort();
    AppLocator.m2 = ApiM2Repository(client);
    port.listResult = _listed(evaluationPayload());
    port.readDecisionResult = ApiResult.success(
      BdjObjectiveDecision.fromJson(heldDecisionPayload()),
    );
  });

  tearDown(() => AppLocator.m2 = originalM2);

  BdjObjectiveProposalPanel panel() => BdjObjectiveProposalPanel(
    marketplaceAssessmentId: marketplaceAssessmentId,
    api: port,
  );

  testComponents('the reading state is shown before the governed read settles', (
    tester,
  ) async {
    tester.pumpComponent(panel());
    expect(find.text('Reading persisted research objectives…'), findsOneComponent);
    // No proposal may be on screen while the source is still being resolved.
    expect(find.text('Most suggested'), findsNothing);
  });

  testComponents('the section head states one title, not the page heading again', (
    tester,
  ) async {
    port.listResult = _listed(evaluationPayload());
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    // The card's own title.
    expect(find.text('Research objectives'), findsOneComponent);

    // The eyebrow that repeated the page heading in the same words is gone.
    // The stage heading ("Business review and research goals") is rendered by
    // the stage panel above this card, so removing the eyebrow here loses
    // nothing — it was the third line of the same words.
    expect(find.text('Stage 3 · Business review'), findsNothing);
    expect(find.textContaining('Stage 3 ·'), findsNothing);
  });

  // ---------------------------------------------------------------------
  // The generate control is drawn from the server's answer, not from the
  // proposal list. Each case below is a context whose *proposals* look the
  // same and whose *availability* does not, which is exactly the distinction
  // the old conditional label could not express (CP-AUDIT-09).
  // ---------------------------------------------------------------------

  testComponents(
    'a spent pass does not withhold the control while capacity remains',
    (tester) async {
      // The owner's report, 2026-11-28: "why the generate research objective
      // button you disable?" — every assessment that had ever generated once
      // showed a dead control, because the old contract reported ATTEMPT_SPENT
      // and the old panel only offered the control for NOT_STARTED. Two spent
      // passes with two of three slots still free must offer the control.
      port.listResult = _listed(
        evaluationPayload()
          ..['generation'] = generationPayload(
            reason: 'AVAILABLE',
            attempts: 2,
          )
          ..['capacity'] = capacityPayload(approved: 1),
      );
      tester.pumpComponent(panel());
      await tester.pump();
      await tester.pump();

      expect(_generateControl(enabled: true), findsOneComponent);
      expect(find.textContaining('1 of 3 additional objectives are approved'),
          findsOneComponent);
    },
  );

  testComponents(
    'an exhausted budget withholds the control even when the reason is available',
    (tester) async {
      // Two independent refusals. The server's reason decides eligibility and
      // the budget decides whether a pass could produce anything approvable; a
      // control that honoured only the first would spend a pass to return
      // nothing.
      port.listResult = _listed(
        evaluationPayload()
          ..['generation'] = generationPayload(reason: 'AVAILABLE', attempts: 1)
          ..['capacity'] = capacityPayload(approved: 3),
      );
      tester.pumpComponent(panel());
      await tester.pump();
      await tester.pump();

      expect(_generateControl(enabled: false), findsOneComponent);
    },
  );

  testComponents('an eligible context offers exactly one generate control', (
    tester,
  ) async {
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Generate research objectives'), findsOneComponent);
    expect(_generateControl(enabled: true), findsOneComponent);
    // The two old labels were one handler under two names.
    expect(find.text('Propose research objectives'), findsNothing);
    expect(find.text('Re-run pass'), findsNothing);
  });

  for (final withheld in const [
    ('AWAITING_DECISION', 'an objective awaiting a decision'),
    ('CAPACITY_EXHAUSTED', 'an exhausted additional-objective capacity'),
    ('IN_PROGRESS', 'an attempt still in flight'),
    ('UNAVAILABLE', 'a ledger that could not be read'),
    ('SOMETHING_NEW', 'a reason this client does not know'),
  ]) {
    testComponents(
      '${withheld.$2} withholds the generate control even with proposals on screen',
      (tester) async {
        port.listResult = _listed(
          evaluationPayload()
            ..['generation'] = generationPayload(
              reason: withheld.$1,
              eligible: withheld.$1 == 'SOMETHING_NEW',
              attempts: 1,
            ),
        );
        tester.pumpComponent(panel());
        await tester.pump();
        await tester.pump();

        // The proposals are still readable; only the action is withheld.
        expect(find.text('Most suggested'), findsNComponents(2));
        expect(_generateControl(enabled: false), findsOneComponent);
      },
    );
  }

  testComponents('persisted proposals render their category and source', (
    tester,
  ) async {
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Research objectives'), findsOneComponent);
    // Two source-confirmed gaps and one exploratory suggestion.
    // The category is no longer a per-card badge. The header counts the
    // source-confirmed objectives, which is the same distinction stated
    // once instead of repeated on every card.
    expect(find.textContaining('2 source-confirmed'), findsOneComponent);
    expect(
      find.textContaining('still need your decision'),
      findsOneComponent,
    );
    // Review state is a second, separate badge.
    expect(find.text('Approved by you'), findsOneComponent);
    expect(find.text('Pending review'), findsNComponents(2));

    // The server's own objective text, never a placeholder.
    expect(
      find.text(
        'To investigate candidate areas for the proposed cafe and the '
        'characteristics of each that matter to the concept.',
      ),
      findsOneComponent,
    );
    // The supporting answer used to be printed as the answer text
    // ("The answer to M2V1-01."). The card now names its source by the
    // questionnaire item plus a short block of the revision id — the
    // `BdjSourceRef.shortLabel` form — so an owner can trace a card to one
    // answered item without the card carrying an audit identifier in full.
    expect(find.textContaining('M2V1-01 · 0f1c2d3e'), findsOneComponent);
    expect(find.textContaining('M2V1-08'), findsOneComponent);
    // The guard this test exists for: the *full* revision id is an audit
    // identifier and must never reach the review card. Only the eight-character
    // block above is allowed to appear.
    expect(find.textContaining('1111-4222-8333'), findsNothing);
    // The exploratory proposal has no source, and says so.
    expect(
      find.text(
        'No source reference: this is an exploratory objective, not a '
        'source-confirmed gap.',
      ),
      findsOneComponent,
    );
    // A persisted read carries no execution block, so the panel must not
    // invent a provenance line for it.
    expect(
      find.textContaining('Simulated pass — no cloud model was called'),
      findsNothing,
    );
    // The governed read used the confirmation's revision and context.
    expect(port.listCalls.single, '$m2AssessmentId|$confirmationRevision|$contextId');
  });

  testComponents('approval is shown without an admission status', (
    tester,
  ) async {
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    // The owner's decision is still shown, but the admission axis is no longer
    // a separate UI act: no held badge, no QG/fielding line, no admit button.
    expect(find.text('Approved by you'), findsOneComponent);
    expect(find.text('Held for question generation'), findsNothing);
    expect(find.textContaining('Question generation:'), findsNothing);
    expect(find.text('Admit objective'), findsNothing);
    expect(
      find.textContaining('Your decision is recorded'),
      findsOneComponent,
    );
  });

  testComponents('an empty result is rendered as empty, not as a proposal', (
    tester,
  ) async {
    port.listResult = _listed(
      evaluationPayload()
        ..['proposals'] = <Map<String, dynamic>>[]
        ..['proposal_count'] = 0
        // A pass that stored nothing, with capacity still free. Under
        // `bdj-objective-generation/2` this reports AVAILABLE: the server no
        // longer separates "never ran" from "ran and found no gap", so the copy
        // must not claim either.
        ..['generation'] = generationPayload(
          reason: 'AVAILABLE',
          eligible: true,
          attempts: 1,
        ),
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.textContaining('No objective proposal is stored'), findsOneComponent);
    expect(find.text('Most suggested'), findsNothing);
    expect(find.text('Suggested'), findsNothing);
    expect(find.text('Approve objective'), findsNothing);
  });

  testComponents('a pass that repeated a rejected objective says so', (
    tester,
  ) async {
    // The server does not store a repeat, so the pass returns no new proposal.
    // Without the duplicate block the empty list would read as "no gap found",
    // which is a different and wrong conclusion.
    port.evaluationOverride = {
      'contract_version': 'bdj-objective-proposal/2',
      'assessment_id': m2AssessmentId,
      'confirmation_id': confirmationId,
      'confirmation_revision': confirmationRevision,
      'context_id': contextId,
      'source_fingerprint':
          'd21320f6c7457468d79d91007ac628922fbef6b2f31cc964112d5b5c0f7ee331',
      'outcome': 'reviewed',
      'proposal_count': 0,
      'proposals': <Map<String, dynamic>>[],
      'duplicates': [
        {'index': 0, 'proposal_id': 'rejected-1', 'review_state': 'REJECTED'},
      ],
      'finding_authority': 'CANDIDATE_ONLY',
      'status_contract': 'UNRECONCILED_PROPOSAL',
    };
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    await tester.click(_generateControl(enabled: true));
    for (var i = 0; i < 4; i++) {
      await tester.pump();
    }

    expect(
      find.textContaining('already rejected, so nothing was added again'),
      findsOneComponent,
    );
  });

  testComponents(
    'a rejected objective leaves the working list and is kept in history',
    (tester) async {
      // The cardinality instruction says a rejected objective moves to a
      // Rejected Research Objectives section, keeps its decision record and
      // consumes no capacity. "Moves" is the part that can be silently wrong:
      // a panel that rendered the card in both places would still show every
      // label exactly once per section and look correct in a screenshot.
      //
      // A single rejected proposal is the discriminating case. If Section B
      // still admitted rejected rows, the working list would render the card
      // and the "every proposal has been rejected" state would never appear.
      final rejectedOnly = evaluationPayload();
      final rows = (rejectedOnly['proposals'] as List)
          .cast<Map<String, dynamic>>();
      final rejectedRow = Map<String, dynamic>.from(rows.first)
        ..['review_state'] = 'REJECTED';
      rejectedOnly['proposals'] = [rejectedRow];
      rejectedOnly['proposal_count'] = 1;

      port.listResult = _listed(rejectedOnly);

      tester.pumpComponent(panel());
      await tester.pump();
      await tester.pump();

      // Section B is empty of decisions to make, and says why.
      expect(
        find.textContaining(
          'Every proposal for this confirmation has been rejected',
        ),
        findsOneComponent,
      );

      // The record itself is not lost: it is in the read-only history card,
      // whose count is visible even while the card is collapsed.
      expect(find.text('Rejected objectives (1)'), findsOneComponent);
      expect(
        find.textContaining('To investigate candidate areas for the proposed'),
        findsOneComponent,
      );

      // A rejection is a record, not a task: no approve or reject control is
      // offered for it again.
      expect(find.text('Reject'), findsNothing);
    },
  );

  testComponents(
    'an in-flight pass withholds the control before the response arrives',
    (tester) async {
      // The fourth disable condition is "a request is processing". The server
      // also reports IN_PROGRESS, but that only covers a pass reserved by
      // another tab. The local refusal is what stops one click becoming two
      // dispatches against a single-use authorization.
      port.evaluateGate = Completer<void>();

      tester.pumpComponent(panel());
      await tester.pump();
      await tester.pump();
      expect(_generateControl(enabled: true), findsOneComponent);

      await tester.click(_generateControl(enabled: true));
      await tester.pump();

      // The assertion is on the handler, not on the label. A label that says
      // "Generating…" while the handler is still attached is a control that
      // dispatches a second pass on the second click, which is the failure this
      // guards against.
      expect(
        find.byComponentPredicate(
          (component) =>
              component is ActionButton &&
              component.label == 'Generating objectives…' &&
              component.onClick == null,
          description: 'an in-flight generate control with no handler',
        ),
        findsOneComponent,
      );
      expect(_generateControl(enabled: true), findsNothing);

      // Release the double so the test does not leave a pending future behind.
      port.evaluateGate!.complete();
      await tester.pump();
      await tester.pump();
    },
  );

  testComponents('an empty list the server has not explained claims nothing', (
    tester,
  ) async {
    // A server that does not send the eligibility block. The panel must not
    // invent a cause for the emptiness, and must not offer a dispatch.
    port.listResult = _listed(
      evaluationPayload()
        ..['proposals'] = <Map<String, dynamic>>[]
        ..['proposal_count'] = 0
        ..['generation'] = <String, dynamic>{},
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(
      find.textContaining('could not be established'),
      findsOneComponent,
    );
    expect(_generateControl(enabled: false), findsOneComponent);
  });

  testComponents('a moved confirmation is stale, not empty and not an error', (
    tester,
  ) async {
    client.confirmationRevisionOverride = confirmationRevision + 1;
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    // Stale is its own state: a headline and one way forward, not an empty
    // list and not an error. The server's bookkeeping sentence is no longer
    // rendered -- the owner gets the instruction instead.
    expect(find.text('Your declaration changed'), findsOneComponent);
    expect(find.text('Reload this stage'), findsOneComponent);
    // Nothing is proposed from a source that no longer agrees.
    expect(port.listCalls, isEmpty);
    expect(find.text('Most suggested'), findsNothing);
  });

  testComponents('a stale business context withholds the proposals', (
    tester,
  ) async {
    client.statusOverride = contextStatusPayload(
      status: 'HELD',
      sourceIsCurrent: false,
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(
      find.text('Your research objectives are not built yet'),
      findsOneComponent,
    );
    expect(find.text('Build the research objectives'), findsOneComponent);
    // One action, not two: the old pair of controls made the owner choose
    // between building and re-reading for the same job.
    expect(find.text('Re-read'), findsNothing);
    expect(find.textContaining('(status HELD)'), findsNothing);
    expect(port.listCalls, isEmpty);
  });

  testComponents('a stale refusal from the service is classified as stale', (
    tester,
  ) async {
    port.listResult = ApiResult.error(
      const AssessmentFailure(
        status: 409,
        code: BdjObjectiveCodes.sourceNotCurrent,
        message: 'The confirmed source moved.',
      ),
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Your declaration changed'), findsOneComponent);
    expect(find.text('Reload this stage'), findsOneComponent);
    expect(
      find.textContaining(BdjObjectiveCodes.sourceNotCurrent),
      findsNothing,
    );
  });

  testComponents('a failed read reports the server sentence and offers retry', (
    tester,
  ) async {
    port.listResult = ApiResult.error(
      const AssessmentFailure(
        status: 503,
        code: 'service_unavailable',
        message: 'The objective service is temporarily unavailable.',
      ),
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Research objectives could not be read'), findsOneComponent);
    expect(
      find.text('The objective service is temporarily unavailable.'),
      findsOneComponent,
    );
    expect(find.text('Retry'), findsOneComponent);
    // A failure is never rendered as an empty success.
    expect(find.textContaining('has not produced a proposal'), findsNothing);
  });

  testComponents('recording a decision never claims downstream authority', (
    tester,
  ) async {
    port.decideResult = ApiResult.success(
      BdjObjectiveDecision.fromJson(
        heldDecisionPayload(proposalId: sourcedProposalId),
      ),
    );
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Approve objective'), findsNComponents(2));
    await tester.click(
      find.ancestor(of: find.text('Approve objective'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();

    expect(port.decideCalls.single, '$sourcedProposalId|APPROVED');
    // The badge now reports the stored decision. The admission card is gone:
    // the owner is asked for one judgement, not two, and the server derives
    // the governed admission from it. What must survive is the honesty --
    // approving records intent; it does not authorise contacting a model or
    // a customer.
    expect(find.text('Approved by you'), findsNComponents(2));
    expect(find.text('Held for question generation'), findsNothing);
    expect(find.textContaining('Question generation:'), findsNothing);
    expect(
      find.textContaining('Your decision is recorded'),
      findsNComponents(2),
    );
    // The decided proposal no longer offers Approve/Reject.
    expect(find.text('Approve objective'), findsOneComponent);
  });

  testComponents('a stored decision tells the owner the record may have moved', (
    tester,
  ) async {
    // Stage 3 completes on its own evidence — an admitted objective — not on a
    // stage-write endpoint. This panel therefore has to report the save so the
    // owning page can re-read the assessment record; that re-read is what moves
    // the count from 2/5 (40%) to 3/5 (60%). Reading the list is not a save.
    port.decideResult = ApiResult.success(
      BdjObjectiveDecision.fromJson(
        heldDecisionPayload(proposalId: sourcedProposalId),
      ),
    );
    var notified = 0;
    tester.pumpComponent(
      BdjObjectiveProposalPanel(
        marketplaceAssessmentId: marketplaceAssessmentId,
        api: port,
        onDecisionRecorded: () => notified++,
      ),
    );
    await tester.pump();
    await tester.pump();
    expect(notified, 0, reason: 'reading proposals is not a save');

    await tester.click(
      find.ancestor(of: find.text('Approve objective'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();

    expect(port.decideCalls.single, '$sourcedProposalId|APPROVED');
    expect(notified, 1);
  });

  testComponents('a refused decision does not claim anything moved', (
    tester,
  ) async {
    // The re-read is only worth triggering when something was stored. A 409 is
    // the source changing under the decision — nothing was recorded, so the
    // page must not be told to reload as if it had been.
    port.decideResult = const ApiResult.error(
      AssessmentFailure(status: 409, message: 'The source changed.'),
    );
    var notified = 0;
    tester.pumpComponent(
      BdjObjectiveProposalPanel(
        marketplaceAssessmentId: marketplaceAssessmentId,
        api: port,
        onDecisionRecorded: () => notified++,
      ),
    );
    await tester.pump();
    await tester.pump();

    await tester.click(
      find.ancestor(of: find.text('Approve objective'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();

    expect(notified, 0);
  });

  testComponents('a simulated pass is labelled, and a re-read drops the label', (
    tester,
  ) async {
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();
    expect(
      find.textContaining('Simulated pass — no cloud model was called'),
      findsNothing,
    );

    await tester.click(
      find.ancestor(of: find.text('Generate research objectives'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();
    // A simulated pass must never read like a live model result.
    expect(
      find.textContaining('Simulated pass — no cloud model was called'),
      findsOneComponent,
    );

    await tester.click(
      find.ancestor(of: find.text('Refresh saved view'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();
    // The list endpoint returns persisted rows only, so the note cannot outlive
    // the re-read and imply a run that this read did not perform.
    expect(
      find.textContaining('Simulated pass — no cloud model was called'),
      findsNothing,
    );
  });

  testComponents('a live TokenHarbour pass highlights the updated objectives', (
    tester,
  ) async {
    final payload = evaluationPayload();
    final execution = Map<String, dynamic>.from(
      payload['execution'] as Map<String, dynamic>,
    )
      ..['execution_mode'] = 'LIVE'
      ..['model_provider'] = 'tokenharbor'
      ..['dispatched'] = true;
    port.evaluationOverride = Map<String, dynamic>.from(payload)
      ..['execution'] = execution;

    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();
    await tester.click(
      find.ancestor(of: find.text('Generate research objectives'), matching: find.tag('button')).first,
    );
    await tester.pump();
    await tester.pump();
    await tester.pump();

    expect(
      find.textContaining('Latest governed LLM result updated'),
      findsOneComponent,
    );
    // The provider is named, and the pass is stated as live rather than
    // as sample data. The model's own product name is not a sentence the
    // owner can act on, so it is not the headline.
    expect(
      find.textContaining(
        'Source: live model result from TokenHarbour, not synthetic data.',
      ),
      findsOneComponent,
    );
    expect(
      find.textContaining('Simulated pass — no cloud model was called'),
      findsNothing,
    );
  });

  // -- the subtitle states the kind, not the decision ------------------------
  //
  // These three tests exist because the subtitle used to read "An additional
  // objective you approved" and rendered for every additional objective
  // whatever its review_state, so undecided and rejected objectives each
  // carried a claim of approval the record did not support. DD-157/DD-165.

  testComponents('an undecided objective names its kind, never a decision', (
    tester,
  ) async {
    // Two of the three fixtures are PENDING, so the kind line renders twice.
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(
      find.text('Additional to the mandatory research objectives'),
      findsNComponents(2),
    );
    expect(
      find.textContaining('An additional objective you approved'),
      findsNothing,
    );
  });

  testComponents('a decided objective does not restate the decision as a kind', (
    tester,
  ) async {
    final payload = evaluationPayload();
    final all = (payload['proposals'] as List).cast<Map<String, dynamic>>();
    payload['proposals'] = all
        .where((p) => p['review_state'] == 'APPROVED')
        .toList();
    payload['proposal_count'] = 1;
    port.listResult = _listed(payload);

    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Approved by you'), findsOneComponent);
    // The badge is the only statement about the decision.
    expect(
      find.text('Additional to the mandatory research objectives'),
      findsNothing,
    );
  });

  testComponents('a rejected objective is never presented as approved', (
    tester,
  ) async {
    final payload = evaluationPayload();
    final all = (payload['proposals'] as List).cast<Map<String, dynamic>>();
    payload['proposals'] = [
      Map<String, dynamic>.from(all.first)..['review_state'] = 'REJECTED',
    ];
    payload['proposal_count'] = 1;
    port.listResult = _listed(payload);

    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();

    expect(find.text('Rejected by you'), findsOneComponent);
    expect(find.text('Approved by you'), findsNothing);
    expect(
      find.textContaining('An additional objective you approved'),
      findsNothing,
    );
  });
}
