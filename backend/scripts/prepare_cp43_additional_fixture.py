"""CP-ARD-43 — replace the misidentified TEST ONLY fixture, and keep the old one.

What went wrong
---------------
The TEST ONLY rule created at CP-ARD-36 carried ``question_id = 'Q05'`` — a
governed fixed-core question. Nothing refused it. The consequence was visible in
the report: two show conditions for Q05, the contract's and the fixture's, and
the fixture's was never honoured by the runtime because ``cq_runtime`` reads a
fixed item's gate from ``policy['item_show_gate']``, not from
``project1.routing_design_rules``.

Why it happened is worth recording, because it was not simple carelessness.
``routing_design_semantics.assess_relationship`` resolves a construct reading by
question id, and only the governed fixed questions and the six round-4 pretest
questions (``TESTQ-A1-1`` … ``TESTQ-A4-1``) have one. An invented identity like
``AQ-ARD-T01`` produces ``source_construct='unknown construct'`` and an
unresolvable necessity/sufficiency pair, so the store would refuse the adoption.
Q05 was reachable; a legitimate additional-question identity looked like it was
not. It was — the pretest identities are exactly what the fixture should have
used.

What this script does
---------------------
1. Creates a TEST ONLY candidate on ``TESTQ-A1-2``, a pretest question with a
   recorded construct reading, so the semantic verdict is genuinely assessable.
2. Records the semantic state it actually computed, instead of asserting VALID
   with a note claiming it was computed.
3. Adopts it through the governed path, with a new ``TESTONLY-`` receipt.
4. Supersedes the Q05 rule and its candidate — **not** deleted. The old row keeps
   its question_id and its status so the history of what was once in force
   survives.
5. Records both transitions in ``routing_design_events``.

Idempotent: re-running finds the corrected rule and does nothing.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/prepare_cp43_additional_fixture.py
"""
from __future__ import annotations

import hashlib
import os
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
POPULATED_PROPERTY = 'TEST-ONLY-ARD-POP'
ALLOWED_SUFFIX = '_tests'

MARKER = 'TEST_ONLY_FIXTURE'
REVISION = 1
NEW_CANDIDATE_ID = 'TESTONLY-ARD-A1-2-ROUTING'
NEW_RECEIPT = 'TESTONLY-ARD-20261129-02'
NEW_REVIEW_RECEIPT = 'REVIEW-ARD-TESTONLY-02'
SUPERSEDE_RECEIPT = 'SUPERSEDE-ARD-20261129-01'

#: A pretest question with a recorded construct reading, distinct from R4-03's
#: TESTQ-A4-1 so the two fixtures cannot be confused in a report.
QUESTION_ID = 'TESTQ-A1-2'
QUESTION_VERSION = 'TESTONLY-TESTQ-A1-2/1'


def _load_profile() -> None:
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())


def _guard_database() -> str:
    url = os.environ.get('DATABASE_URL', '')
    database = url.rsplit('/', 1)[-1].split('?')[0]
    if not database.endswith(ALLOWED_SUFFIX):
        raise SystemExit(f'refusing to run against {database!r}: this script only '
                         f'writes to a database ending in {ALLOWED_SUFFIX!r}')
    return database


def _find_populated() -> tuple[str, str, str]:
    """(m2_assessment_id, owner_user_id, business_context_id) for the fixture."""
    # Read as a principal that can see every row. project1.* and the M2/QG tables
    # are RLS-scoped to project1.actor_id, so the application role with no actor
    # bound returns 0 rows for a query that has nothing to do with permissions.
    import principal_counts
    conn = principal_counts.connect('superuser')
    try:
        with conn.cursor() as cur:
            # The business context is not on m2_assessments; the existing
            # candidate row is the authoritative statement of which context this
            # assessment's designs were bound to, so it is read rather than guessed.
            cur.execute("""
                SELECT a.id, a.owner_user_id, c.business_context_id
                  FROM public.m2_assessments a
                  JOIN public.m2_assessment_links l
                    ON l.m2_assessment_id = a.id AND l.revoked_at IS NULL
                  JOIN public.assessment p
                    ON p.assessment_id = l.marketplace_assessment_id
                  JOIN project1.routing_design_candidates c
                    ON c.assessment_id = a.id
                 WHERE p.property_id = %s
                 ORDER BY a.created_at, c.created_at
                 LIMIT 1
            """, (POPULATED_PROPERTY,))
            row = cur.fetchone()
    finally:
        conn.close()
    if row is None:
        raise SystemExit('the populated TEST ONLY fixture was not found')
    return str(row[0]), str(row[1]), str(row[2])


