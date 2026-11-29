import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import '../../data/stage_four_five_api.dart' show QgCandidate;

/// Stage 4, section three: what the question set amounts to right now.
///
/// The brief asks for five counts and for the review surface to move them the
/// moment a decision is persisted. They are derived here, from the same records
/// the cards render, rather than held in a second copy of the state — a count
/// that can drift from the list it describes is worse than no count.
///
/// "Eligible for publication" is not a new judgement. It applies the predicates
/// `services.questionnaire_composition.classify_candidate` applies on the
/// server, in the same order, so the number shown here and the number of items
/// the release builder would accept cannot disagree without one of them being
/// wrong. The server's own release preview stays authoritative; this is a
/// count, not an authorisation.
class StageFourReviewSummary extends StatelessComponent {
  const StageFourReviewSummary({
    super.key,
    required this.candidates,
    required this.currentRevision,
    this.target = 3,
    this.busy = false,
  });

  final List<QgCandidate> candidates;

  /// The revision the page is reviewing at. A candidate raised against another
  /// revision is stale and cannot be published, so it is counted separately
  /// from "approved" rather than inflating it.
  final int? currentRevision;

  /// How many additional questions the stage is aiming for.
  final int target;

  final bool busy;

  static const String _approved = 'APPROVE_FOR_REVIEW';
  static const String _rejected = 'REJECT';

  /// A candidate whose wording exists and whose option set is answerable.
  ///
  /// The composer refuses an item with fewer than two usable options, because a
  /// closed question with one answer is not a measurement. The same threshold
  /// is used here so the two cannot disagree about what is publishable.
  bool _hasUsableOptions(QgCandidate candidate) {
    final usable = candidate.options
        .where((opt) => opt.code.trim().isNotEmpty && opt.label.trim().isNotEmpty)
        .length;
    return usable >= 2;
  }

  bool _isCurrent(QgCandidate candidate) {
    final revision = candidate.assessmentRevision;
    if (revision == null || currentRevision == null) return false;
    return revision == currentRevision;
  }

  /// The generator records `STRUCTURALLY_VALID`/`UNDER_REVIEW`/`SOURCE_BOUND`
  /// and older fixtures recorded `PASS`, so a bare equality test would report a
  /// perfectly valid candidate as not validated.
  static bool _affirmative(String? status) {
    if (status == null || status.isEmpty) return false;
    final token = status.toUpperCase();
    return token == 'PASS' ||
        token.startsWith('STRUCTURALLY_VALID') ||
        token.startsWith('UNDER_REVIEW') ||
        token.startsWith('SOURCE_BOUND');
  }

  /// Whether an owner intention is recorded for this question.
  ///
  /// This is the publication gate's own predicate: `classify_candidate` refuses
  /// an item whose recorded intention is absent or does not fit the question's
  /// option set, and the release builder will not compose it. A multiple-choice
  /// intention is a set, so the test is on the set, not on the singular column.
  bool _hasIntention(QgCandidate candidate) {
    if (candidate.responseFormat == 'MULTIPLE_CHOICE') {
      return candidate.review.expectedOptionCodes.isNotEmpty;
    }
    final code = candidate.review.expectedOptionCode;
    return code != null && code.isNotEmpty;
  }

  bool _eligibleForPublication(QgCandidate candidate) {
    return candidate.review.decision == _approved &&
        _hasIntention(candidate) &&
        candidate.candidateState.toUpperCase() == 'VALIDATED' &&
        _affirmative(candidate.structuralStatus) &&
        _affirmative(candidate.semanticStatus) &&
        _affirmative(candidate.provenanceStatus) &&
        _isCurrent(candidate) &&
        candidate.question.trim().isNotEmpty &&
        _hasUsableOptions(candidate);
  }

