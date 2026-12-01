import 'package:sitewise_jaspr_web/features/assessment/presentation/components/project1_research_stage_panel.dart';
import 'package:test/test.dart';

/// The Stage 4 candidate feed names its objective with one identity; the
/// workspace row carries another. These cases pin the mapping that decides
/// which question appears under which objective.
///
/// The rule under test is an identity lookup: a candidate can only appear under
/// an objective whose own provenance names it. None of these cases re-point a
/// candidate, which is why the unmatched case below must stay unmatched.
void main() {
  const proposal = 'a59f0bc7-6185-5c14-86d2-e21f9930cca3';
  const versionId = '20829401-ed91-460c-a83c-51d44df292ae';

  group('fixed objective', () {
    test('a candidate keyed by registry code matches its objective', () {
      final aliases = objectiveIdentityAliases({
        'objective_id': 'O3',
        'objective_version': 'v-3',
        'proposal_id': null,
      });
      expect(aliases, contains('O3'));
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'O3',
        ),
        isTrue,
      );
    });

    test('a fixed objective does not adopt a proposal candidate', () {
      final aliases = objectiveIdentityAliases({'objective_id': 'O3'});
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'proposal:$proposal',
        ),
        isFalse,
      );
    });
  });

  group('proposal objective', () {
    test('the admitted objective code and its proposal both address the row', () {
      // What the workspace read actually returns: the row is addressed by its
      // version uuid, while its provenance names O1 and the proposal.
      final aliases = objectiveIdentityAliases({
        'objective_id': versionId,
        'admitted_objective_id': 'O1',
        'proposal_id': proposal,
      });
      expect(aliases, containsAll(<String>['O1', 'proposal:$proposal']));
    });

    test('a contract-2.1 candidate matches through the derived proposal id', () {
      // Contract 2.1 carries no admission row, so the candidate's objective
      // identity is the derived string and `proposal_id` is null.
      final aliases = objectiveIdentityAliases({
        'objective_id': versionId,
        'admitted_objective_id': 'O1',
        'proposal_id': proposal,
      });
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'proposal:$proposal',
          candidateProposalId: null,
          objectiveProposalId: proposal,
        ),
        isTrue,
      );
    });

    test('a candidate whose admission row exists matches by proposal id', () {
      final aliases = objectiveIdentityAliases({'proposal_id': proposal});
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'SOMETHING_ELSE',
          candidateProposalId: proposal,
          objectiveProposalId: proposal,
        ),
        isTrue,
      );
    });
  });

  group('admitted objective', () {
    test('the admission code alone is enough to bind its candidate', () {
      final aliases = objectiveIdentityAliases({
        'objective_id': versionId,
        'admitted_objective_id': 'O1',
        'proposal_id': null,
      });
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'O1',
        ),
        isTrue,
      );
    });

    test('a different admission code does not bind', () {
      final aliases = objectiveIdentityAliases({
        'objective_id': versionId,
        'admitted_objective_id': 'O1',
      });
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: 'O2',
        ),
        isFalse,
      );
    });
  });

  group('unmatched objective', () {
    test('a row with no usable identity matches nothing', () {
      // This is the state the live page was in: the row carried only its
      // version uuid, so every candidate fell through and Section B reported
      // "no candidates" for an assessment that held six.
      final aliases = objectiveIdentityAliases({'objective_id': versionId});
      expect(aliases, <String>{versionId});
      for (final candidate in const [
        'O3',
        'proposal:$proposal',
        'proposal:0546224c-0518-52d4-bf77-d1d516b089d2',
      ]) {
        expect(
          candidateBelongsToObjective(
            aliases: aliases,
            candidateObjectiveId: candidate,
          ),
          isFalse,
          reason: '$candidate must not attach to an unrelated objective',
        );
      }
    });

    test('an unadmitted proposal is not adopted by an admitted objective', () {
      // `proposal:eeb89e19…` was never admitted. It must not appear under the
      // objective that a different proposal was admitted as.
      final aliases = objectiveIdentityAliases({
        'objective_id': versionId,
        'admitted_objective_id': 'O1',
        'proposal_id': proposal,
      });
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId:
              'proposal:eeb89e19-2a2a-5ea0-95c7-bb90840eddf5',
        ),
        isFalse,
      );
    });

    test('empty aliases never match', () {
      final aliases = objectiveIdentityAliases({
        'objective_id': '',
        'admitted_objective_id': null,
        'proposal_id': '',
      });
      expect(aliases, isEmpty);
      expect(
        candidateBelongsToObjective(
          aliases: aliases,
          candidateObjectiveId: '',
        ),
        isFalse,
      );
    });
  });
}
