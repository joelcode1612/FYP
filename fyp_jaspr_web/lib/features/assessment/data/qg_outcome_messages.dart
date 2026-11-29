/// What the entrepreneur is told when a generation does not produce a question.
///
/// Every entry answers six questions, because a status code alone answers none
/// of them: what happened, why, whether an attempt was consumed, whether a
/// question was stored, whether recovery exists, and what to do next.
///
/// Two rules this file keeps deliberately:
///
/// * **No fingerprints, hashes or internal identifiers.** Those are audit facts
///   and they live in the execution ledger. An entrepreneur who is shown
///   `8d39f3a9…` learns nothing they can act on.
/// * **No invented codes.** Every key below was read from the backend. Where the
///   backend has no code for an outcome the brief asked for — a duplicate
///   *question* is the example — the absence is recorded here rather than
///   papered over with a message that could never be reached.
library;

/// One outcome, rendered. Immutable so a panel cannot mutate shared state.
final class QgOutcomeMessage {
  const QgOutcomeMessage({
    required this.code,
    required this.headline,
    required this.detail,
    required this.attemptConsumed,
    required this.questionStored,
    required this.recoveryAvailable,
    required this.nextStep,
    this.severity = QgOutcomeSeverity.refused,
  });

  final String code;
  final String headline;
  final String detail;
  final bool attemptConsumed;
  final bool questionStored;
  final bool recoveryAvailable;
  final String nextStep;
  final QgOutcomeSeverity severity;
}

enum QgOutcomeSeverity { success, notice, refused, blocked }

/// The code→message table. Order matters only for readability.
abstract final class QgOutcomeMessages {
  /// The success path. No server code accompanies it, so it is keyed by a
  /// client-side constant rather than a fabricated one.
  static const validated = QgOutcomeMessage(
    code: 'VALIDATED',
    headline: 'Question drafted for your review',
    detail: 'The question was generated and stored. It is waiting for you to '
        'accept or reject it; nothing has been published or fielded.',
    attemptConsumed: true,
    questionStored: true,
    recoveryAvailable: false,
    nextStep: 'Review the question, then accept it or reject it.',
    severity: QgOutcomeSeverity.success,
  );

  static const abstained = QgOutcomeMessage(
    code: 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
    headline: 'This objective cannot be answered by a customer survey',
    detail: 'The objective asks for a business decision, an internal forecast, '
        'or something already decided. No wording or option set can turn that '
        'into a respondent\'s answer, so the generator declined instead of '
        'writing a misleading question.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Rewrite the objective as something a customer can answer, then '
        'generate again.',
    severity: QgOutcomeSeverity.notice,
  );

  static const notMeasurable = QgOutcomeMessage(
    code: 'QG_OBJECTIVE_NOT_MEASURABLE',
    headline: 'The confirmed details are not enough to write a closed question',
    detail: 'The objective is a fair research aim, but a fixed-option question '
        'cannot be written from what has been confirmed so far. The response '
        'names which detail is missing.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Confirm the missing detail in the business context, then '
        'generate again.',
    severity: QgOutcomeSeverity.notice,
  );