  @override
  Component build(BuildContext context) {
    // An abstention is a research answer, not a question awaiting a decision, so
    // it is excluded from "awaiting review" and named on its own.
    final abstained = candidates
        .where((c) => c.candidateState.toUpperCase() == 'ABSTAINED')
        .length;
    final questions = candidates
        .where((c) => c.candidateState.toUpperCase() != 'ABSTAINED')
        .toList();

    final approved = questions
        .where((c) => c.review.decision == _approved)
        .length;
    final rejected = questions
        .where((c) => c.review.decision == _rejected)
        .length;
    final awaiting = questions
        .where((c) => c.review.decision == null || c.review.decision!.isEmpty)
        .length;
    final publishable = candidates.where(_eligibleForPublication).length;
    final staleApproved = questions
        .where((c) =>
            c.review.decision == _approved && !_isCurrent(c))
        .length;
    // A question whose review has not been decided and which has no owner
    // intention is waiting on the entrepreneur for two things, not one. It is
    // counted separately because the intention is a distinct input that no
    // amount of reviewing supplies.
    final awaitingIntention = questions
        .where((c) =>
            (c.review.decision == null || c.review.decision!.isEmpty) &&
            !_hasIntention(c))
        .length;
    // Approved before the intention requirement existed. These are not
    // publishable and are named as incomplete rather than silently dropped from
    // the eligible count — a discrepancy the owner cannot see is a defect.
    final approvedWithoutIntention = questions
        .where((c) => c.review.decision == _approved && !_hasIntention(c))
        .length;

    final rows = <(String, int, String)>[
      ('Generated', questions.length, 'Persisted candidates for this assessment.'),
      ('Approved', approved, 'Questions you have approved for review.'),
      ('Awaiting review', awaiting, 'No decision recorded yet.'),
      (
        'Awaiting your intended option',
        awaitingIntention,
        'Undecided, and no owner intention recorded. Approving needs both.',
      ),
      ('Rejected', rejected, 'Questions you rejected.'),
      (
        'Eligible for publication',
        publishable,
        'Approved with a valid owner intention, validated, source-bound, '
            'current, worded, with at least two usable options.',
      ),
    ];

    return section(classes: 'p1-s4summary', [
      div(classes: 'p1-s4summary__head', [
        h3(classes: 'p1-card__title', [
          Component.text('Question review summary'),
        ]),
        if (busy)
          span(classes: 'p1-s4summary__busy', [
            Component.text('Updating…'),
          ]),
      ]),
      p(classes: 'p1-muted', [
        Component.text(
          'These counts describe the generated questions only. The fixed '
          'governed core is not reviewed here and is not counted.',
        ),
      ]),
      dl(classes: 'p1-s4summary__counts', [
        for (final (label, value, note) in rows) ...[
          dt([
            Component.text(label),
            span(classes: 'p1-s4summary__note', [Component.text(note)]),
          ]),
          dd([Component.text('$value')]),
        ],
      ]),
      if (publishable < target)
        p(classes: 'p1-notice p1-notice--soft', [
          strong(classes: 'p1-notice__title', [
            Component.text('$publishable of $target publishable'),
          ]),
          Component.text(
            ' The target is a functional aim, not a quota. A question is only '
            'counted here when it has been generated from an eligible approved '
            'objective, approved by you, and is answerable as written.',
          ),
        ]),
      if (staleApproved > 0)
        p(classes: 'p1-notice p1-notice--soft', [
          strong(classes: 'p1-notice__title', [
            Component.text('$staleApproved approved but stale'),
          ]),
          Component.text(
            ' Approved against an earlier confirmation revision, so not '
            'publishable until regenerated against the current one.',
          ),
        ]),
      if (approvedWithoutIntention > 0)
        p(classes: 'p1-notice p1-notice--soft', [
          strong(classes: 'p1-notice__title', [
            Component.text(
              '$approvedWithoutIntention approved without your intended option',
            ),
          ]),
          Component.text(
            ' Approved before an intended option was required. They are '
            'incomplete for the current publication requirement and are not '
            'counted as eligible. Select your intended option on the question, '
            'then approve it again to complete the record.',
          ),
        ]),
      if (abstained > 0)
        p(classes: 'p1-muted', [
          Component.text(
            '$abstained objective${abstained == 1 ? '' : 's'} produced a '
            'justified abstention rather than a question. An abstention is a '
            'research answer: it names a fact the model would have had to '
            'invent, and it is not counted as a question or as awaiting review.',
          ),
        ]),
    ]);
  }
}
