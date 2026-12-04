import 'dart:io';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart' show DomElement;
import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_reason_copy.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/assessment_journey_stepper.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_selector_view.dart';

const _capability = AssessmentCapability(available: false);
const _capabilities = AssessmentCapabilities(
  model: _capability,
  explanation: _capability,
  report: _capability,
);

const _keys = [
  'select_property',
  'business_requirements',
  'location_evidence',
  'ai_explanation',
  'assessment_report',
];

/// Finds a package stylesheet whether the runner starts at the workspace root
/// or inside `fyp_jaspr_web`. `Platform.script` is no help here: the test runner
/// compiles this file into a temporary bootstrap outside the repository.
File _webAsset(String name) {
  var directory = Directory.current;
  while (true) {
    for (final candidate in [
      File('${directory.path}${Platform.pathSeparator}'
          'fyp_jaspr_web${Platform.pathSeparator}web${Platform.pathSeparator}$name'),
      File('${directory.path}${Platform.pathSeparator}'
          'web${Platform.pathSeparator}$name'),
    ]) {
      if (candidate.existsSync()) return candidate;
    }
    final parent = directory.parent;
    if (parent.path == directory.path) break;
    directory = parent;
  }
  throw StateError(
    'Could not find web/$name from ${Directory.current.path}',
  );
}

/// A server-shaped record: `progress_percent` is what the backend computed, and
/// each stage carries the contract's own `state` and `reason`.
AssessmentRecord recordWith({
  required int completed,
  int? progressPercent,
  Map<String, ({String state, String? reason})> stageState = const {},
}) => AssessmentRecord(
  assessmentId: 'synthetic',
  propertyId: 'synthetic',
  status: completed == 5 ? 'completed' : 'in_progress',
  currentStage: completed < 5 ? completed + 1 : 5,
  currentStageKey: _keys[completed < 5 ? completed : 4],
  completedStages: completed,
  totalStages: 5,
  progressPercent: progressPercent ?? (completed / 5 * 100).round(),
  reportAvailable: false,
  requirements: null,
  requirementsVersion: 0,
  capabilities: _capabilities,
  nextAction: const AssessmentNextAction(
    kind: 'continue',
    stageKey: 'business_requirements',
    label: '',
  ),
  property: null,
  stages: [
    for (var i = 0; i < _keys.length; i++)
      AssessmentStage(
        key: _keys[i],
        number: i + 1,
        title: _keys[i],
        status: i < completed
            ? 'complete'
            : i == completed
            ? 'current'
            : 'incomplete',
        state:
            stageState[_keys[i]]?.state ??
            (i < completed
                ? 'COMPLETE'
                : i == completed
                ? 'BLOCKED'
                : 'BLOCKED'),
        reason: stageState[_keys[i]]?.reason,
      ),
  ],
);

/// Every token `assessment_progress.evaluate()` can emit, copied from the
/// backend constants. Kept here so a new server reason that this build has no
/// sentence for is a visible test failure rather than a silent de-tokenisation.
const _serverReasonVocabulary = <String>[
  'PROPERTY_NOT_SELECTED',
  'STAGE_1_INCOMPLETE',
  'M2_NOT_LINKED',
  'CURRENT_CONFIRMATION_REQUIRED',
  'M2_STORAGE_UNAVAILABLE',
  'NO_RESEARCH_OBJECTIVE',
  'OBJECTIVE_AUTHORITY_UNVERIFIED',
  'OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT',
  'STAGE_2_INCOMPLETE',
  'STAGE_3_CONTRACT_PREDICATES_UNSATISFIED',
  'STAGE_3_INCOMPLETE',
  'QUESTIONNAIRE_COMPOSITION_INVALID',
  'CANDIDATE_REVIEW_PENDING',
  'CANDIDATE_REJECTED',
  'QUESTION_GENERATION_AUTHORIZATION_REQUIRED',
  'STAGE_4_INCOMPLETE',
  'QUESTIONNAIRE_PREVIEW_CONTRACT_UNADOPTED',

  // Stage 3 has a second, larger vocabulary. `_stage3_reason()` forwards the
  // first failing T3 predicate's reason verbatim, so these reach the wire as a
  // stage reason even though the progress contract never names them.
  ..._stage3PredicateVocabulary,
];

