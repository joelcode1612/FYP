/// Owner-readable explanations for the backend's readiness refusal codes.
///
/// The backend refuses publication and policy work with stable machine codes.
/// A code on its own tells an owner nothing: `CQ_ADOPTED_WHOLE_POOL_ROUTING_
/// REQUIRED` does not say which questions, and `AR_EGD_APPROVED_EVIDENCE_
/// CATALOGUE_REQUIRED` does not say what "approved" means. Each entry below
/// answers the same three questions — what is incomplete, what it affects, and
/// what to do next — and nothing more.
///
/// **This is a dictionary, not a rule engine.** It never decides whether a
/// blocker is present and never re-derives readiness: the code comes from the
/// backend's own readiness response, and this module only explains it. A code
/// with no entry is shown verbatim with an explicit "no explanation recorded",
/// because inventing a cause for an unknown refusal would be worse than
/// admitting the gap.
library;

/// One refusal code, explained.
class ReadinessBlockerCopy {
  const ReadinessBlockerCopy({
    required this.code,
    required this.title,
    required this.incomplete,
    required this.affects,
    required this.nextStep,
    this.explained = true,
  });

  final String code;

  /// A short owner-facing name for the blocker.
  final String title;

  /// What is incomplete, in one sentence.
  final String incomplete;

  /// Which questions or preparation steps it touches.
  final String affects;

  /// The single next act available to the owner.
  final String nextStep;

  /// False when this build has no entry for the code.
  final bool explained;
}