  /// The lexical refusals. They share a cause — the wording, not the research
  /// design — so they share a next step, but each names its own banned family
  /// so the entrepreneur is not told "try again" without knowing what to change.
  static const prohibited = <String, QgOutcomeMessage>{
    'PROHIBITED_DEMAND_CLAIM': QgOutcomeMessage(
      code: 'PROHIBITED_DEMAND_CLAIM',
      headline: 'The draft claimed to measure demand',
      detail: 'A questionnaire cannot establish actual demand, so wording that '
          'says it does is refused. The attempt was used.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again. The wording is adjusted automatically; you do '
          'not need to change the objective.',
    ),
    'PROHIBITED_FORECAST': QgOutcomeMessage(
      code: 'PROHIBITED_FORECAST',
      headline: 'The draft claimed to forecast',
      detail: 'A questionnaire records what respondents say now; it cannot '
          'forecast a future outcome. The attempt was used.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again with wording that asks about stated intention '
          'rather than a forecast.',
    ),
    'PROHIBITED_VIABILITY_CLAIM': QgOutcomeMessage(
      code: 'PROHIBITED_VIABILITY_CLAIM',
      headline: 'The draft claimed the business is viable',
      detail: 'Viability and profitability are conclusions from the whole '
          'evidence base, not something one question can establish.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again; the question will measure a customer construct '
          'instead.',
    ),
    'PROHIBITED_OPTIMUM_PRICE': QgOutcomeMessage(
      code: 'PROHIBITED_OPTIMUM_PRICE',
      headline: 'The draft claimed to identify an optimal price',
      detail: 'A stated preference does not identify an optimal price.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again; ask about stated willingness or preference '
          'instead.',
    ),
    'PROHIBITED_PURCHASE_PREDICTION': QgOutcomeMessage(
      code: 'PROHIBITED_PURCHASE_PREDICTION',
      headline: 'The draft promised a purchase prediction',
      detail: 'What a respondent says they would do is not a prediction that '
          'they will purchase.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again with intention wording.',
    ),
    'PROHIBITED_WTP_CLAIM': QgOutcomeMessage(
      code: 'PROHIBITED_WTP_CLAIM',
      headline: 'The draft claimed to measure willingness to pay',
      detail: 'A closed question records a stated response, not willingness to '
          'pay in a real transaction.',
      attemptConsumed: true,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: 'Generate again with preference wording.',
    ),
  };

  /// Terminal refusals: the attempt is gone and the same act cannot be repeated.
  static const spent = QgOutcomeMessage(
    code: 'QG_AUTHORIZATION_ALREADY_SPENT',
    headline: 'This objective has used its generation attempt',
    detail: 'One consent grant covers one generation. The attempt was used, so '
        'no question was stored.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'If you still need a question for this objective, start a '
        'separately authorised recovery. It is not a retry and does not happen '
        'on its own.',
  );

  static const consentAbsent = QgOutcomeMessage(
    code: 'AI_PROCESSING_QG_CONSENT_ABSENT',
    headline: 'AI processing consent is not recorded',
    detail: 'Question generation sends confirmed business details to a language '
        'model. That requires your explicit consent, and none is on record.',
    attemptConsumed: false,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Grant AI processing consent for this assessment, then generate.',
    severity: QgOutcomeSeverity.blocked,
  );

  static const measurementNotApproved = QgOutcomeMessage(
    code: 'QG_MEASUREMENT_NOT_APPROVED',
    headline: 'No approved measurement for this objective',
    detail: 'A question may only be drafted against a measurement that has been '
        'scientifically approved for this objective. None is approved yet, so '
        'generation stops before anything is sent to a model.',
    attemptConsumed: false,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Ask for the measurement to be reviewed and approved, then '
        'generate.',
    severity: QgOutcomeSeverity.blocked,
  );

  static const pendingQuestion = QgOutcomeMessage(
    code: 'QG_OBJECTIVE_PENDING_QUESTION_EXISTS',
    headline: 'A question for this objective is already awaiting your decision',
    detail: 'One question at a time is allowed per objective, so nothing new '
        'was generated and no attempt was used.',
    attemptConsumed: false,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Review the question that is waiting, then generate again if you '
        'reject it.',
    severity: QgOutcomeSeverity.blocked,
  );

  static const attemptCeiling = QgOutcomeMessage(
    code: 'QG_OBJECTIVE_GENERATION_ATTEMPT_CEILING_REACHED',
    headline: 'All generation attempts for this objective are used',
    detail: 'The objective has reached its allowance. No further attempt will '
        'be made until the allowance changes.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Edit the objective or ask for the attempt allowance to be '
        'reviewed.',
    severity: QgOutcomeSeverity.blocked,
  );