/// Every reason a `sitewise-stage3-completion/3` predicate can report when it
/// fails. T3-06's `NO_UNRESOLVED_BLOCKERS` and the satisfaction reasons
/// (`CONFIRMATION_CURRENT`, `CONTEXT_BOUND`, `EVALUATION_AUTHORIZED`,
/// `ALL_OBJECTIVES_RESOLVED`, `OWNER_VERIFIED`, `ZERO_PROPOSALS_VALID_OUTCOME`)
/// are deliberately absent: a satisfied predicate is never a blocker, so it can
/// never become a stage's `reason`.
///
/// `/3` added `EVALUATION_RULESET_UNVERIFIED` — the state where the adopted
/// ruleset/prompt identity could not be resolved at all. It is *not* the same
/// code as `EVALUATION_RULESET_SUPERSEDED`: one means "an input is missing",
/// the other "the evidence is out of date", and they need different sentences
/// because only the second is ever cleared by re-running the evaluation.
const _stage3PredicateVocabulary = <String>[
  'SUBJECT_NOT_FOUND', // T3-01
  'OWNERSHIP_MISMATCH', // T3-01
  'NO_CURRENT_CONFIRMATION', // T3-02
  'CONFIRMATION_STALE', // T3-02
  'NO_CONTEXT_FOR_CONFIRMATION', // T3-03
  'CONTEXT_NOT_CURRENT', // T3-03
  'NO_EVALUATION', // T3-04
  'EVALUATION_NOT_VALID', // T3-04
  'EVALUATION_NOT_AUTHORIZED', // T3-04
  'EVALUATION_PROVENANCE_MISMATCH', // T3-04
  'EVALUATION_CONTEXT_MISMATCH', // T3-04
  'EVALUATION_RULESET_UNVERIFIED', // T3-04 — /3
  'EVALUATION_RULESET_SUPERSEDED', // T3-04
  'SOURCE_FINGERPRINT_UNAVAILABLE', // T3-04
  'ZERO_PROPOSALS_WITHOUT_EVALUATION', // T3-05
  'UNDECIDED_PROPOSAL', // T3-05
  'APPROVED_NOT_ADMITTED', // T3-05
  'OBJECTIVES_NOT_REGISTERED', // T3-06
  'RESEARCH_TOPIC_ANSWER_UNAVAILABLE', // T3-06
  'BLOCKERS_PRESENT', // T3-06
];

/// Tokens the contract says the entrepreneur's own action can clear.
const _yourAction = <String>{
  'PROPERTY_NOT_SELECTED',
  'STAGE_1_INCOMPLETE',
  'M2_NOT_LINKED',
  'CURRENT_CONFIRMATION_REQUIRED',
  'NO_RESEARCH_OBJECTIVE',
  'OBJECTIVE_AUTHORITY_UNVERIFIED',
  'STAGE_2_INCOMPLETE',
  // STAGE_3_INCOMPLETE is deliberately NOT here. The copy attributes it to the
  // system because this page offers no control that completes stage 3 — the live
  // blocker there is a governed dispatch (T3-04 / NO_EVALUATION), which the owner
  // cannot satisfy by acting here. Listing it as the reader's action asked them to
  // do something this page cannot do.
  'CANDIDATE_REVIEW_PENDING',
  'CANDIDATE_REJECTED',
  // STAGE_4_INCOMPLETE is attributed to the system for the same reason as
  // STAGE_3_INCOMPLETE: this page offers no control that completes stage 4, and
  // stage 4 already reports its own reason. Listing it here told the reader to
  // take an action the page does not offer.
  'NO_CURRENT_CONFIRMATION',
  'CONFIRMATION_STALE',
  'UNDECIDED_PROPOSAL',
  'OBJECTIVES_NOT_REGISTERED',
  'RESEARCH_TOPIC_ANSWER_UNAVAILABLE',
};