const _catalogue = <String, ReadinessBlockerCopy>{
  'RD_CONFIRMED_POOL_EMPTY': ReadinessBlockerCopy(
    code: 'RD_CONFIRMED_POOL_EMPTY',
    title: 'No confirmed question pool',
    incomplete:
        'The assessment has no confirmed question pool, so there is nothing '
        'for routing or an execution policy to apply to.',
    affects:
        'Every question. Routing dispositions, the EGD-CS evidence catalogue '
        'and publication all start from the confirmed pool.',
    nextStep:
        'Confirm a question selection in Section 1. Publication cannot begin '
        'before a pool exists.',
  ),
  'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED': ReadinessBlockerCopy(
    code: 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
    title: 'One current owner disposition required',
    incomplete:
        'A confirmed question does not have exactly one current owner '
        'disposition: an adopted conditional rule bound to this revision, or a '
        'confirmed independent applicability.',
    affects:
        'The listed questions only. Each needs its own decision; a proposal is '
        'never adopted on the owner\'s behalf.',
    nextStep:
        'Open the routing review queue and adopt, reject or confirm each listed '
        'question. If a design was adopted against an earlier revision it must '
        'be reviewed again.',
  ),
  'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED': ReadinessBlockerCopy(
    code: 'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED',
    title: 'Whole-pool routing is not adopted yet',
    incomplete:
        'The composed questionnaire cannot be built because the whole confirmed '
        'pool does not yet have one adopted disposition per question.',
    affects:
        'Publication, and every EGD-CS step that compiles against the pool.',
    nextStep:
        'Resolve the routing dispositions listed under Adaptive design, then '
        'return to publication.',
  ),
  'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT': ReadinessBlockerCopy(
    code: 'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT',
    title: 'Valid routing results already exist for this pool',
    incomplete:
        'Nothing is incomplete. This exact pool — the same questions, question '
        'versions and research context — already has Adaptive Routing results '
        'that the server counts as valid, so generating again would discard '
        'nothing and improve nothing.',
    affects:
        'A further Adaptive Routing generation only. The recorded designs, '
        'their review and their adoption are unaffected.',
    nextStep:
        'Review and adopt the recorded dispositions in step 3. If the pool, a '
        'question version or the research context changes, the earlier results '
        'become outdated and generation is offered again.',
  ),
  'RD_ADAPTIVE_EXECUTION_IN_PROGRESS': ReadinessBlockerCopy(
    code: 'RD_ADAPTIVE_EXECUTION_IN_PROGRESS',
    title: 'An Adaptive Routing call is already in progress',
    incomplete:
        'A consent has been recorded for this pool and its call has not '
        'completed. Only one call may run at a time.',
    affects:
        'A second generation. The running call is not affected and must not be '
        'duplicated.',
    nextStep:
        'Wait for the running call to finish, then refresh. If it never '
        'completes, the call must be resolved before another one is offered.',
  ),
  'AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED': ReadinessBlockerCopy(
    code: 'AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED',
    title: 'The evidence catalogue is not approved',
    incomplete:
        'The mapping from each question to the research requirement it '
        'evidences has not been approved by the owner. The catalogue is the '
        'scientific claim that these questions measure those requirements.',
    affects:
        'The execution policy. It cannot be prepared or adopted without an '
        'approved catalogue.',
    nextStep:
        'Prepare the exact evidence catalogue, read it, and approve it '
        'explicitly. Approval is a separate act from adopting the policy.',
  ),
  'AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED': ReadinessBlockerCopy(
    code: 'AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED',
    title: 'The execution policy is not adopted',
    incomplete:
        'No execution policy has been adopted for this exact release, so the '
        'questionnaire has no authorised completion condition.',
    affects: 'Publication and the questionnaire\'s completion rule.',
    nextStep:
        'Review the prepared policy for this revision and adopt that exact '
        'manifest. A prepared policy is never an adopted one.',
  ),
  'RD_ADAPTIVE_OUTCOME_UNKNOWN': ReadinessBlockerCopy(
    code: 'RD_ADAPTIVE_OUTCOME_UNKNOWN',
    title: 'The last call has no recorded outcome',
    incomplete:
        'A consented call was spent and never returned an answer before its own '
        'timeout ran out. The request may have reached the provider, so the '
        'result may already exist somewhere and be unreadable here.',
    affects:
        'A new generation only. Any design recorded from an earlier, completed '
        'call is unaffected, and nothing already adopted is withdrawn.',
    nextStep:
        'Reconcile the earlier attempt before generating again. Re-dispatching '
        'would be a second paid call for work that may already have happened.',
  ),
  'RD_POOL_AUTHORIZATION_EXPIRED': ReadinessBlockerCopy(
    code: 'RD_POOL_AUTHORIZATION_EXPIRED',
    title: 'The recorded consent expired',
    incomplete:
        'The consent was recorded but not executed within its one-hour window. '
        'Nothing was sent to the provider, so nothing was lost.',
    affects:
        'One new dispatch. Recorded designs, their review and their adoption '
        'are untouched, and any completed result stays current.',
    nextStep:
        'Re-read the disclosure and record a fresh consent. A renewal is a new '
        'decision, not an extension of the old one.',
  ),
  'RD_POOL_AUTHORIZATION_OUTDATED': ReadinessBlockerCopy(
    code: 'RD_POOL_AUTHORIZATION_OUTDATED',
    title: 'The recorded consent no longer matches this pool',
    incomplete:
        'The pool, a question version, the prompt or the research context moved '
        'after the consent was recorded, so the grant no longer describes what '
        'would be sent.',
    affects:
        'One new dispatch. Results recorded for the earlier pool are kept for '
        'reference and are not treated as authority for this one.',
    nextStep:
        'Re-read the disclosure — it now describes the current pool — and '
        'record a fresh consent.',
  ),
  'RD_ADAPTIVE_EXECUTION_FAILED': ReadinessBlockerCopy(
    code: 'RD_ADAPTIVE_EXECUTION_FAILED',
    title: 'The last call returned no usable design',
    incomplete:
        'The provider call completed but the answer failed schema, validation '
        'or provider checks, so no design was recorded from it. The consent '
        'that authorised it is spent.',
    affects:
        'One new dispatch. The single-use grant is consumed, so a retry needs '
        'its own permission rather than a reuse of the old one.',
    nextStep:
        'Re-read the disclosure and record a fresh consent to retry, or resolve '
        'the recorded failure first.',
  ),
  'RD_POOL_AUTHORIZATION_SUPERSEDED': ReadinessBlockerCopy(
    code: 'RD_POOL_AUTHORIZATION_SUPERSEDED',
    title: 'The recorded consent was retired',
    incomplete:
        'This grant was superseded by a later one for the same pool. It is kept '
        'on file so the calls it dispatched stay readable, but it can never '
        'authorise another call.',
    affects:
        'One new dispatch only. Nothing already executed or adopted changes.',
    nextStep:
        'Use the current consent, or record a fresh one if none is live.',
  ),
};

/// Explains [code]. [questionIds] and [count] only add a concrete subject line;
/// they never change what the code means.
ReadinessBlockerCopy explainReadinessBlocker(
  String code, {
  List<String> questionIds = const [],
  int? count,
}) {
  final base = _catalogue[code];
  if (base == null) {
    return ReadinessBlockerCopy(
      code: code,
      title: code,
      incomplete:
          'The backend refused this step with a code this build has no '
          'explanation for.',
      affects: 'Unknown — the refusal names no affected question here.',
      nextStep:
          'Report this code so its cause can be documented. Do not work around '
          'it.',
      explained: false,
    );
  }
  final subject = count ?? questionIds.length;
  if (subject <= 0 || !base.affects.startsWith('The listed questions')) {
    return base;
  }
  return ReadinessBlockerCopy(
    code: base.code,
    title: base.title,
    incomplete: base.incomplete,
    affects:
        '$subject confirmed question${subject == 1 ? '' : 's'} need a '
        'decision. Each needs its own; a proposal is never adopted on the '
        'owner\'s behalf.',
    nextStep: base.nextStep,
    explained: base.explained,
  );
}
