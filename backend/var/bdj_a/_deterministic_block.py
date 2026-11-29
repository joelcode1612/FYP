#: The "instruction" a deterministic evaluation runs. There is no prompt, so the
#: attempt's ``prompt_version`` names the pinned ruleset and ``prompt_hash`` is
#: that ruleset's own SHA-256. Nothing recorded here claims a model or a provider.
DETERMINISTIC_PROMPT_VERSION = 'DETERMINISTIC_RULESET'
DETERMINISTIC_MODEL = 'NONE'
DETERMINISTIC_EXECUTION_MODE = 'DETERMINISTIC_RULE_EVALUATION'


def run_deterministic(*, packet: dict, actor_id: UUID, runtime_engine,
                      current_fingerprint: Callable[[], str]) -> dict:
    """Evaluate the pinned catalogue and persist the result. No provider is used.

    This is the execution path for ``EXPANDED_A``. It shares the governed
    plumbing with ``run_model_assisted`` -- the same ruleset resolution, run
    provisioning, attempt ledger, result store and classification -- and omits
    only the parts that exist to govern a provider: consent for AI processing,
    the synthetic/real-data disclosure predicate, the real-data authorization,
    and the runner itself.

    What it therefore cannot do is fabricate a provider record. It reserves one
    attempt slot, because ``project1_ai.bdj_results`` has a foreign key to
    ``project1_ai.attempts`` and a result without an attempt cannot exist at all;
    but it reserves it with ``provider_dispatched=False``, no model identity, no
    token count and no provider receipt, and the attempt's "instruction" is the
    pinned ruleset rather than a prompt. The row states what happened: an
    evaluation ran, and nothing was dispatched.

    The output digest is computed from the evaluation's own output. It is not a
    provider receipt and is not presented as one; the column is ``output_digest``
    and C1 requires it exactly when ``execution_outcome='returned'``.
    """
    from sitewise.project1 import bdj_policy
    from sitewise.project1.runs import deterministic_policy_fingerprint

    instrument = packet.get('instrument_version', '')
    binding = resolve_ruleset(instrument)
    rules = binding.module
    require_supported_instrument(rules, instrument)
    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)
    if not bdj_policy.is_deterministic(policy):
        # A model-assisted policy must not reach this function: it would record
        # a deterministic execution mode for a run that dispatched a provider.
        raise WorkflowHeld('BDJ_POLICY_NOT_DETERMINISTIC')

    fingerprint = packet['source_fingerprint']
    assessment_id = UUID(str(packet['assessment_id']))
    revision = packet['assessment_revision']

    run_id = ensure_run(
        runtime_engine, actor_id, assessment_id, revision, fingerprint,
        rules_version=binding.version,
        policy_fingerprint=deterministic_policy_fingerprint(binding.version))

    request_hash = hashlib.sha256(canonical({
        'source_fingerprint': fingerprint,
        'rules_version': binding.version,
        'rules_sha256': binding.sha256,
        'instrument_version': instrument,
        'assessment_revision': revision,
    }).encode('utf-8')).hexdigest()

    ledger = PostgresAttemptLedger(runtime_engine, actor_id, run_id)
    attempt = ledger.reserve('BDJ', DETERMINISTIC_PROMPT_VERSION,
                             binding.sha256, request_hash)
    store = BdjResultStore(runtime_engine, actor_id, run_id,
                           payload_custody=LocalKeyCustody())

    # ``model_runner=None`` is the whole point: BDJEngine.review() takes the
    # deterministic branch for this policy and never reaches the dispatch block.
    review_result = BDJEngine(rules, model_runner=None).review(
        packet, recheck_current=current_fingerprint, policy=policy)

    if review_result['outcome'] == 'held':
        # No usable ruleset. The engine returned before evaluating, so there is
        # nothing to bind a result row to; the response says so and the reserved
        # attempt remains the record of the refusal.
        return _response(None, packet, 'held')

    output_digest = hashlib.sha256(canonical({
        'outcome': review_result['outcome'],
        'findings': review_result['findings'],
        'policy': review_result['policy'],
        'source_fingerprint': fingerprint,
    }).encode('utf-8')).hexdigest()
    ledger.finish(attempt, 'returned', output_digest)

    result_id = store.persist(
        attempt, review_result, 'returned',
        output_digest=output_digest,
        ruleset_version=binding.version,
        prompt_version=DETERMINISTIC_PROMPT_VERSION,
        model_requested=DETERMINISTIC_MODEL,
        execution_mode=DETERMINISTIC_EXECUTION_MODE,
        provider_dispatched=False,
        model_returned=None,
        review_reason=('CANDIDATE_VALIDATION_FAILED'
                       if review_result.get('outcome') == 'rejected' else None),
        source_fingerprint=fingerprint,
        sources=_sources(packet),
        validations=_validations(review_result))
    stored = store.read(result_id)
    return _response(stored, packet, stored['review_outcome'])