def _create_candidate(*, m2_id: str, context_id: str) -> str:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_semantics as SEM
    from sitewise.project1 import routing_design_store as store

    class _Condition:
        __slots__ = ('fact', 'operator', 'values')

        def __init__(self, fact, operator, values):
            self.fact, self.operator, self.values = fact, operator, tuple(values)

    conditions = [_Condition('Q02_VISIBLE', 'IS_TRUE', ()),
                  _Condition('Q04_ANSWER', 'EQ', ('SUBSTANTIVE_NONZERO',))]
    effect = 'ADMIT'

    verdict = SEM.assess_relationship(question_id=QUESTION_ID,
                                      conditions=conditions,
                                      routing_effect=effect)
    if list(verdict.defects):
        raise SystemExit('the fixture is not semantically valid '
                         f'({list(verdict.defects)}); refusing to adopt it')
    # The state is derived from the verdict rather than declared. Both clauses
    # must be assessed for the rule to be more than an assertion; an UNRESOLVED
    # pair is recorded as such and the store will refuse the adoption, which is
    # the correct outcome rather than a fixture that claims a clean bill.
    resolved = (verdict.cause_necessity != 'UNRESOLVED'
                and verdict.cause_sufficiency != 'UNRESOLVED')
    semantic_state = 'VALID' if resolved else 'UNRESOLVED'
    if semantic_state != 'VALID':
        raise SystemExit('the fixture verdict is unresolved; it cannot be adopted '
                         f'(necessity={verdict.cause_necessity}, '
                         f'sufficiency={verdict.cause_sufficiency})')

    payload = {
        'candidate_id': NEW_CANDIDATE_ID,
        'contract_version': 'p1-routing-design/1.2',
        'design_title': ('TEST ONLY — exercise the engine: admit TESTQ-A1-2 only '
                         'when the presence question is shown and existing use is '
                         'substantive'),
        'related_objectives': ['TEST-OBJ-A4'],
        'related_questions': [QUESTION_ID],
        'research_contribution': ('None. This design exists to exercise the '
                                  'adoption and rule-writing path, and it makes '
                                  'no research claim.'),
        'research_limitation': ('It is a fixture. It is never applied to a '
                                'respondent and must not be read as an adaptive '
                                'design decision.'),
        'cause_conditions': [
            {'fact': 'Q02_VISIBLE', 'operator': 'IS_TRUE', 'values': []},
            {'fact': 'Q04_ANSWER', 'operator': 'EQ',
             'values': ['SUBSTANTIVE_NONZERO']},
        ],
        'logical_operator': 'ALL',
        'routing_effects': [{'question_id': QUESTION_ID, 'effect': effect}],
        'measurement_implications': ('None. A fixture does not change a '
                                     'denominator.'),
        'scientific_uncertainties': ('Not assessed. A fixture is not a '
                                     'scientific proposal.'),
    }
    record = {
        'call_id': 'TESTONLY-ARD-02',
        'configuration_id': 'TEST-ONLY-FIXTURE',
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': 'TEST-ONLY-NO-PROMPT',
        'prompt_fingerprint': hashlib.sha256(b'no prompt: fixture').hexdigest(),
        'context_digest': hashlib.sha256(f'fixture:{m2_id}'.encode()).hexdigest(),
        'request_sha256': hashlib.sha256(
            f'fixture:{NEW_CANDIDATE_ID}:{m2_id}'.encode()).hexdigest(),
        'answer_origin': MARKER,
        'assessment_id': m2_id,
        'assessment_revision': REVISION,
        'business_context_id': context_id,
        'objective_id': 'TEST-OBJ-A4',
        'question_id': QUESTION_ID,
        # An additional question has no governed catalogue version, so the
        # candidate records its own. Marked TESTONLY so it can never be read as a
        # contract version — the resolver's documented fallback is exactly this
        # field, and leaving it None is what made the binding unresolved.
        'question_version': QUESTION_VERSION,
        'parsed_response': {'proposals': [payload]},
        'structural_validation': [{
            'candidate_id': NEW_CANDIDATE_ID, 'decision': 'PROPOSE',
            'outcome': 'ACCEPTED', 'codes': [], 'defects': list(verdict.defects),
            'semantics': {
                'semantic_state': semantic_state,
                # Recorded, not described as computed: the reader can see which
                # verdict produced this state without trusting a comment.
                'cause_necessity': verdict.cause_necessity,
                'cause_sufficiency': verdict.cause_sufficiency,
                'facts_read': [c.fact for c in conditions],
                'logical_operator': 'ALL',
                'effects': [{'question_id': QUESTION_ID, 'effect': effect}],
                'assessed_by': 'routing_design_semantics.assess_relationship',
            },
        }],
        'reference_comparison': [],
    }

    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            existing = session.execute(text("""
                SELECT id FROM project1.routing_design_candidates
                 WHERE call_id = :call AND candidate_id = :cand
            """), {'call': record['call_id'], 'cand': NEW_CANDIDATE_ID}).first()
            if existing is not None:
                return str(existing[0])
            written = store.record_admitted(session, record)
            session.commit()
    finally:
        engine.dispose()
    if not written:
        raise SystemExit('the corrected candidate was not persisted')
    return written[0]