  static const providerUnavailable = QgOutcomeMessage(
    code: 'PROVIDER_TEMPORARILY_UNAVAILABLE',
    headline: 'The language model is temporarily unavailable',
    detail: 'The provider did not accept the request. Nothing was generated.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Try again in a few minutes.',
  );

  static const providerUnknownOutcome = QgOutcomeMessage(
    code: 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
    headline: 'The model call did not complete',
    detail: 'The request timed out, so we cannot tell whether the provider '
        'produced an answer. It is not re-sent automatically, because a second '
        'call could duplicate a result that already exists.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Check whether a question appeared, then decide whether to '
        'request a recovery.',
  );

  static const persistFailed = QgOutcomeMessage(
    code: 'PERSIST_FAILED',
    headline: 'The question was generated but could not be saved',
    detail: 'The model answered and the answer passed every check, but storing '
        'it failed. Nothing is shown as a question because nothing was saved.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Report this, then request a recovery. Do not assume the question '
        'exists.',
  );

  static const staleRevision = QgOutcomeMessage(
    code: 'F01_CONFIRMATION_NOT_CURRENT',
    headline: 'Your confirmed answers changed',
    detail: 'The question was being drafted against an earlier version of your '
        'confirmed answers, so it would no longer describe your business.',
    attemptConsumed: false,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Reload the page and generate again from the current version.',
    severity: QgOutcomeSeverity.blocked,
  );

  static const policyUnavailable = QgOutcomeMessage(
    code: 'QG_FIXED_POLICY_RESOLVER_MISSING',
    headline: 'Question generation is not configured',
    detail: 'The server could not resolve the approval this objective needs '
        'before generating. This is a configuration fault, not something you '
        'did.',
    attemptConsumed: false,
    questionStored: false,
    recoveryAvailable: false,
    nextStep: 'Report this; no attempt was used and retrying will not help.',
    severity: QgOutcomeSeverity.blocked,
  );

  /// Fallback. It says what is known — nothing — rather than guessing a cause.
  static const unknown = QgOutcomeMessage(
    code: 'UNKNOWN',
    headline: 'The question could not be generated',
    detail: 'The server refused the attempt without a reason this screen '
        'recognises.',
    attemptConsumed: true,
    questionStored: false,
    recoveryAvailable: true,
    nextStep: 'Report the code shown below so the refusal can be traced.',
  );

  /// Resolve a server code to a message.
  ///
  /// `attemptSpent` is passed in because the same code can be reached with the
  /// attempt already gone; the message must not claim otherwise.
  static QgOutcomeMessage resolve(String? code, {bool attemptSpent = false}) {
    if (code == null || code.isEmpty) return validated;
    final prohibitedMatch = prohibited[code];
    if (prohibitedMatch != null) return prohibitedMatch;
    final known = _byCode[code];
    if (known != null) {
      if (attemptSpent && !known.attemptConsumed) {
        return QgOutcomeMessage(
          code: known.code,
          headline: known.headline,
          detail: known.detail,
          attemptConsumed: true,
          questionStored: known.questionStored,
          recoveryAvailable: true,
          nextStep: known.nextStep,
          severity: known.severity,
        );
      }
      return known;
    }
    return QgOutcomeMessage(
      code: code,
      headline: unknown.headline,
      detail: unknown.detail,
      attemptConsumed: attemptSpent,
      questionStored: false,
      recoveryAvailable: true,
      nextStep: unknown.nextStep,
      severity: QgOutcomeSeverity.refused,
    );
  }

  static final Map<String, QgOutcomeMessage> _byCode = <String, QgOutcomeMessage>{
    for (final message in <QgOutcomeMessage>[
      abstained,
      notMeasurable,
      spent,
      consentAbsent,
      measurementNotApproved,
      pendingQuestion,
      attemptCeiling,
      providerUnavailable,
      providerUnknownOutcome,
      persistFailed,
      staleRevision,
      policyUnavailable,
    ])
      message.code: message,
  };
}