void main() {
  group('stage.reason survives the wire', () {
    test(
      'a BLOCKED stage keeps its reason even when status is not unavailable',
      () {
        // The server only copies a reason into `unavailable_reason` when the
        // legacy status is `unavailable`. A blocked *current* stage therefore
        // carried its reason in `reason` alone — the field the model used to drop.
        final stage = AssessmentStage.fromJson({
          'key': 'location_evidence',
          'number': 3,
          'title': 'Location evidence',
          'status': 'current',
          'state': 'BLOCKED',
          'reason': 'OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT',
          'unavailable_reason': null,
        });
        expect(stage.isBlocked, isTrue);
        expect(stage.isComplete, isFalse);
        expect(
          stage.blockerReason,
          'OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT',
        );
        expect(
          stageReasonMessage(stage.blockerReason),
          contains('system contract'),
        );
      },
    );

    test('the legacy field is still honoured when reason is absent', () {
      final stage = AssessmentStage.fromJson({
        'key': 'ai_explanation',
        'number': 4,
        'title': 'AI recommendation explanation',
        'status': 'unavailable',
        'state': 'NOT_AVAILABLE',
        'unavailable_reason': 'CANDIDATE_REVIEW_PENDING',
      });
      expect(stage.reason, isNull);
      expect(stage.blockerReason, 'CANDIDATE_REVIEW_PENDING');
    });

    test('a complete stage needs no blocker', () {
      final stage = AssessmentStage.fromJson({
        'key': 'business_requirements',
        'number': 2,
        'title': 'Business requirements',
        'status': 'complete',
        'state': 'COMPLETE',
        'reason': null,
      });
      expect(stage.isComplete, isTrue);
      expect(stage.blockerReason, isNull);
    });
  });

  group('one authoritative progress number', () {
    test('the record exposes the server percentage unchanged', () {
      for (var completed = 0; completed <= 5; completed++) {
        final record = recordWith(completed: completed);
        // The server contract for the current rule: progress_percent ==
        // round(completed / total). The client must not replace this with its
        // own arithmetic.
        expect(record.progressPercent, (completed / 5 * 100).round());
      }
    });

    test(
      'a server percentage that is not the simple stage fraction is kept',
      () {
        // The server owns the rule. If it ever returns a weighted or partial
        // percentage, the UI must render that value, not recompute 40%.
        final record = AssessmentRecord(
          assessmentId: 'x',
          propertyId: 'x',
          status: 'in_progress',
          currentStage: 3,
          currentStageKey: 'location_evidence',
          completedStages: 2,
          totalStages: 5,
          progressPercent: 57,
          reportAvailable: false,
          requirements: null,
          requirementsVersion: 0,
          capabilities: _capabilities,
          nextAction: const AssessmentNextAction(
            kind: 'continue',
            stageKey: 'location_evidence',
            label: '',
          ),
          property: null,
          stages: const [],
        );
        expect(record.progressPercent, 57);
      },
    );

    test('a record with no stages still carries the server percentage', () {
      final record = AssessmentRecord(
        assessmentId: 'x',
        propertyId: 'x',
        status: 'in_progress',
        currentStage: 1,
        currentStageKey: 'select_property',
        completedStages: 0,
        totalStages: 0,
        progressPercent: 0,
        reportAvailable: false,
        requirements: null,
        requirementsVersion: 0,
        capabilities: _capabilities,
        nextAction: const AssessmentNextAction(
          kind: 'continue',
          stageKey: 'select_property',
          label: '',
        ),
        property: null,
        stages: const [],
      );
      expect(record.progressPercent, 0);
    });
  });

  group('report selector consumes the server percentage', () {
    test(
      'a server percentage is preserved even when it is not the stage fraction',
      () {
        final record = recordWith(completed: 2, progressPercent: 57);
        final item = selectorItemsFrom([record]).single;
        expect(item.completedStages, 2);
        expect(item.progressPercent, 57);
      },
    );

    test('two assessments keep their own percentages', () {
      final first = recordWith(completed: 1, progressPercent: 20);
      final second = recordWith(completed: 2, progressPercent: 57);
      final items = selectorItemsFrom([first, second]);
      expect(items[0].progressPercent, 20);
      expect(items[1].progressPercent, 57);
      expect(items[0].completedStages, 1);
      expect(items[1].completedStages, 2);
    });
  });

  // The five-stage mapping is a *derived* rule, not five constants. The server
  // computes `round(completed / total * 100)` and every surface reads that one
  // number. These tests pin the mapping the rule produces, and the invariant
  // that the bar, the count and the printed number cannot disagree — the
  // failure mode the owner reported was a percentage that looked stale while
  // the stage count had moved.
  group('all five stage transitions map to one derived percentage', () {
    const expected = {0: 0, 1: 20, 2: 40, 3: 60, 4: 80, 5: 100};

    test('each completed count maps to the equal-stage percentage', () {
      for (final entry in expected.entries) {
        final record = recordWith(completed: entry.key);
        expect(record.completedStages, entry.key);
        expect(
          record.progressPercent,
          entry.value,
          reason: '${entry.key} of 5 must read ${entry.value}%',
        );
        expect(
          record.totalStages - record.completedStages,
          5 - entry.key,
          reason: '${entry.key} of 5 must leave ${5 - entry.key} remaining',
        );
      }
    });

    test('the percentage is never recomputed away from the server value', () {
      // A server value that is not the stage fraction must survive untouched.
      // Recomputing here would be the second calculation the contract forbids.
      final record = recordWith(completed: 3, progressPercent: 57);
      expect(record.progressPercent, 57);
      expect(record.completedStages, 3);
    });

    testComponents('the stepper prints the count and the number together', (
      tester,
    ) async {
      for (final entry in expected.entries) {
        final record = recordWith(completed: entry.key);
        tester.pumpComponent(
          AssessmentJourneyStepper(
            record: record,
            busy: false,
            governedWorkflow: true,
            selectedStageKey: record.currentStageKey,
            onOpenStage: (_) {},
          ),
        );
        await tester.pump();

        expect(
          find.text('${entry.key} / 5'),
          findsOneComponent,
          reason: 'count for ${entry.key} of 5',
        );
        expect(
          find.text('${entry.value}%'),
          findsOneComponent,
          reason: 'percentage for ${entry.key} of 5',
        );
      }
    });
  });

  group('every backend reason has a sentence', () {
    test('the whole server vocabulary is covered, not de-tokenised', () {
      for (final token in _serverReasonVocabulary) {
        final copy = stageReasonCopy(token);
        expect(copy, isNotNull, reason: '$token must have copy');
        // A de-tokenised fallback always ends up as sentence case of the enum
        // name; a real sentence carries a full stop.
        expect(
          copy!.message.endsWith('.'),
          isTrue,
          reason: '$token fell through to the generic fallback',
        );
        expect(copy.message, isNot(contains('_')));
      }
    });

    test('the stage-3 predicate vocabulary gets a sentence, not a code', () {
      // Live copy was "Held: No evaluation" — the lock icon and the system
      // prefix were right, the body was `NO_EVALUATION` de-tokenised. The
      // fallback did its job (the blocker stayed visible), but a reader learns
      // nothing from it. This pins the whole T3 vocabulary so a predicate added
      // on the server shows up here instead of on the page.
      for (final token in _stage3PredicateVocabulary) {
        final message = stageReasonMessage(token)!;
        expect(
          message.endsWith('.'),
          isTrue,
          reason: '$token is still falling through to the fallback',
        );
        expect(
          message.length,
          greaterThan(40),
          reason: '$token has a stub, not an explanation',
        );
        // The fallback would have produced exactly the de-tokenised token.
        expect(
          message.toLowerCase(),
          isNot('${token.toLowerCase().replaceAll('_', ' ')}.'),
        );
      }
      // The exact state the operator saw, spelled out. The noun is "business
      // review" because that is what the stepper calls this step and what the
      // card that starts the dispatch is labelled; the sentence still has to name
      // the BDJ concept rather than de-tokenise the code.
      expect(
        stageReasonMessage('NO_EVALUATION'),
        contains('business review'),
      );
      expect(
        stageReasonIsYourAction('NO_EVALUATION'),
        isFalse,
        reason: 'the BDJ evaluation is a governed dispatch, not a page action',
      );
    });

    test('the owner of each reason matches the contract', () {
      for (final token in _serverReasonVocabulary) {
        expect(
          stageReasonIsYourAction(token),
          _yourAction.contains(token),
          reason: 'wrong owner for $token',
        );
      }
    });

    test('a system hold never reads as the reader\'s next step', () {
      for (final token in const [
        'OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT',
        'STAGE_3_CONTRACT_PREDICATES_UNSATISFIED',
        'QUESTIONNAIRE_COMPOSITION_INVALID',
        'QUESTION_GENERATION_AUTHORIZATION_REQUIRED',
        'QUESTIONNAIRE_PREVIEW_CONTRACT_UNADOPTED',
        'M2_STORAGE_UNAVAILABLE',
      ]) {
        expect(stageReasonIsYourAction(token), isFalse, reason: token);
      }
    });

    test('an unknown token is shown, not hidden', () {
      final copy = stageReasonCopy('SOME_NEW_GOVERNANCE_HOLD');
      expect(copy, isNotNull);
      expect(copy!.message, 'Some new governance hold');
      // An unrecognised blocker is never presented as the reader's action.
      expect(copy.isYourAction, isFalse);
    });

    test('no reason means no copy', () {
      expect(stageReasonCopy(null), isNull);
      expect(stageReasonCopy(''), isNull);
      expect(stageReasonCopy('   '), isNull);
      expect(stageReasonMessage(null), isNull);
    });

    test('a blocker names a stage the way the stepper names it', () {
      // "Complete the location evidence stage first." was live copy: the wire
      // key `location_evidence` with its underscores turned into spaces. The
      // stepper calls that step "Research Objectives", so the sentence sent the
      // reader looking for a step that does not exist.
      //
      // A de-spaced key is only allowed when it is also the label.
      final labels = {
        for (final entry in stageLabels.entries) entry.value.toLowerCase(),
      };
      for (final token in _serverReasonVocabulary) {
        final message = stageReasonCopy(token)!.message.toLowerCase();
        for (final key in _keys) {
          final deSpaced = key.replaceAll('_', ' ');
          if (labels.contains(deSpaced)) continue;
          expect(
            message.contains(deSpaced),
            isFalse,
            reason:
                '$token prints the wire key "$deSpaced" instead of the '
                'step name "${stageLabels[key]}"',
          );
        }
      }
    });

    test(
      'every stage has a reader-facing name and an unknown one falls back',
      () {
        for (final key in _keys) {
          expect(stageLabels[key], isNotNull, reason: '$key has no label');
        }
        // A stage added on the server before this build knows it still gets the
        // payload's own label rather than a raw key or a blank.
        expect(
          stageDisplayLabel('brand_new_stage', 'Server label'),
          'Server label',
        );
        expect(
          stageDisplayLabel('location_evidence', 'ignored'),
          'Research Objectives',
        );
      },
    );
  });

  group('the stepper shows the count and no blocker sentence', () {
    testComponents('a blocked current stage moves no count and prints no reason', (
      tester,
    ) async {
      final record = recordWith(
        completed: 2,
        stageState: const {
          'location_evidence': (
            state: 'BLOCKED',
            reason: 'OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT',
          ),
        },
      );
      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: record,
          busy: false,
          governedWorkflow: true,
          selectedStageKey: 'location_evidence',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();

      // Requirement 6: the count is the record's, and a blocked stage does not
      // move it.
      expect(find.text('2 / 5'), findsOneComponent);
      expect(find.text('3 / 5'), findsNothing);

      // The sentence is not printed beside the step any more. It was the same
      // words the page banner and the panel on screen both carried, and on this
      // assessment it named the stage the reader was already looking at.
      expect(
        find.text(
          stageReasonMessage('OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT')!,
        ),
        findsNothing,
      );
      // Nor smuggled into the control's tooltip: an indicator the reader has to
      // hover to see is still an indicator on the page.
      expect(
        find.byElementPredicate(
          (element) =>
              element is DomElement &&
              (element.component.attributes?['title'] ?? '').contains(
                'contract',
              ),
          description: 'a control whose tooltip carries the blocker',
        ),
        findsNothing,
      );
    });

    testComponents('a complete stage carries no reason line', (tester) async {
      final record = recordWith(
        completed: 2,
        stageState: const {
          'business_requirements': (state: 'COMPLETE', reason: null),
        },
      );
      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: record,
          busy: false,
          governedWorkflow: true,
          selectedStageKey: 'business_requirements',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      expect(find.text('2 / 5'), findsOneComponent);
      // Nothing in the vocabulary is rendered for a completed step.
      for (final token in _serverReasonVocabulary) {
        expect(find.text(stageReasonMessage(token)!), findsNothing);
      }
    });

    testComponents('a missing reason renders nothing rather than a guess', (
      tester,
    ) async {
      final record = recordWith(completed: 1);
      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: record,
          busy: false,
          governedWorkflow: true,
          selectedStageKey: 'business_requirements',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      expect(find.text('1 / 5'), findsOneComponent);
      expect(find.textContaining('Held:'), findsNothing);
    });
  });

  group('a successful completion moves every surface once', () {
    test('the count, the percent and the next stage all move together', () {
      final before = recordWith(
        completed: 1,
        stageState: const {
          'business_requirements': (
            state: 'IN_PROGRESS',
            reason: 'CURRENT_CONFIRMATION_REQUIRED',
          ),
        },
      );
      final after = recordWith(completed: 2);

      // Before: one stage, 20%, and the reason the second is not complete.
      expect(before.completedStages, 1);
      expect(before.progressPercent, 20);
      expect(
        stageReasonIsYourAction(
          before.stageByKey('business_requirements')!.blockerReason,
        ),
        isTrue,
      );

      // After the write: the same record type, advanced by exactly one stage.
      expect(after.completedStages, 2);
      expect(after.progressPercent, 40);
      expect(after.stagesRemaining, 3);
      // The completed stage carries no blocker, so nothing explains a stage
      // that is done.
      expect(after.stageByKey('business_requirements')!.isComplete, isTrue);
      expect(after.stageByKey('business_requirements')!.blockerReason, isNull);
    });

    testComponents('the stepper prints the new count after the write', (
      tester,
    ) async {
      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: recordWith(completed: 1),
          busy: false,
          governedWorkflow: true,
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      expect(find.text('1 / 5'), findsOneComponent);

      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: recordWith(completed: 2),
          busy: false,
          governedWorkflow: true,
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      expect(find.text('2 / 5'), findsOneComponent);
      expect(find.text('1 / 5'), findsNothing);
      expect(find.text('20%'), findsNothing);
      expect(find.text('40%'), findsOneComponent);
    });

    testComponents(
      'the stepper renders the server percentage, not a local fraction',
      (tester) async {
        // The server owns the rule. A payload whose percentage is not the simple
        // completed/total fraction must still be rendered as the server sent it.
        tester.pumpComponent(
          AssessmentJourneyStepper(
            record: recordWith(completed: 2, progressPercent: 57),
            busy: false,
            governedWorkflow: true,
            onOpenStage: (_) {},
          ),
        );
        await tester.pump();
        expect(find.text('57%'), findsOneComponent);
        expect(find.text('40%'), findsNothing);
        expect(
          find.byElementPredicate(
            (element) =>
                element is DomElement &&
                element.component.attributes?['role'] == 'progressbar' &&
                element.component.attributes?['aria-valuenow'] == '57',
            description: 'the stepper progress bar at the server percentage',
          ),
          findsOneComponent,
        );
      },
    );
  });

  group('stale readiness cannot rewrite the record', () {
    test(
      'a readiness map that lags behind the record does not lower the count',
      () {
        // The post-write sequence is: record replaced, then readiness re-read.
        // Between those two moments readiness still describes the old state.
        // Completeness must come from the record, so the bar cannot regress and
        // then jump back — that flicker is what made the bar look broken.
        final record = recordWith(completed: 2);
        const laggingReadiness = <String, dynamic>{
          'stage_1': {'complete': true},
          'stage_2': {'complete': false},
          'stage_3': {'enterable': false},
          'stage_4': {'enterable': false},
          'stage_5': {'preview_enterable': false},
        };

        expect(record.completedStages, 2);
        expect(record.progressPercent, 40);
        // Readiness still governs entry, and it says "not yet" — which is exactly
        // why it must not also be allowed to govern the count.
        expect(
          canViewAssessmentStage('location_evidence', laggingReadiness),
          isFalse,
        );
        expect(
          canViewAssessmentStage('location_evidence', const {
            'stage_3': {'enterable': true},
          }),
          isTrue,
        );
      },
    );
  });

  group('completing stage 3 and stage 4 moves the number', () {
    test('3/5 is 60% and 4/5 is 80%', () {
      // The two steps the reader expects to see after Stage 3 (business review
      // and research goals) and Stage 4 (question review) finish. Neither is
      // reachable through a stage-write endpoint — they complete on their own
      // evidence — so the number has to come from a re-read of the record.
      expect(recordWith(completed: 2).progressPercent, 40);
      expect(recordWith(completed: 3).progressPercent, 60);
      expect(recordWith(completed: 4).progressPercent, 80);
      expect(recordWith(completed: 5).progressPercent, 100);
    });

    test('the count and the remaining figure move with the percentage', () {
      // One record, three surfaces. If any of these disagreed the reader would
      // see "3/5 stages" beside a 40% bar.
      for (final (done, pct, remaining) in const [
        (2, 40, 3),
        (3, 60, 2),
        (4, 80, 1),
        (5, 100, 0),
      ]) {
        final record = recordWith(completed: done);
        expect(record.completedStages, done);
        expect(record.progressPercent, pct, reason: '$done/5');
        expect(record.stagesRemaining, remaining, reason: '$done/5');
      }
    });

    test('a stage that only partly finished stays at the old number', () {
      // The failure this guards: a 200 write that changed nothing. The record
      // is unchanged, so the bar must be unchanged — a request succeeding is
      // not evidence that a stage completed.
      final before = recordWith(completed: 2);
      final after = recordWith(completed: 2);
      expect(after.progressPercent, before.progressPercent);
      expect(after.allStagesComplete, isFalse);
    });
  });

  group('a finished bar is painted finished, and only then', () {
    test('the finished flag is the same two numbers the width uses', () {
      // The card and the details panel both switch their fill to the success
      // token on this flag. Deriving it from `completedStages`/`totalStages` —
      // not from `status`, and not from the server's `progress_percent` — is
      // what stops a bar being painted done while the count beside it still
      // says stages remain.
      expect(recordWith(completed: 5).allStagesComplete, isTrue);
      expect(recordWith(completed: 4).allStagesComplete, isFalse);

      // Far along is not finished. 80% keeps the in-progress colour.
      expect(recordWith(completed: 4).progressPercent, 80);
      expect(recordWith(completed: 5).progressPercent, 100);
      expect(recordWith(completed: 5).stagesRemaining, 0);
    });

    test('a record with no stages is not complete', () {
      // Nothing to have finished. Without the `totalStages > 0` guard the
      // `>=` would make 0/0 read as done and paint an empty bar green.
      final empty = AssessmentRecord(
        assessmentId: 'synthetic',
        propertyId: 'synthetic',
        status: 'in_progress',
        currentStage: 1,
        currentStageKey: 'select_property',
        completedStages: 0,
        totalStages: 0,
        progressPercent: 0,
        reportAvailable: false,
        requirements: null,
        requirementsVersion: 0,
        capabilities: _capabilities,
        nextAction: const AssessmentNextAction(
          kind: 'continue',
          stageKey: 'select_property',
          label: '',
        ),
        property: null,
        stages: const [],
      );
      expect(empty.allStagesComplete, isFalse);
      expect(empty.progressPercent, 0);
    });
  });

  group('a second tap cannot start a second write', () {
    testComponents('while a write is in flight no step is a click target', (
      tester,
    ) async {
      // Requirement 7, rapid repeated clicks. The page guards with `_busy`, and
      // the stepper takes the same flag: with it set, every control renders as
      // a plain element instead of a button, so there is nothing to click and
      // no second request can be issued against a record that is mid-update.
      final record = recordWith(completed: 1);

      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: record,
          busy: false,
          governedWorkflow: false,
          selectedStageKey: 'business_requirements',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      final idle = find.byType(button).evaluate().length;
      expect(
        idle,
        greaterThan(0),
        reason: 'an idle stepper must offer its steps',
      );

      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: record,
          busy: true,
          governedWorkflow: false,
          selectedStageKey: 'business_requirements',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();
      expect(
        find.byType(button).evaluate(),
        isEmpty,
        reason: 'a busy stepper must not accept another tap',
      );
    });
  });

  group('a refused write is reported, never counted', () {
    test('the failure kind the page branches on comes from the status', () {
      // The page renders a different state per kind: no retry for an
      // authorization refusal, the server's sentence for a governance refusal,
      // a retry for a service failure. A wrong classification is what turns a
      // refusal into a silently unchanged bar.
      expect(
        const AssessmentFailure(status: 401, message: '').kind,
        AssessmentFailureKind.unauthorized,
      );
      expect(
        const AssessmentFailure(status: 403, message: '').kind,
        AssessmentFailureKind.unauthorized,
      );
      expect(
        const AssessmentFailure(status: 404, message: '').kind,
        AssessmentFailureKind.notFound,
      );
      expect(
        const AssessmentFailure(status: 409, message: '').kind,
        AssessmentFailureKind.refused,
      );
      expect(
        const AssessmentFailure(status: 422, message: '').kind,
        AssessmentFailureKind.refused,
      );
      expect(
        const AssessmentFailure(status: 500, message: '').kind,
        AssessmentFailureKind.serviceFailure,
      );
      expect(
        const AssessmentFailure(message: '').kind,
        AssessmentFailureKind.serviceFailure,
      );
      expect(
        const AssessmentFailure(status: 409, message: '').isRetryable,
        isFalse,
      );
      expect(
        const AssessmentFailure(status: 503, message: '').isRetryable,
        isTrue,
      );
    });
  });

  group('the shared indicator paints only persisted completion blue', () {
    test('completed circles and connectors use the blue action token', () {
      // The journey owns the colour for every stage. The M2 panel used to
      // override it with :has(), and the compact sheet used to force the green
      // success token with !important; either one made stages 3–5 disagree
      // with the handover the reader had already seen at stage 2.
      final journey = _webAsset('assessment-workflow.css')
          .readAsStringSync()
          .replaceAll('\r\n', '\n');
      final compact = _webAsset('sitewise_assessment_compact_responsive_v2.css')
          .readAsStringSync()
          .replaceAll('\r\n', '\n');
      final m2 = _webAsset('m2_workspace_layout.css')
          .readAsStringSync()
          .replaceAll('\r\n', '\n');

      final connector = RegExp(
        r'\.sw-assessment-journey__step--complete::before\s*\{([^}]*)\}',
      ).firstMatch(journey);
      expect(connector, isNotNull, reason: 'no completed connector rule');
      expect(connector!.group(1), contains('var(--asw-action,#1744bf)'));
      expect(connector.group(1), isNot(contains('--asw-success')));

      final circle = RegExp(
        r'\.sw-assessment-journey__step--complete\s+'
        r'\.sw-assessment-journey__circle\s*\{([^}]*)\}',
      ).firstMatch(journey);
      expect(circle, isNotNull, reason: 'no completed circle rule');
      expect(circle!.group(1), contains('var(--asw-action,#1744bf)'));
      expect(circle.group(1), isNot(contains('--asw-success')));

      final forced = compact
          .split('\n')
          .where(
            (cssLine) =>
                cssLine.contains('__step--complete') &&
                (cssLine.contains('::after') || cssLine.contains('__circle')),
          )
          .toList();
      expect(forced, isNotEmpty, reason: 'compact connector rules disappeared');
      for (final cssLine in forced) {
        expect(
          cssLine,
          contains('var(--asw-action,#1744bf)'),
          reason: cssLine,
        );
        expect(cssLine, isNot(contains('--asw-success')), reason: cssLine);
      }
      // No view-local override may reintroduce a second completion colour.
      expect(m2, isNot(contains('.sw-assessment-journey__step--complete')));
    });

    Finder completedSteps() => find.byElementPredicate(
      (element) =>
          element is DomElement &&
          (element.component.classes ?? '')
              .split(' ')
              .contains('sw-assessment-journey__step--complete'),
      description: 'steps marked COMPLETE by the persisted record',
    );

    testComponents('each completion advances circle and connector together', (
      tester,
    ) async {
      // Stage 3→4, 4→5 and Stage 5's own success are the same transition in
      // the shared component: one more COMPLETE stage from the backend, one
      // more filled blue circle and one more blue connector. Nothing here is
      // inferred from the selected checkpoint.
      for (final (before, after, label) in const [
        (2, 3, 'Stage 3 completion'),
        (3, 4, 'Stage 4 completion'),
        (4, 5, 'Stage 5 completion'),
      ]) {
        tester.pumpComponent(
          AssessmentJourneyStepper(
            record: recordWith(completed: before),
            busy: false,
            governedWorkflow: true,
            onOpenStage: (_) {},
          ),
        );
        await tester.pump();
        expect(completedSteps(), findsNComponents(before), reason: label);
        expect(find.text('✓'), findsNComponents(before), reason: label);

        tester.pumpComponent(
          AssessmentJourneyStepper(
            record: recordWith(completed: after),
            busy: false,
            governedWorkflow: true,
            onOpenStage: (_) {},
          ),
        );
        await tester.pump();
        expect(completedSteps(), findsNComponents(after), reason: label);
        expect(find.text('✓'), findsNComponents(after), reason: label);
      }
    });

    testComponents('backward navigation and a restored read keep completion', (
      tester,
    ) async {
      final restored = recordWith(completed: 4);
      for (final selected in [
        'select_property',
        'location_evidence',
        'ai_explanation',
        'assessment_report',
      ]) {
        // A fresh pump stands in for a restored session: the only input is the
        // record re-read from the server, never where the reader navigated.
        tester.pumpComponent(
          AssessmentJourneyStepper(
            record: restored,
            busy: false,
            governedWorkflow: true,
            selectedStageKey: selected,
            onOpenStage: (_) {},
          ),
        );
        await tester.pump();
        expect(completedSteps(), findsNComponents(4), reason: selected);
        expect(find.text('✓'), findsNComponents(4), reason: selected);
      }
    });

    testComponents('a refused submission never paints a blue completed step', (
      tester,
    ) async {
      final unchanged = recordWith(
        completed: 2,
        stageState: const {
          'location_evidence': (
            state: 'BLOCKED',
            reason: 'STAGE_3_CONTRACT_PREDICATES_UNSATISFIED',
          ),
        },
      );
      tester.pumpComponent(
        AssessmentJourneyStepper(
          record: unchanged,
          busy: false,
          governedWorkflow: true,
          workflowReadiness: const {
            'stage_3': {'enterable': true},
          },
          selectedStageKey: 'location_evidence',
          onOpenStage: (_) {},
        ),
      );
      await tester.pump();

      expect(completedSteps(), findsNComponents(2));
      expect(find.text('✓'), findsNComponents(2));
      expect(
        find.byElementPredicate(
          (element) =>
              element is DomElement &&
              (element.component.attributes?['aria-label'] ?? '').contains(
                'Step 3:',
              ) &&
              (element.component.attributes?['aria-label'] ?? '').endsWith(
                '— Blocked',
              ),
          description: 'the failed Stage 3 control still reports Blocked',
        ),
        findsOneComponent,
      );
    });
  });
}
