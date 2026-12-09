"""QG V7 persistence: write one run, persist N questions, decide once.

The store is additive and append-only. It never touches ``m2_qg_candidates``,
so historical candidates, their partial unique index and their authority CHECK
keep their exact meaning.

Identity is deterministic: a question row's id is derived from the binding plus
the temporary key plus the question digest, so re-running the same attempt
inserts nothing new and two workers racing on one question cannot both commit.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import text

from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.qg_v7 import Input, Output

RUN_NAMESPACE = uuid.UUID('6f1c5b2e-0d3a-5a4e-9c77-2b8f4d6e1a04')
QUESTION_NAMESPACE = uuid.UUID('6f1c5b2e-0d3a-5a4e-9c77-2b8f4d6e1a05')

DECISIONS = ('APPROVED', 'REJECTED')


def _bind(conn, actor_id) -> None:
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    from sitewise.services.business_context_v1 import ContextRefused
    try:
        bind_restricted_principal(conn, actor_id)
    except ContextRefused as exc:
        raise WorkflowHeld(exc.code) from None


def run_id_for(source: Input, *, input_sha256: str) -> uuid.UUID:
    binding = source.binding
    return uuid.uuid5(RUN_NAMESPACE, '|'.join([
        binding.assessment_id, binding.confirmation_id, str(binding.revision),
        binding.bcb_fingerprint, binding.bank_fingerprint, input_sha256]))


def question_id_for(source: Input, question) -> uuid.UUID:
    binding = source.binding
    return uuid.uuid5(QUESTION_NAMESPACE, '|'.join([
        binding.assessment_id, binding.confirmation_id, str(binding.revision),
        question.objective_id, question.temp_key,
        digest(question.model_dump(mode='json'))]))


def persist(engine, *, actor_id, source: Input, output: Output, receipt: dict,
            authorization_id, execution: dict) -> dict:
    """Write the run and every generated question in one transaction.

    ``execution`` states how the output was produced. It is copied, never
    inferred: a deterministic check and a live provider run must be
    distinguishable from the row alone.
    """
    input_sha = digest(source.model_dump(mode='json', by_alias=True))
    output_sha = digest(output.model_dump(mode='json'))
    # Separate genuinely authorized legacy batch attempts with identical inputs.
    # Historical V7 run identities retain their original derivation.
    identity_sha = (digest({'input_sha256':input_sha,'authorization_id':str(authorization_id)})
                    if receipt.get('generation_contract') == 'P1-QG-FIXED-OPTION-1.0' else input_sha)
    run_id = run_id_for(source, input_sha256=identity_sha)
    binding = source.binding
    created: list[str] = []
    existing: list[str] = []

    with engine.begin() as conn:
        _bind(conn, actor_id)
        if receipt.get('generation_contract')=='P1-QG-FIXED-OPTION-1.0':
            # Serialize only the short duplicate-check/write transaction, never
            # the provider request. Unique ids alone cannot prevent equal stems
            # arriving concurrently with different authorization identities.
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
                         {'key':'legacy-qg:'+binding.assessment_id})
            for question in output.generated_questions:
                authority = conn.execute(text("""SELECT to_jsonb(a)->>'restored_decision_id' AS restored_decision_id,
                    g.consent_block->'call'->>'measurement_intent_id' AS intent_id
                    FROM public.m2_qg_authorizations a
                    JOIN public.m2_qg_v7_execution_consents g ON g.consent_id=a.v7_consent_id
                    WHERE a.authorization_id=:id AND a.issued_by=:u AND a.assessment_id=:a
                      AND a.confirmation_id=:c AND a.assessment_revision=:r AND a.objective_id=:o
                      AND a.context_id=:ctx AND a.context_packet_hash=:h
                      AND a.prompt_version=:pv AND a.prompt_sha256=:ph
                      AND a.consumed_at IS NOT NULL AND g.consumed_at IS NOT NULL"""),
                    {'id':str(authorization_id),'u':str(actor_id),'a':binding.assessment_id,
                     'c':binding.confirmation_id,'r':binding.revision,'o':question.objective_id,
                     'ctx':receipt['context_id'],'h':binding.bcb_fingerprint,
                     'pv':receipt['prompt_version'],'ph':receipt['prompt_sha256']}).mappings().one_or_none()
                if (not authority or str(authority['restored_decision_id'] or '') != str(question.restored_decision_id or '')
                        or (authority['intent_id'] or None) != question.measurement_intent_id):
                    raise WorkflowHeld('QG_PERSISTENCE_AUTHORITY_MISMATCH')
                duplicate=conn.execute(text("""SELECT 1 FROM public.m2_qg_v7_questions
                    WHERE assessment_id=:a AND owner_user_id=:u
                      AND lower(regexp_replace(btrim(question_json->>'stem'),'\\s+',' ','g'))=
                          lower(regexp_replace(btrim(:stem),'\\s+',' ','g')) LIMIT 1"""),
                    {'a':binding.assessment_id,'u':str(actor_id),'stem':question.stem}).first()
                if duplicate: raise WorkflowHeld('QG_DUPLICATE_EXISTING_QUESTION')
                # The same assessment lock protects semantic duplicate checking
                # across concurrently completed requests and objective aliases.
                from sitewise.project1.qg_fixed_options import equivalent_question_measurement
                prior=conn.execute(text('''SELECT q.question_json FROM public.m2_qg_v7_questions q
                    JOIN public.m2_qg_v7_runs r ON r.run_id=q.run_id
                    WHERE q.assessment_id=:a AND q.owner_user_id=:u AND q.state<>'REJECTED'
                       '''),
                    {'a':binding.assessment_id,'u':str(actor_id)}).scalars()
                body=question.model_dump(mode='json')
                if any(equivalent_question_measurement(body,json.loads(p) if isinstance(p,str) else p) for p in prior):
                    raise WorkflowHeld('QG_DUPLICATE_MEASUREMENT')
        inserted = conn.execute(text("""
            INSERT INTO public.m2_qg_v7_runs (
                run_id, assessment_id, owner_user_id, confirmation_id,
                assessment_revision, context_id, context_packet_hash,
                bcb_fingerprint, instrument_id, instrument_version,
                bank_fingerprint, input_sha256, output_sha256, prompt_version,
                prompt_sha256, qg_authorization_id, execution_mode,
                model_provider, model_requested, model_returned,
                contract_version, input_adapter_version, receipt_json)
            VALUES (
                :run, :assessment, :owner, :confirmation, :revision, :context,
                :packet_hash, :bcb, :instrument, :instrument_version, :bank,
                :input_sha, :output_sha, :prompt_version, :prompt_sha,
                :authorization, :mode, :provider, :model_requested,
                :model_returned, :contract, :adapter, CAST(:receipt AS jsonb))
            ON CONFLICT (run_id) DO NOTHING
        """), {
            'run': str(run_id), 'assessment': binding.assessment_id,
            'owner': str(actor_id), 'confirmation': binding.confirmation_id,
            'revision': binding.revision, 'context': receipt['context_id'],
            'packet_hash': receipt['context_packet_hash'], 'bcb': binding.bcb_fingerprint,
            'instrument': binding.instrument_id,
            'instrument_version': binding.instrument_version,
            'bank': binding.bank_fingerprint, 'input_sha': input_sha,
            'output_sha': output_sha, 'prompt_version': receipt['prompt_version'],
            'prompt_sha': receipt['prompt_sha256'],
            'authorization': str(authorization_id),
            'mode': execution['execution_mode'],
            'provider': execution['model_provider'],
            'model_requested': execution['model_requested'],
            'model_returned': execution.get('model_returned'),
            'contract': 'qg-v7-draft-02', 'adapter': receipt['input_adapter'],
            'receipt': json.dumps(receipt, ensure_ascii=False),
        }).rowcount

        if inserted == 0:
            existing_run = conn.execute(text("""SELECT input_sha256,output_sha256,qg_authorization_id
                FROM public.m2_qg_v7_runs WHERE run_id=:id"""), {'id':str(run_id)}).mappings().one()
            if (str(existing_run['input_sha256']) != input_sha or str(existing_run['output_sha256']) != output_sha
                    or str(existing_run['qg_authorization_id']) != str(authorization_id)):
                raise WorkflowHeld('QG_V7_RUN_BINDING_MISMATCH')
        for question in output.generated_questions:
            body = question.model_dump(mode='json')
            row_id = question_id_for(source, question)
            wrote = conn.execute(text("""
                INSERT INTO public.m2_qg_v7_questions (
                    question_row_id, run_id, assessment_id, owner_user_id,
                    confirmation_id, assessment_revision, objective_id, temp_key,
                    question_sha256, question_json)
                VALUES (:row, :run, :assessment, :owner, :confirmation, :revision,
                        :objective, :temp_key, :sha, CAST(:body AS jsonb))
                ON CONFLICT (question_row_id) DO NOTHING
            """), {
                'row': str(row_id), 'run': str(run_id),
                'assessment': binding.assessment_id, 'owner': str(actor_id),
                'confirmation': binding.confirmation_id, 'revision': binding.revision,
                'objective': question.objective_id, 'temp_key': question.temp_key,
                'sha': digest(body), 'body': json.dumps(body, ensure_ascii=False),
            }).rowcount
            (created if wrote else existing).append(str(row_id))

    return {'run_id': str(run_id), 'run_created': inserted == 1,
            'questions_created': created, 'questions_already_existed': existing,
            'input_sha256': input_sha, 'output_sha256': output_sha}


def read(engine, *, actor_id, assessment_id) -> dict:
    out_of_scope = 0
    with engine.connect() as conn:
        _bind(conn, actor_id)
        runs = conn.execute(text("""
            SELECT run_id, confirmation_id, assessment_revision, execution_mode,
                   model_provider, model_requested, model_returned, prompt_version,
                   prompt_sha256, input_sha256, output_sha256, created_at
              FROM public.m2_qg_v7_runs
             WHERE assessment_id = :a
             ORDER BY created_at DESC
        """), {'a': str(assessment_id)}).mappings().all()
        questions = conn.execute(text("""
            SELECT question_row_id, run_id, confirmation_id, assessment_revision, objective_id, temp_key, state,
                   question_sha256, question_json, decided_by, decided_at,
                   decision_note, created_at
              FROM public.m2_qg_v7_questions
             WHERE assessment_id = :a
             ORDER BY created_at, temp_key
        """), {'a': str(assessment_id)}).mappings().all()
        from sitewise.services.live_question_revision import annotate
        questions=annotate(conn,questions,assessment_id)
        # Only the active generation's rows are the owner's current questions.
        # A previous campaign's rows stay in the database for audit and version
        # history but must not be reviewed, confirmed or counted again. They are
        # reported as a count, never silently dropped.
        from sitewise.services.qg_generation_scope import active_question_ids
        active=active_question_ids(conn, actor_id=actor_id, assessment_id=assessment_id)
        if active is not None:
            in_scope=[q for q in questions if str(q['question_row_id']) in active]
            out_of_scope=len(questions)-len(in_scope)
            questions=in_scope
    return {'runs': [dict(r) for r in runs],
            'previous_generation_question_count': out_of_scope,
            'questions': [{**dict(q),
                           'question_json': (json.loads(q['question_json'])
                                             if isinstance(q['question_json'], str)
                                             else q['question_json'])}
                          for q in questions]}


def decide(engine, *, actor_id, question_row_id, decision: str,
           note: str | None = None, assessment_id=None) -> dict:
    """One irreversible decision per question. A second attempt is refused."""
    if decision not in DECISIONS:
        raise WorkflowHeld('QG_V7_DECISION_NOT_SUPPORTED')
    with engine.begin() as conn:
        _bind(conn, actor_id)
        from sitewise.services.live_question_revision import adopted,TABLE
        if adopted(conn) and conn.execute(text(f'SELECT 1 FROM {TABLE} WHERE parent_question_id=:p'),
            {'p':str(question_row_id)}).scalar():
            raise WorkflowHeld('QG_QUESTION_VERSION_SUPERSEDED')
        row = conn.execute(text("""
            UPDATE public.m2_qg_v7_questions
               SET state = :decision, decided_by = :actor,
                   decided_at = now(), decision_note = :note
             WHERE question_row_id = :row AND state = 'UNDER_REVIEW'
               AND owner_user_id = :actor
               AND (:assessment IS NULL OR assessment_id = CAST(:assessment AS uuid))
               AND EXISTS (SELECT 1 FROM public.m2_assessments a
                            WHERE a.id=m2_qg_v7_questions.assessment_id
                              AND a.owner_user_id=:actor
                              AND a.revision=m2_qg_v7_questions.assessment_revision
                              AND a.confirmed_revision=a.revision)
            RETURNING question_row_id, state, objective_id, temp_key
        """), {'decision': decision, 'actor': str(actor_id),
               'note': note, 'row': str(question_row_id),
               'assessment': str(assessment_id) if assessment_id else None}).mappings().one_or_none()
        if row is None:
            # Distinguish "no such row" from "already decided": the second is a
            # governance refusal, the first is a caller error.
            current = conn.execute(text("""
                SELECT state FROM public.m2_qg_v7_questions WHERE question_row_id = :row AND owner_user_id=:actor AND (:assessment IS NULL OR assessment_id=CAST(:assessment AS uuid))
            """), {'row': str(question_row_id), 'actor':str(actor_id),
                 'assessment':str(assessment_id) if assessment_id else None}).scalar()
            if current is None:
                raise WorkflowHeld('QG_V7_QUESTION_NOT_FOUND')
            raise WorkflowHeld('QG_V7_QUESTION_ALREADY_DECIDED')
    return dict(row)


__all__ = ['DECISIONS', 'decide', 'persist', 'question_id_for', 'read', 'run_id_for']