def _adopt(*, owner: str, m2_id: str, candidate_id: str) -> str:
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1 import routing_design_binding as binding_resolver
    from sitewise.project1 import routing_design_store as store

    actor = f'user:{owner}'
    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            status = session.execute(text("""
                SELECT status FROM project1.routing_design_candidates
                 WHERE id = CAST(:id AS uuid)
            """), {'id': candidate_id}).scalar_one()
            if status == store.STATUS_ADOPTED:
                rule = session.execute(text("""
                    SELECT id FROM project1.routing_design_rules
                     WHERE candidate_id = CAST(:id AS uuid) AND status = 'ACTIVE'
                """), {'id': candidate_id}).first()
                return str(rule[0]) if rule else ''

            if status == store.STATUS_CANDIDATE:
                store.begin_review(session, candidate_id, actor=actor,
                                   receipt=NEW_REVIEW_RECEIPT)
                session.commit()

            with m2_session_for(uuid.UUID(owner)) as m2:
                assessment = binding_resolver.load_assessment(
                    m2, assessment_id=uuid.UUID(m2_id),
                    owner_user_id=uuid.UUID(owner))
                candidate = store._load(session, candidate_id)
                binding = binding_resolver.resolve(m2, assessment=assessment,
                                                   candidate=candidate)
            missing = binding_resolver.unresolved(binding)
            if missing:
                raise SystemExit(f'the fixture binding is unresolved: {missing}')

            store.adopt(session, candidate_id, actor=actor, receipt=NEW_RECEIPT,
                        binding=binding,
                        stimulus_versions=binding_resolver.stimulus_versions(
                            candidate),
                        test_only=True)
            session.commit()
            rule = session.execute(text("""
                SELECT id FROM project1.routing_design_rules
                 WHERE candidate_id = CAST(:id AS uuid) AND status = 'ACTIVE'
            """), {'id': candidate_id}).scalar_one()
            return str(rule)
    finally:
        engine.dispose()


def _supersede_fixed_core_rules(*, replacement_rule_id: str, owner: str) -> list[str]:
    """Retire, never delete, any ACTIVE rule on a governed fixed-core question.

    Two phases, because they are blocked on each other in opposite directions.
    Retiring the *rule* needs no new constraint and unblocks migration
    20261129_03, whose pre-flight refuses to run while such a rule is ACTIVE.
    Retiring the *candidate* needs the replacement constraint from that same
    migration, because the old biconditional made ADOPTED -> SUPERSEDED
    unsatisfiable. So the rule goes first, committed; the candidate follows, and
    if the schema still forbids it the script says so and leaves it for the next
    run rather than forcing it.
    """
    from sqlalchemy import create_engine, text

    from sitewise.project1.routing_design_store import (
        GOVERNED_FIXED_CORE_QUESTION_IDS)

    retired: list[str] = []
    pending: list[str] = []
    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        # -- phase 1: the rule, in its own transaction -----------------------
        with engine.begin() as conn:
            rows = conn.execute(text("""
                SELECT id, candidate_id, question_id FROM project1.routing_design_rules
                 WHERE status = 'ACTIVE'
                   AND question_id = ANY(:ids)
            """), {'ids': sorted(GOVERNED_FIXED_CORE_QUESTION_IDS)}).fetchall()
            for rule_id, candidate_id, question_id in rows:
                conn.execute(text("""
                    UPDATE project1.routing_design_rules
                       SET status = 'SUPERSEDED',
                           superseded_by = CAST(:replacement AS uuid)
                     WHERE id = CAST(:id AS uuid)
                """), {'replacement': replacement_rule_id, 'id': str(rule_id)})
                conn.execute(text("""
                    INSERT INTO project1.routing_design_events
                        (candidate_id, from_status, to_status, actor, receipt, detail)
                    VALUES (CAST(:candidate AS uuid), 'ADOPTED', 'SUPERSEDED',
                            :actor, :receipt, CAST(:detail AS jsonb))
                """), {
                    'candidate': str(candidate_id), 'actor': f'user:{owner}',
                    'receipt': SUPERSEDE_RECEIPT,
                    'detail': ('{"kind":"rule_superseded","reason":'
                               '"CP-ARD-43: an additional rule may not route a '
                               'governed fixed-core question","question_id":'
                               f'"{question_id}","replacement_rule_id":'
                               f'"{replacement_rule_id}"}}'),
                })
                retired.append(f'{rule_id} (question {question_id})')

        # -- phase 2: the candidate, which may need the new constraint -------
        with engine.begin() as conn:
            rows = conn.execute(text("""
                SELECT id FROM project1.routing_design_candidates
                 WHERE status = 'ADOPTED'
                   AND question_id = ANY(:ids)
            """), {'ids': sorted(GOVERNED_FIXED_CORE_QUESTION_IDS)}).fetchall()
            for (candidate_id,) in rows:
                try:
                    conn.execute(text("""
                        UPDATE project1.routing_design_candidates
                           SET status = 'SUPERSEDED',
                               reviewed_by = COALESCE(reviewed_by, :actor),
                               review_receipt = COALESCE(review_receipt, :receipt)
                         WHERE id = CAST(:id AS uuid)
                    """), {'actor': f'user:{owner}', 'receipt': SUPERSEDE_RECEIPT,
                           'id': str(candidate_id)})
                except Exception as exc:  # noqa: BLE001
                    pending.append(f'{candidate_id}: {type(exc).__name__}')
    finally:
        engine.dispose()
    if pending:
        print('candidate supersession pending (apply 20261129_03, then re-run):')
        for item in pending:
            print(f'  {item}')
    return retired


def main() -> int:
    _load_profile()
    database = _guard_database()
    m2_id, owner, context_id = _find_populated()
    print(f'database        {database}')
    print(f'assessment      {m2_id}')

    candidate_id = _create_candidate(m2_id=m2_id, context_id=context_id)
    print(f'candidate       {candidate_id}  ({QUESTION_ID})')

    rule_id = _adopt(owner=owner, m2_id=m2_id, candidate_id=candidate_id)
    print(f'rule            {rule_id}  ({NEW_RECEIPT})')

    retired = _supersede_fixed_core_rules(replacement_rule_id=rule_id, owner=owner)
    if retired:
        for item in retired:
            print(f'superseded      {item}')
    else:
        print('superseded      nothing (no ACTIVE rule on a fixed-core question)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
