"""Stage 3 completion contract - reference evaluator (READ ONLY).

This module computes whether the current research stage (legacy key
``location_evidence``) is complete, from version-bound authoritative records.

Design constraints imposed by the directive
-------------------------------------------
* **No writes.** Every statement is a ``SELECT``. Nothing here advances a
  stage, stamps a timestamp or creates a completion event.
* **No legacy timestamp.** ``assessment.evidence_reviewed_at`` is never read as
  evidence of completion: it belongs to the retired location-evidence
  workflow and has no writer in the research flow.
* **Derived, not persisted.** The result is a point-in-time evaluation, so it
  cannot disagree with the records it summarises (see A4 in the decision
  record).
* **Zero proposals are not evidence.** An empty proposal table is only
  acceptable when an authorized evaluation explicitly established that zero
  proposals were the valid outcome. T3-05 is vacuously true *only* when
  T3-04 is satisfied.

The module is split into ``collect`` (all SQL) and ``decide`` (pure). That
split exists so the zero-proposal cases can be tested against labelled
fixtures without writing anything into any database.

The contract version is independent of ``sitewise-assessment-workflow/2`` so
that adding this evaluator cannot silently change the readiness payload that
the stepper already consumes.

/2 — the six-objective registration extension
---------------------------------------------
``/1`` completed on T3-01..T3-05 plus "no unresolved blockers". That left a
gap: nothing required the six fixed objectives (O1..O6) to be *registered*
against the instrument, so one entrepreneur-written objective could look like a
finished research design. ``/2`` extends T3-06 to require that all six are
accounted for.

Registration is read from the instrument, not asserted here. ``M2V2-09``'s own
registered option codes name exactly the six fixed objectives, and
``issue_resolution.TOPIC_TO_OBJECTIVE`` maps them one-to-one. A topic is either
SELECTED or NOT_SELECTED (a recorded, deliberate abstention). ``NONE`` is an
explicit decline of all six and is reported as mode ``DECLINED``.

The six objectives are system-defined: ``objective_registry`` declares them
mandatory for every assessment, so their *existence* never depends on an
entrepreneur record. T3-06 therefore separates four things that a single
boolean would conflate:

* **mandatory registration** — all six have a recorded disposition. Blocked
  only when the research-intention answer cannot be read.
* **business declaration completeness** — which topics were selected, and the
  declared priority and decision status.
* **measurement readiness** — which selected objectives a verified research
  objective already carries. Reported on T3-06's evidence and on
  ``registration.measurement_pending``; it does not gate this stage, because
  the QG eligibility gate (G-05) and publication enforce it downstream.
* **optional BDJ objective admission** — T3-05, unchanged. A BDJ proposal may
  link to a fixed objective; it never creates, retires or re-ranks one.

Missing business information therefore lowers readiness. It never removes an
objective from the registry.

Registration is a **disposition, not coverage**. It never raises
``objective_registry.coverage()``: that number stays 0 of 6 until an approved
measurement exists, and this module does not touch it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

CONTRACT_VERSION = "sitewise-stage3-completion/3"

#: Ordered predicates. The order is the evaluation order and the order in
#: which blockers are reported.
PREDICATES = ("T3-01", "T3-02", "T3-03", "T3-04", "T3-05", "T3-06")

PREDICATE_TITLES = {
    "T3-01": "Assessment ownership",
    "T3-02": "M2 confirmation",
    "T3-03": "Business context",
    "T3-04": "BDJ execution disposition",
    "T3-05": "Objective resolution",
    # CP-STG3-06: the predicate is the registry's own integrity. It used to be
    # "no unresolved blockers and six objectives registered", which counted the
    # other five predicates a second time and unregistered O1..O6 when the
    # M2V2-09 answer could not be read.
    "T3-06": "Six fixed objectives present and valid",
}

#: The M2V2-09 item whose registered option codes name the six fixed objectives.
RESEARCH_TOPIC_ITEM = "M2V2-09"
PRIORITY_ITEM = "M2V2-10"
DISPOSITION_ITEM = "M2V2-11"

#: T3-04 reads the **authoritative BDJ result contract**, not the QG iteration
#: vocabulary. ``project1_ai.bdj_results`` carries four independent dimensions
#: (see ``sitewise.project1.result_contracts``): D1 ``execution_outcome``,
#: D2 the generated ``validation_status``, D3 ``review_outcome`` and D4
#: ``finding_authority``.
#:
#: DD-180: this predicate used to compare D1 against ``VALIDATED_OUTPUT`` /
#: ``VALID_ABSTENTION`` — the *QG iteration* outcome vocabulary. ``bdj_results``
#: admits only ``returned`` / ``rejected`` / ``unknown_outcome``, so the test was
#: false for every row that can exist and T3-04 was unsatisfiable by any real
#: evaluation. The fixtures that "passed" used values the column cannot store.
#:
#: The ladder below is the same one ``read_current_bdj`` already applies to a
#: stored result, so the stage gate and the readback cannot disagree about what
#: "evaluated" means.
ACCEPTED_EXECUTION_OUTCOME = "returned"   # D1: the provider call completed
ACCEPTED_REVIEW_OUTCOME = "reviewed"      # D3: the engine actually reviewed it
ACCEPTED_VALIDATION_STATUS = "valid"      # D2: the object passed validation

#: Execution provenance that may complete a milestone. ``MOCKED_PROVIDER_TEST``
#: is excluded deliberately: a test double is evidence about code, never about
#: an assessment, and the earlier fixture-only constant (``("SIMULATED",)``)
#: named a value the column does not admit, so it refused nothing.
#: ``DETERMINISTIC_RULE_EVALUATION`` is admitted by the column but has no writer
#: today; listing it neither permits nor refuses anything until one exists.
AUTHORITATIVE_EXECUTION_MODES = ("DETERMINISTIC_RULE_EVALUATION",
                                 "LIVE_PROVIDER_EXECUTION")


def _is_authoritative(row: dict) -> bool:
    """True only when a stored result may be read as a completed evaluation.

    Deliberately conjunctive, and deliberately **not** "did the call return". A
    returned object that failed validation, or that the engine judged *stale*,
    is a recorded failure rather than a completed evaluation: ``stale`` also
    produces ``validation_status='valid'`` (the generated column only maps
    ``rejected`` to ``invalid``), so D3 must be checked explicitly or a stale
    verdict would pass.
    """
    return (row.get("execution_outcome") == ACCEPTED_EXECUTION_OUTCOME
            and row.get("review_outcome") == ACCEPTED_REVIEW_OUTCOME
            and row.get("validation_status") == ACCEPTED_VALIDATION_STATUS
            and row.get("execution_mode") in AUTHORITATIVE_EXECUTION_MODES)


def _pred(code: str, satisfied: bool, reason: str, **evidence: Any) -> dict:
    return {
        "predicate": code,
        "title": PREDICATE_TITLES[code],
        "satisfied": bool(satisfied),
        "reason": reason,
        "evidence": evidence,
    }


def _rows(cur, sql: str, params: tuple = ()) -> list[dict]:
    cur.execute(sql, params)
    heads = [d[0] for d in cur.description]
    return [dict(zip(heads, row)) for row in cur.fetchall()]


def _begin_optional(cur, name: str) -> bool:
    """Open a savepoint around an optional read. Returns True when one is open.

    A refused statement does not merely raise: PostgreSQL marks the whole
    transaction aborted, so *every* later statement on that connection fails with
    ``InFailedSqlTransaction``. Several reads here are optional by contract -- the
    attempt ledger, for instance, is reported as ``LEDGER_UNAVAILABLE`` rather
    than raised -- so a permission error on one of them was silently poisoning
    every predicate that ran after it. Stage 3 then reported
    ``STAGE_3_CONTRACT_PREDICATES_UNSATISFIED`` with no blocker, which is
    indistinguishable from missing evidence and sent the owner looking for work
    that did not exist.

    A savepoint confines the damage to the statement that failed. Under
    autocommit there is no transaction to protect and ``SAVEPOINT`` is not
    meaningful, so nothing is issued and the caller's except-branch behaves
    exactly as before.
    """
    if getattr(getattr(cur, 'connection', None), 'autocommit', False):
        return False
    cur.execute('SAVEPOINT ' + name)
    return True


def _end_optional(cur, name: str, opened: bool, *, failed: bool) -> None:
    """Close a savepoint opened by [_begin_optional], rolling back on failure."""
    if not opened:
        return
    try:
        cur.execute(
            ('ROLLBACK TO SAVEPOINT ' if failed else 'RELEASE SAVEPOINT ') + name
        )
    except Exception:  # noqa: BLE001 - the connection itself is unusable
        pass


# ---------------------------------------------------------------------------
# collect - all SQL lives here, and every statement is a SELECT
# ---------------------------------------------------------------------------

def _intention_answers(cur, m2_assessment_id, confirmed_revision) -> dict:
    """The research-intention answers in force at the confirmed revision.

    ``m2_answer_revisions`` stores *changes*, so the answer in force is the
    newest row at or before the confirmed revision -- not simply the newest row.
    Reading the newest row would let a post-confirmation edit rewrite what the
    confirmation registered.
    """
    rows = _rows(
        cur,
        "select distinct on (iv.item_key) iv.item_key, ar.answer_state, ar.value_json "
        "from public.m2_answer_revisions ar "
        "join public.m2_item_versions iv on iv.id = ar.item_version_id "
        "where ar.assessment_id = %s and iv.item_key in (%s, %s, %s) "
        "  and ar.assessment_revision <= %s "
        "order by iv.item_key, ar.assessment_revision desc, ar.created_at desc",
        (m2_assessment_id, RESEARCH_TOPIC_ITEM, PRIORITY_ITEM, DISPOSITION_ITEM,
         confirmed_revision),
    )
    return {row["item_key"]: {"answer_state": row["answer_state"],
                              "value": row["value_json"]} for row in rows}


def _verified_objectives(cur, m2_assessment_id, actor_id, confirmation) -> list[dict]:
    """Objectives bound to this confirmation, with their provenance verdict.

    The verification predicate is imported from ``assessment_progress`` rather
    than restated: two copies would eventually disagree about what "verified"
    means, and the progress bar would then count an objective that this
    contract rejects.
    """
    from sitewise.services.assessment_progress import VERIFIED_OBJECTIVE_SQL

    rows = _rows(
        cur,
        "with cur as (select %s::uuid as m2_id, %s::uuid as confirmation_id, "
        "                    %s::integer as assessment_revision, "
        "                    %s::text as snapshot_digest, %s::uuid as owner_user_id) "
        "select u.id, s.provenance->>'priority' as priority, "
        f"       coalesce({VERIFIED_OBJECTIVE_SQL}, false) as verified "
        "from cur "
        "join public.m2_confirmed_uncertainties u "
        "  on u.confirmation_id = cur.confirmation_id "
        "left join public.m2_research_objective_sources s on s.objective_id = u.id",
        (m2_assessment_id, confirmation["id"],
         confirmation["assessment_revision"], confirmation["snapshot_digest"],
         actor_id),
    )
    return [{"id": str(row["id"]), "priority": row["priority"],
             "verified": bool(row["verified"])} for row in rows]


def _registration(records: dict) -> dict:
    """Register the six fixed objectives from the M2V2-09 topic answer.

    Pure. A topic is SELECTED when its own option code appears in the answer;
    NOT_SELECTED otherwise, which is a recorded abstention rather than a gap.
    ``NONE`` is exclusive in the instrument and is reported as mode DECLINED:
    all six are registered out of scope, so nothing is required to resolve.

    O1..O6 are **system-defined**. ``objective_registry`` declares them mandatory
    for every assessment, so no entrepreneur action creates or retires one, and
    no ``m2_confirmed_uncertainties`` row is required for an objective to exist.
    Requiring one objective row per selected topic made the six-objective stage
    unreachable: the only writer of such a row (``confirm_objective``,
    origin=ENTREPRENEUR) stamps ``priority`` from the single ``M2V2-10`` answer,
    so at most one selected topic could ever resolve and the rest blocked
    forever. Registration is therefore reported from the declaration, and three
    things that were previously collapsed into one boolean stay separate:

    ``ok`` / ``blocking``
        Whether all six have a recorded disposition. False only when the
        research-intention answer itself cannot be read -- a real gap in the
        declaration, not a missing objective row.

    ``measurement_ready`` / ``measurement_pending``
        Which selected objectives a verified research objective already carries.
        A missing business fact lowers readiness; it never unregisters the
        objective. Measurement is enforced downstream by the QG eligibility gate
        (G-05 needs a resolved stimulus for a registry objective) and again at
        publication, so reporting readiness here without gating on it drops no
        safeguard. ``objective_registry.coverage()`` remains the only thing that
        raises the measured count, and this function never calls it.
    """
    from sitewise.project1 import objective_identity
    from sitewise.project1.issue_resolution import TOPIC_TO_OBJECTIVE
    from sitewise.services.objective_resolution import fixed_registration

    def _legacy(ids):
        return [objective_identity.legacy(value) or str(value) for value in ids]

    answers = records.get("research_intention") or {}
    resolved = fixed_registration(answers, records.get("objectives") or [])

    if not resolved["declaration_readable"]:
        return {
            "ok": False,
            "reason": "RESEARCH_TOPIC_ANSWER_UNAVAILABLE",
            "mode": None,
            "blocking": list(TOPIC_TO_OBJECTIVE.values()),
            "rows": [],
            # Nothing can be measured while the declaration is unreadable, so
            # every objective is reported as pending rather than as absent.
            "measurement_ready": [],
            "measurement_pending": list(TOPIC_TO_OBJECTIVE.values()),
        }

    rows = [{
        "topic_code": row["topic_code"],
        # Stage 3's adopted payload keeps the historical O1..O6 spelling. The
        # canonical Restored V3 id travels beside it for downstream consumers.
        "objective_id": row.get("legacy_objective_id") or row["objective_id"],
        "canonical_objective_id": row["objective_id"],
        "mandatory": True,
        "registered": True,
        "disposition": row["disposition"],
        "evidence_requirement": row["evidence_requirement"],
        "verified_objectives": [
            o["id"] for o in (records.get("objectives") or [])
            if o.get("verified") and o.get("priority") == row["topic_code"]
        ],
        "measurement_ready": row["measurement_ready"],
    } for row in resolved["rows"]]

    return {
        "ok": True,
        "reason": "SIX_OBJECTIVES_REGISTERED",
        "mode": "DECLINED" if resolved["declined"] else "SELECTED",
        # Registration is never blocked by a missing objective row: the six
        # objectives exist by registry, not by record. Only an unreadable
        # research-intention answer blocks, and that returns above.
        "blocking": [],
        "rows": rows,
        "measurement_ready": _legacy(resolved["measurement_ready"]),
        "measurement_pending": _legacy(resolved["measurement_pending"]),
        "priority": answers.get(PRIORITY_ITEM, {}).get("value"),
        "disposition": answers.get(DISPOSITION_ITEM, {}).get("value"),
        # Provenance for the single derivation this payload now projects. The
        # selected set is not computed here, so a disagreement with Stage 4 or 5
        # is a resolver defect rather than two drifting copies.
        "resolution_contract": resolved["contract_version"],
        "selected": _legacy(resolved["selected"]),
    }


#: The six identities the fixed registry must contain, in order.
FIXED_OBJECTIVE_IDS = ("O1", "O2", "O3", "O4", "O5", "O6")


def _registry_integrity() -> dict:
    """Verify the authoritative six-objective registry, and nothing else.

    CP-STG3-06: T3-06 is "exactly six permanent fixed objectives exist and their
    definitions are valid". It is not "the other five predicates happened to
    pass", and it is not "the M2V2-09 topic answer was readable". Both were
    folded into this predicate before, with two consequences:

    * a record that had already failed T3-01 was told its *objectives* were
      unregistered, so the blocker list named the same problem twice;
    * an unreadable M2V2-09 answer unregistered six system-defined objectives
      that no answer can create, retire or re-rank.

    The registry is a constant (``objective_registry.OBJECTIVES``): O1..O6 exist
    for every assessment by declaration. This predicate therefore reports the
    registry's own integrity. The business declaration — which topics were
    selected, priority, measurement readiness — is still reported on T3-06's
    evidence through ``registration``: visible, and still a real downstream
    limitation for measurement, but it does not decide this predicate.
    """
    from sitewise.project1 import objective_registry as registry

    objectives = registry.OBJECTIVES
    ids = [o.objective_id for o in objectives]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    missing = [i for i in FIXED_OBJECTIVE_IDS if i not in ids]
    unexpected = [i for i in ids if i not in FIXED_OBJECTIVE_IDS]
    invalid = [o.objective_id for o in objectives
               if not (o.name or "").strip() or not (o.construct or "").strip()]
    not_mandatory = [o.objective_id for o in objectives if not o.mandatory]

    ok = (len(ids) == len(FIXED_OBJECTIVE_IDS) and not duplicated and not missing
          and not unexpected and not invalid and not not_mandatory)
    return {
        "ok": ok,
        "registry_version": registry.REGISTRY_VERSION,
        "objective_count": len(ids),
        "objective_ids": ids,
        "missing": missing,
        "unexpected": unexpected,
        "duplicated": duplicated,
        "invalid_definition": invalid,
        "not_mandatory": not_mandatory,
        "reason": ("SIX_FIXED_OBJECTIVES_VALID" if ok
                   else "FIXED_OBJECTIVE_REGISTRY_INVALID"),
    }


_ATTEMPTS_SQL = (
    "select a.run_id, a.attempt_no, r.assessment_revision, a.reserved_at "
    "from project1_ai.attempts a "
    "join project1_ai.runs r on r.id = a.run_id "
    "where r.assessment_id = %s and r.owner_user_id = %s "
    "order by a.reserved_at desc")

_RECEIPTS_SQL = (
    "select run_id, attempt_no, outcome, provider_response_status, "
    "       model_returned, created_at "
    "from project1_ai.attempt_receipts "
    "where owner_user_id = %s and run_id in ("
    "  select id from project1_ai.runs "
    "  where assessment_id = %s and owner_user_id = %s)")

_DISPOSITIONS_SQL = (
    "select run_id, attempt_no, disposition, proposal_count, "
    "       withheld_count, duplicate_basis "
    "from project1_ai.bdj_objective_dispositions "
    "where owner_user_id = %s and assessment_id = %s")


def _rows_in_savepoint(cur, sql: str, params: tuple = ()) -> list[dict]:
    """``_rows`` that can be refused without poisoning the caller's transaction.

    The readiness path runs this read inside its own savepoint; a permission
    error on a nested statement would otherwise abort everything after it.
    """
    cur.execute("SAVEPOINT stage3_objective_probe")
    try:
        rows = _rows(cur, sql, params)
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT stage3_objective_probe")
        raise
    cur.execute("RELEASE SAVEPOINT stage3_objective_probe")
    return rows


def _ledger_connection(actor_id):
    """A short read-only connection to the attempt ledger, actor bound.

    ``p1_m2_runtime`` holds SELECT on ``bdj_objective_dispositions`` and
    ``bdj_results`` but not on ``attempts``/``attempt_receipts``. When the
    caller's cursor cannot read the attempt ledger, the configured runtime DSN
    (``PROJECT1_RUNTIME_DATABASE_URL``) is used instead. Nothing is written and
    no privilege is widened.
    """
    try:
        from sqlalchemy import text

        from sitewise.core.config import settings
        raw = settings.project1_runtime_database_url.get_secret_value()
        if not raw:
            return None
        engine = _ledger_engine(raw)
        conn = engine.connect()
        conn.execute(text("select set_config('project1.actor_id', :a, true)"),
                     {'a': str(actor_id)})
        return conn
    except Exception:  # noqa: BLE001 - no ledger principal is a named state
        return None


def _ledger_engine(raw: str):
    from functools import lru_cache

    from sqlalchemy import create_engine

    @lru_cache(maxsize=2)
    def build(value: str):
        return create_engine(value, hide_parameters=True, pool_pre_ping=True)

    return build(raw)


def _read_objective_evidence(cur, *, m2_assessment_id, actor_id):
    attempts = _rows_in_savepoint(cur, _ATTEMPTS_SQL, (m2_assessment_id, actor_id))
    receipts = {(str(r["run_id"]), r["attempt_no"]): r
                for r in _rows(cur, _RECEIPTS_SQL,
                               (actor_id, m2_assessment_id, actor_id))}
    try:
        dispositions = {(str(r["run_id"]), r["attempt_no"]): r
                        for r in _rows(cur, _DISPOSITIONS_SQL,
                                       (actor_id, m2_assessment_id))}
        available = True
    except Exception:  # noqa: BLE001 - deferred migration, not a failure
        dispositions, available = {}, False
    return attempts, receipts, dispositions, available


def _objective_evidence(ledger, *, m2_assessment_id, actor_id):
    """The objective arm's evidence, from the best principal available.

    Returns ``(attempts, receipts, dispositions, dispositions_available,
    readable)``. ``readable`` is False only when neither the caller's cursor nor
    the configured ledger DSN could read the attempt ledger — in which case the
    absence of an evaluation is unproven rather than established.
    """
    if ledger is not None:
        try:
            attempts, receipts, dispositions, available = _read_objective_evidence(
                ledger, m2_assessment_id=m2_assessment_id, actor_id=actor_id)
            return attempts, receipts, dispositions, available, True
        except Exception:  # noqa: BLE001 - escalate to the ledger principal
            pass

    conn = _ledger_connection(actor_id)
    if conn is None:
        return [], {}, {}, True, False
    try:
        attempts, receipts, dispositions, available = _read_objective_evidence(
            conn.connection.cursor(), m2_assessment_id=m2_assessment_id,
            actor_id=actor_id)
        return attempts, receipts, dispositions, available, True
    except Exception:  # noqa: BLE001 - a refused read is unproven, not absent
        return [], {}, {}, True, False
    finally:
        conn.close()


def collect(cur, *, marketplace_assessment_id: UUID, m2_assessment_id: UUID,
            actor_id: UUID, assessment: dict | None = None,
            link: dict | None = None, ledger_cur=None,
            expected: dict | None = None) -> dict:
    """Gather every record the decision needs. Read-only.

    Three privileges are involved and no single role holds all of them:

    * ``public.assessment`` / ``public.m2_assessment_links`` - the application
      role. The M2 runtime role deliberately has no ``SELECT`` here, so the
      caller passes ``assessment`` and ``link`` in.
    * ``public.m2_*`` - the M2 runtime role, which is ``cur``.
    * ``project1_ai.*`` - the attempt-ledger role. ``p1_m2_runtime`` has no
      usage on that schema, so a second cursor is supplied as ``ledger_cur``.

    A production implementation therefore cannot be a single-role read. That is
    recorded as a design constraint in the contract, not worked around here.
    """
    records: dict = {
        "subject": {
            "marketplace_assessment_id": marketplace_assessment_id,
            "m2_assessment_id": m2_assessment_id,
            "actor_id": actor_id,
        },
        "assessment": assessment,
        "m2": None,
        "link": link,
        "confirmation": None,
        "context": None,
        "evaluations": [],
        "authorizations": [],
        "proposals": [],
        "decisions": {},
        "admissions": {},
        # Which BDJ arm this deployment runs. ``findings`` keeps the original
        # T3-04 (an authoritative ``bdj_results`` row); ``objective`` is decided
        # from the objective arm's own attempt ledger, which never writes one.
        "contract": "findings",
        "objective_attempts": [],
        "objective_receipts": {},
        "objective_dispositions": {},
        "objective_dispositions_available": True,
        "objective_ledger_readable": True,
        # /2: the research-intention answers and the verified objectives they
        # must resolve to. Both are read at the *confirmed* revision, because
        # registration is about the confirmation being completed, not about
        # whatever the draft has drifted to since.
        "research_intention": {},
        "objectives": [],
        "ledger_readable": True,
        # The currently adopted ruleset/prompt, and the current projection
        # fingerprint. The fingerprint cannot be computed from these tables: it
        # is ``digest(packet + confirmation receipt)``, exactly as
        # ``project1_workflow.source`` writes it into ``bdj_results`` and
        # ``m2_qg_candidates``. It is **not** the projection builder's own
        # ``digest(packet)`` -- measured on ``c3082df0`` revision 20 the builder
        # produced ``49cefb93…`` while the ledger recorded ``b404a3c8…``, so a
        # caller that supplied the builder's digest would fail every valid
        # evaluation with ``EVALUATION_PROVENANCE_MISMATCH``.
        #
        # Left absent, T3-04 fails closed with
        # SOURCE_FINGERPRINT_UNAVAILABLE rather than guessing. The application
        # supplies it (DD-122) through
        # ``assessment_progress._current_source_fingerprint``, which reproduces
        # this exact recipe and is checked against a recorded ledger value.
        "expected": dict(expected or {}),
    }

    if assessment is None:
        rows = _rows(
            cur,
            "select assessment_id, user_id, status from public.assessment "
            "where assessment_id = %s",
            (marketplace_assessment_id,),
        )
        records["assessment"] = rows[0] if rows else None

    m2 = _rows(
        cur,
        "select id, owner_user_id, revision, confirmed_revision from public.m2_assessments "
        "where id = %s",
        (m2_assessment_id,),
    )
    records["m2"] = m2[0] if m2 else None

    if link is None:
        rows = _rows(
            cur,
            "select marketplace_assessment_id, m2_assessment_id, user_id "
            "from public.m2_assessment_links "
            "where marketplace_assessment_id = %s and m2_assessment_id = %s",
            (marketplace_assessment_id, m2_assessment_id),
        )
        records["link"] = rows[0] if rows else None

    revision = records["m2"]["revision"] if records["m2"] else None

    if records["m2"]:
        confirmation = _rows(
            cur,
            "select id, assessment_revision, actor_user_id, snapshot_digest, created_at "
            "from public.m2_confirmation_snapshots "
            "where assessment_id = %s and actor_user_id = %s "
            "order by assessment_revision desc, created_at desc limit 1",
            (m2_assessment_id, actor_id),
        )
        records["confirmation"] = confirmation[0] if confirmation else None

    if records["confirmation"]:
        context = _rows(
            cur,
            "select context_id, confirmation_id, assessment_revision, snapshot_digest, "
            "packet_hash, lifecycle_status, owner_user_id, "
            "packet_json->>'context_version' as context_version, "
            "jsonb_array_length(coalesce(packet_json->'measurement_readiness', "
            "                            '[]'::jsonb)) as readiness_rows, "
            "packet_json->'restored_v3'->>'rules_version' as rules_version, "
            "packet_json->'restored_v3'->>'catalogue_version' as catalogue_version "
            "from public.m2_business_contexts "
            "where assessment_id = %s and confirmation_id = %s "
            "order by created_at desc limit 1",
            (m2_assessment_id, records["confirmation"]["id"]),
        )
        records["context"] = context[0] if context else None

    if records["m2"]:
        ledger = ledger_cur if ledger_cur is not None else cur
        # The attempt ledger lives in ``project1_ai``, which the M2 runtime role
        # has no USAGE on by default. A read that is refused is reported as
        # LEDGER_UNAVAILABLE rather than raised: T3-04 fails closed either way,
        # and a caller must be able to tell "no evaluation exists" from "I was
        # not allowed to look".
        #
        # The savepoint is not decoration: without it a refused read leaves the
        # transaction aborted and every later predicate fails as if it had no
        # evidence. See [_begin_optional].
        opened = False
        try:
            opened = _begin_optional(ledger, 'bdj_ledger_read')
            records["evaluations"] = _rows(
                ledger,
                "select result_id, run_id, attempt_no, assessment_revision, source_fingerprint, "
                "ruleset_version, prompt_version, execution_outcome, review_outcome, "
                "validation_status, "
                "finding_authority, finding_count, execution_mode, provider_dispatched, "
                "result_payload, created_at "
                "from project1_ai.bdj_results "
                "where assessment_id = %s and owner_user_id = %s and assessment_revision = %s "
                "order by created_at desc",
                (m2_assessment_id, actor_id, revision),
            )
            for row in records["evaluations"]:
                records["authorizations"] += _rows(
                    ledger,
                    # DD-005 mechanism B: a spend is an append-only row in
                    # bdj_authorization_consumptions, so the legacy
                    # consumed_run_id column is NULL for every new spend. The
                    # LEFT JOIN reports both mechanisms under the same two
                    # field names, so existing readers keep their meaning:
                    # consumed_at is when the authorization was spent and
                    # consumed_run_id is the run that spent it. For a legacy
                    # row the coalesce falls back to the original columns. If
                    # the caller's principal cannot see the consumption table,
                    # the join yields NULL and legacy behaviour is unchanged
                    # rather than the read failing.
                    "select a.id, "
                    "       coalesce(c.consumed_at, a.consumed_at) as consumed_at, "
                    "       coalesce(c.run_id, a.consumed_run_id) as consumed_run_id, "
                    "       a.receipt, a.expires_at "
                    "from project1_ai.bdj_real_data_authorizations a "
                    "left join project1_ai.bdj_authorization_consumptions c "
                    "       on c.authorization_id = a.id "
                    "where coalesce(c.run_id, a.consumed_run_id) = %s",
                    (row["run_id"],),
                )
            _end_optional(ledger, 'bdj_ledger_read', opened, failed=False)
        except Exception:  # noqa: BLE001 - a refused ledger read is a blocker
            # Undo only this block's failure, so the reads that follow still see
            # a usable transaction.
            _end_optional(ledger, 'bdj_ledger_read', opened, failed=True)
            records["ledger_readable"] = False
            records["evaluations"] = []
            records["authorizations"] = []

        # ---- objective arm: its own execution evidence -------------------
        #
        # ``PROJECT1_BDJ_CONTRACT=objective`` does not write ``bdj_results``:
        # the route dispatches the model, records the attempt and its receipt,
        # persists the proposals bound to that run/attempt, and records one
        # disposition for the ending. Requiring a findings-arm result row here
        # made T3-04 unsatisfiable on the objective contract (no matter how many
        # objectives were approved), so the arm's own ledger is read instead.
        #
        # Nothing new is stored: attempts + receipts + proposals +
        # ``bdj_objective_dispositions`` are the records the route already
        # writes. A deployment that has not applied the dispositions migration
        # has no rows there, and the proposals alone still prove persistence.
        records["contract"] = _bdj_contract()
        if records["contract"] == "objective":
            (records["objective_attempts"], records["objective_receipts"],
             records["objective_dispositions"],
             records["objective_dispositions_available"],
             records["objective_ledger_readable"]) = _objective_evidence(
                ledger, m2_assessment_id=m2_assessment_id, actor_id=actor_id)

    # ---- /2 registration evidence ---------------------------------------
    # Read at the confirmation's own revision. A confirmation that is stale is
    # already T3-02's finding; registration still reports what was confirmed.
    if records["confirmation"]:
        confirmed_revision = records["confirmation"]["assessment_revision"]
        records["research_intention"] = _intention_answers(
            cur, m2_assessment_id, confirmed_revision)
        records["objectives"] = _verified_objectives(
            cur, m2_assessment_id, actor_id, records["confirmation"])

    if records["context"]:
        # `m2_business_contexts.context_id` is `uuid`, so the driver hands back a
        # `UUID`; `m2_bdj_objective_proposals.context_id` is `varchar(64)`
        # (`20261121_0100_m2_bdj_objective_proposals.sql:16`). Binding the UUID
        # object raises `operator does not exist: character varying = uuid`, which
        # made `collect` — and therefore the whole completion verdict — fail for
        # every assessment that has a business context. Normalising to text here
        # matches the column that is actually compared, and changes no value: the
        # varchar holds the same uuid string.
        records["proposals"] = _rows(
            cur,
            "select proposal_id, review_state, owner_user_id, context_packet_hash, "
            "confirmation_revision, execution_mode, run_id, attempt_no, "
            "validation_status, created_at "
            "from public.m2_bdj_objective_proposals "
            "where assessment_id = %s and context_id = %s",
            (m2_assessment_id, str(records["context"]["context_id"])),
        )
        for p in records["proposals"]:
            records["decisions"][p["proposal_id"]] = _rows(
                cur,
                "select decision from public.m2_bdj_objective_decisions where proposal_id = %s",
                (p["proposal_id"],),
            )
            records["admissions"][p["proposal_id"]] = _rows(
                cur,
                "select decision from public.m2_bdj_objective_admissions where proposal_id = %s",
                (p["proposal_id"],),
            )

    return records


# ---------------------------------------------------------------------------
# decide - pure function over the collected records
# ---------------------------------------------------------------------------

def _bdj_contract() -> str:
    """The configured BDJ arm, read from settings with a findings default.

    Imported lazily: this module is also used by tests and probes that never
    build the application settings object.
    """
    try:
        from sitewise.core.config import settings
        value = (getattr(settings, "project1_bdj_contract", "findings") or "")
        value = value.strip().lower()
    except Exception:  # noqa: BLE001 - an unreadable setting is the default arm
        value = "findings"
    return value if value in ("findings", "objective") else "findings"


#: The six endings ``bdj_objective_dispositions`` admits, and whether each one
#: is a *valid completed evaluation* for T3-04.
#:
#: ``PERSISTED`` / ``ZERO_RECOMMENDATION`` / ``DUPLICATE_WITHHELD`` are all
#: evaluations that ran to completion: the model returned, the output parsed,
#: and either rows were stored, the model legitimately proposed nothing, or
#: every proposal repeated an objective already decided in this context.
#: ``VALIDATION_REFUSED`` / ``PERSISTENCE_FAILED`` / ``PRE_DISPATCH_ABORT`` are
#: not: no valid output exists, so they must never complete the stage.
OBJECTIVE_ENDINGS = {
    "PERSISTED": ("OBJECTIVE_EVALUATION_VERIFIED", True),
    "ZERO_RECOMMENDATION": ("OBJECTIVE_ZERO_RECOMMENDATION", True),
    "DUPLICATE_WITHHELD": ("OBJECTIVE_DUPLICATE_WITHHELD", True),
    "VALIDATION_REFUSED": ("OBJECTIVE_VALIDATION_REFUSED", False),
    "PERSISTENCE_FAILED": ("OBJECTIVE_PERSISTENCE_FAILED", False),
    "PRE_DISPATCH_ABORT": ("OBJECTIVE_PRE_DISPATCH_ABORT", False),
}


def _attempts_from_proposals(records: dict, revision) -> list[dict]:
    """Attempt identities recoverable from proposals bound to ``revision``.

    Only used when the attempt ledger itself is unreadable. A persisted
    proposal carries its run and attempt, so the ending recorded for that pair
    is attributable to the revision the proposal states.
    """
    seen: dict = {}
    for proposal in records.get("proposals") or []:
        run_id, attempt_no = proposal.get("run_id"), proposal.get("attempt_no")
        if run_id is None or attempt_no is None:
            continue
        if proposal.get("confirmation_revision") != revision:
            continue
        seen.setdefault((str(run_id), attempt_no), {
            "run_id": run_id, "attempt_no": attempt_no,
            "assessment_revision": revision})
    return list(seen.values())


#: The BCB contract written by the Restored V3 deterministic builder. Its
#: evaluation is computed from the confirmed answers by the restored engine and
#: persisted in the packet itself; no BDJ dispatch exists on this pathway, so a
#: BDJ attempt ledger can never be its evidence.
RESTORED_CONTEXT_VERSION = "BCB-RESTORED-V3/1"


def _deterministic_evaluation(records: dict, *, revision) -> dict:
    """T3-04 on the deterministic (Restored V3) contract.

    The predicate's question is unchanged -- "did an evaluation of this
    confirmation run to completion?" -- but the current architecture answers it
    with the restored engine's own output rather than a BDJ result row. The
    evidence is the packet's ``measurement_readiness``: one row per objective,
    produced by the deterministic evaluation over the confirmed answers, with
    the ruleset and catalogue versions pinned beside it. A packet without those
    rows is an incomplete evaluation and fails closed.

    Bound to the current confirmation by the caller: the context row is read by
    ``confirmation_id``, so a packet from an older confirmation is never seen
    here. Nothing is marked satisfied merely because the stage was visited.
    """
    context = records.get("context") or {}
    rows = context.get("readiness_rows")
    rules = context.get("rules_version")
    catalogue = context.get("catalogue_version")
    evidence = {
        "contract": "deterministic",
        "context_version": context.get("context_version"),
        "assessment_revision": revision,
        "readiness_rows": rows,
        "rules_version": rules,
        "catalogue_version": catalogue,
    }
    if context.get("context_version") != RESTORED_CONTEXT_VERSION:
        return _pred("T3-04", False, "DETERMINISTIC_CONTEXT_UNAVAILABLE",
                     **evidence)
    if not rows or int(rows) < 6:
        return _pred("T3-04", False, "DETERMINISTIC_EVALUATION_INCOMPLETE",
                     **evidence)
    if not rules or not catalogue:
        return _pred("T3-04", False, "DETERMINISTIC_EVALUATION_UNVERSIONED",
                     **evidence)
    return _pred("T3-04", True, "DETERMINISTIC_EVALUATION_VERIFIED", **evidence)


def _objective_evaluation(records: dict, *, revision, actor: str) -> dict:
    """T3-04 on the objective arm: was there a completed evaluation here?

    Evidence, all already persisted by the generation route:

    * ``project1_ai.attempts`` — the reserved attempt (one per dispatch slot);
    * ``project1_ai.attempt_receipts`` — what the execution actually did
      (``outcome``, provider status). A missing receipt is *unproven*, never a
      success;
    * ``project1_ai.bdj_objective_dispositions`` — the ending, when the
      migration is applied;
    * ``public.m2_bdj_objective_proposals`` — rows bound to the run/attempt,
      which prove persistence even for attempts recorded before the
      dispositions table existed.

    Only attempts at the *current* revision count: an evaluation of an older
    confirmation says nothing about this one. Any single completed attempt
    satisfies the predicate; when none did, the newest failure is reported.
    """
    attempts = [a for a in (records.get("objective_attempts") or [])
                if a.get("assessment_revision") == revision]
    unreadable = records.get("objective_ledger_readable") is False
    if not attempts and unreadable:
        # No attempt ledger to filter. A disposition is still attributable when
        # a proposal bound to the same run/attempt states this revision.
        attempts = _attempts_from_proposals(records, revision)
    if not attempts:
        if unreadable and records.get("objective_dispositions"):
            return _pred(
                "T3-04", False, "OBJECTIVE_EVIDENCE_UNATTRIBUTED",
                contract="objective", assessment_revision=revision,
                note="dispositions exist for this assessment but none could be "
                     "attributed to the current revision: the attempt ledger was "
                     "unreadable and no proposal bound to this revision exists")
        if unreadable:
            return _pred(
                "T3-04", False, "LEDGER_UNAVAILABLE", contract="objective",
                note="the attempt ledger could not be read by this principal, so "
                     "the absence of an evaluation is unproven rather than "
                     "established")
        return _pred(
            "T3-04", False, "NO_OBJECTIVE_EVALUATION",
            contract="objective", assessment_revision=revision,
            note="no reserved BDJ attempt exists at the current revision")

    receipts = records.get("objective_receipts") or {}
    dispositions = records.get("objective_dispositions") or {}
    by_attempt: dict = {}
    for proposal in records.get("proposals") or []:
        key = (str(proposal.get("run_id")), proposal.get("attempt_no"))
        by_attempt.setdefault(key, []).append(proposal)

    newest_failure = None
    for attempt in attempts:  # newest first
        key = (str(attempt["run_id"]), attempt["attempt_no"])
        evidence = {"contract": "objective", "run_id": key[0],
                    "attempt_no": key[1], "assessment_revision": revision}

        receipt = receipts.get(key)
        if receipt is None:
            newest_failure = newest_failure or (
                "OBJECTIVE_EXECUTION_UNRECEIPTED", evidence)
            continue
        if str(receipt.get("outcome") or "") != "returned":
            newest_failure = newest_failure or (
                "OBJECTIVE_EXECUTION_FAILED",
                {**evidence, "outcome": receipt.get("outcome")})
            continue
        status = receipt.get("provider_response_status")
        if status is not None and int(status) != 200:
            newest_failure = newest_failure or (
                "OBJECTIVE_EXECUTION_FAILED",
                {**evidence, "provider_response_status": status})
            continue

        disposition = dispositions.get(key)
        if disposition is not None:
            reason, satisfied = OBJECTIVE_ENDINGS.get(
                str(disposition.get("disposition") or ""),
                ("OBJECTIVE_EVALUATION_UNCLASSIFIED", False))
            detail = {
                **evidence,
                "disposition": disposition.get("disposition"),
                "proposal_count": disposition.get("proposal_count"),
                "withheld_count": disposition.get("withheld_count"),
                "duplicate_basis": disposition.get("duplicate_basis"),
                "evidence": "DISPOSITION",
            }
            if satisfied:
                return _pred("T3-04", True, reason, **detail)
            newest_failure = newest_failure or (reason, detail)
            continue

        # No disposition row: either the migration is not applied, or the
        # attempt predates it. The persisted proposals still carry the run and
        # attempt, so persistence is provable without the disposition table.
        rows = by_attempt.get(key) or []
        valid = [r for r in rows
                 if str(r.get("validation_status") or "").upper() == "VALID"]
        if valid:
            return _pred(
                "T3-04", True, "OBJECTIVE_EVALUATION_VERIFIED",
                **evidence, evidence_source="PROPOSALS",
                proposal_count=len(valid),
                dispositions_available=bool(
                    records.get("objective_dispositions_available", True)))
        if rows:
            newest_failure = newest_failure or (
                "OBJECTIVE_VALIDATION_REFUSED",
                {**evidence, "proposal_count": len(rows),
                 "evidence_source": "PROPOSALS"})
            continue
        newest_failure = newest_failure or (
            "OBJECTIVE_EVIDENCE_INCOMPLETE",
            {**evidence, "note": "the attempt returned but no persisted "
                                 "proposal, disposition or result proves what "
                                 "it produced"})

    reason, detail = newest_failure
    return _pred("T3-04", False, reason, **detail)


def _findings_evaluation(records, *, context_id, snapshot_digest) -> dict:
    """T3-04 on the findings arm: an authoritative ``bdj_results`` row.

    Moved out of ``decide`` unchanged so the findings contract keeps every
    provenance, ruleset, authorization and review requirement it always had —
    the objective arm's arrival must not weaken this predicate.
    """
    evaluations = records["evaluations"]
    accepted = None
    for row in evaluations:
        if _is_authoritative(row):
            accepted = row
            break

    if not evaluations:
        # A refused ledger read is not the same fact as "no evaluation exists".
        # ``collect`` already distinguishes them in ``ledger_readable``, but this
        # predicate used to emit NO_EVALUATION for both, so an operator looking at
        # a caller without USAGE on ``project1_ai`` was told to hunt for a missing
        # receipt or authorization when the real answer was "I was not allowed to
        # look". Reported separately so the two causes stay distinguishable.
        ledger_readable = records.get("ledger_readable", True)
        return _pred(
            "T3-04", False,
            "NO_EVALUATION" if ledger_readable else "LEDGER_UNAVAILABLE",
            note=("no bdj_results row for the current revision; a missing receipt or "
                  "a missing authorization produces exactly this state"
                  if ledger_readable else
                  "project1_ai.bdj_results could not be read by this principal, so "
                  "the absence of an evaluation is unproven rather than established"))

    if accepted is None:
        # Report the disposition of the most recent row so the refusal names its
        # cause instead of only saying "not valid". The reason code stays
        # EVALUATION_NOT_VALID: it is the single refusal this predicate has
        # always emitted, and widening the vocabulary would force every client
        # copy map to change for a diagnostic improvement.
        best = evaluations[0]
        return _pred(
            "T3-04", False, "EVALUATION_NOT_VALID",
            execution_outcome=best.get("execution_outcome"),
            review_outcome=best.get("review_outcome"),
            validation_status=best.get("validation_status"),
            execution_mode=best.get("execution_mode"),
            provider_dispatched=best.get("provider_dispatched"),
            note="a stored result exists but is not an authoritative evaluation: "
                 "it must be returned + reviewed + valid, from a real execution mode")

    payload = accepted.get("result_payload") or {}
    payload_context = payload.get("context_id") if isinstance(payload, dict) else None
    # Provenance is measured against the *projection* fingerprint, not the
    # confirmation snapshot digest. They are different hashes over
    # different objects: `bdj_results.source_fingerprint` is
    # digest(project1-m2-projection/1-candidate) while
    # `m2_confirmation_snapshots.snapshot_digest` digests the confirmation
    # snapshot. Comparing them would fail for every valid evaluation.
    expected = records.get("expected") or {}
    current_source = expected.get("source_fingerprint")
    fingerprint_ok = (current_source is not None
                      and accepted["source_fingerprint"] == current_source)
    context_ok = payload_context is None or str(payload_context) == context_id
    # A ruleset or prompt change supersedes the evaluation that used the
    # previous one: the disposition is no longer about the current rules.
    #
    # An *absent* expected identity is not a pass. It used to be: the test
    # read ``expected.get(x) is None or ...``, so a caller that supplied
    # nothing — which the readiness path did, passing only the fingerprint —
    # got ``ruleset_ok = True`` without comparing anything. "Not checked" and
    # "checked and equal" are different answers, and only the second may
    # complete a milestone (CP-PROG-02).
    expected_ruleset = expected.get("ruleset_version")
    expected_prompt = expected.get("prompt_version")
    identity_supplied = (expected_ruleset is not None
                         and expected_prompt is not None)
    ruleset_ok = (identity_supplied
                  and accepted["ruleset_version"] == expected_ruleset)
    prompt_ok = (identity_supplied
                 and accepted["prompt_version"] == expected_prompt)
    auth = [a for a in records["authorizations"]
            if str(a["consumed_run_id"]) == str(accepted["run_id"])
            and a["consumed_at"] is not None]
    authorized = bool(auth)
    ok = (fingerprint_ok and context_ok and identity_supplied
          and ruleset_ok and prompt_ok and authorized)
    reason = ("EVALUATION_AUTHORIZED" if ok else
              "SOURCE_FINGERPRINT_UNAVAILABLE" if current_source is None else
              "EVALUATION_PROVENANCE_MISMATCH" if not fingerprint_ok else
              "EVALUATION_CONTEXT_MISMATCH" if not context_ok else
              "EVALUATION_RULESET_UNVERIFIED" if not identity_supplied else
              "EVALUATION_RULESET_SUPERSEDED" if not (ruleset_ok and prompt_ok) else
              "EVALUATION_NOT_AUTHORIZED")
    return _pred(
        "T3-04", ok, reason,
        result_id=str(accepted["result_id"]), run_id=str(accepted["run_id"]),
        execution_outcome=accepted["execution_outcome"],
        review_outcome=accepted.get("review_outcome"),
        validation_status=accepted["validation_status"],
        finding_count=accepted["finding_count"],
        source_fingerprint=accepted["source_fingerprint"],
        current_source_fingerprint=current_source,
        confirmation_snapshot_digest=snapshot_digest,
        context_id=context_id,
        ruleset_version=accepted["ruleset_version"],
        prompt_version=accepted["prompt_version"],
        expected_ruleset_version=expected.get("ruleset_version"),
        expected_prompt_version=expected.get("prompt_version"),
        authorization_consumed=authorized,
        zero_findings=accepted["finding_count"] == 0,
    )


def decide(records: dict) -> dict:
    """Apply the six predicates. No I/O, no clock, no randomness."""
    subject = records["subject"]
    result: dict = {
        "contract_version": CONTRACT_VERSION,
        "subject": {
            "marketplace_assessment_id": str(subject["marketplace_assessment_id"]),
            "m2_assessment_id": str(subject["m2_assessment_id"]),
            "actor_id": str(subject["actor_id"]),
        },
        "predicates": {},
        "blockers": [],
        "complete": False,
        "completion_source": "DERIVED",
    }
    preds = result["predicates"]

    assessment = records["assessment"]
    m2 = records["m2"]
    link = records["link"]
    actor = str(subject["actor_id"])

    # ---- T3-01 ownership ------------------------------------------------
    if not assessment or not m2:
        preds["T3-01"] = _pred("T3-01", False, "SUBJECT_NOT_FOUND",
                               assessment_found=bool(assessment), m2_found=bool(m2))
    else:
        owner_ok = (str(assessment["user_id"]) == actor
                    and str(m2["owner_user_id"]) == actor)
        linked = bool(link) and str(link["user_id"]) == actor
        preds["T3-01"] = _pred(
            "T3-01", owner_ok and linked,
            "OWNER_VERIFIED" if (owner_ok and linked) else "OWNERSHIP_MISMATCH",
            assessment_owner=str(assessment["user_id"]),
            m2_owner=str(m2["owner_user_id"]),
            link_present=bool(link), actor=actor,
        )

    revision = m2["revision"] if m2 else None
    confirmed_revision = m2["confirmed_revision"] if m2 else None

    # ---- T3-02 confirmation ---------------------------------------------
    confirmation = records["confirmation"]
    if not confirmation:
        preds["T3-02"] = _pred("T3-02", False, "NO_CURRENT_CONFIRMATION", revision=revision)
    else:
        current = (confirmation["assessment_revision"] == revision
                   and confirmed_revision == revision
                   and str(confirmation["actor_user_id"]) == actor)
        preds["T3-02"] = _pred(
            "T3-02", current,
            "CONFIRMATION_CURRENT" if current else "CONFIRMATION_STALE",
            confirmation_id=str(confirmation["id"]),
            confirmation_revision=confirmation["assessment_revision"],
            assessment_revision=revision, confirmed_revision=confirmed_revision,
            snapshot_digest=confirmation["snapshot_digest"],
        )

    snapshot_digest = confirmation["snapshot_digest"] if confirmation else None

    # ---- T3-03 business context -----------------------------------------
    context = records["context"]
    if not context:
        preds["T3-03"] = _pred("T3-03", False, "NO_CONTEXT_FOR_CONFIRMATION",
                               confirmation_id=(str(confirmation["id"])
                                                if confirmation else None))
    else:
        bound = (context["assessment_revision"] == revision
                 and context["snapshot_digest"] == snapshot_digest
                 and context["packet_hash"] is not None
                 and context["lifecycle_status"] == "PERSISTED"
                 and str(context["owner_user_id"]) == actor)
        preds["T3-03"] = _pred(
            "T3-03", bound,
            "CONTEXT_BOUND" if bound else "CONTEXT_NOT_CURRENT",
            context_id=str(context["context_id"]),
            context_revision=context["assessment_revision"],
            context_snapshot_digest=context["snapshot_digest"],
            confirmation_snapshot_digest=snapshot_digest,
            packet_hash=context["packet_hash"],
            lifecycle_status=context["lifecycle_status"],
        )

    context_id = str(context["context_id"]) if context else None

    # ---- T3-04 BDJ execution disposition --------------------------------
    # The two arms record an evaluation differently, so the predicate is
    # contract-aware. ``findings`` keeps the original rule (an authoritative
    # ``bdj_results`` row for this revision); ``objective`` is decided from the
    # attempt ledger the objective route actually writes, because that arm never
    # stores a ``bdj_results`` row at all.
    restored = ((records.get("context") or {}).get("context_version")
                == RESTORED_CONTEXT_VERSION)
    if restored:
        # The deterministic contract evaluates the confirmation itself. It has
        # no BDJ dispatch by design, so its own persisted evaluation is the
        # evidence; requiring a BDJ attempt here would make stage 3 unreachable
        # for every Restored V3 assessment.
        preds["T3-04"] = _deterministic_evaluation(records, revision=revision)
    elif records.get("contract") == "objective":
        preds["T3-04"] = _objective_evaluation(records, revision=revision, actor=actor)
    else:
        preds["T3-04"] = _findings_evaluation(
            records, context_id=context_id, snapshot_digest=snapshot_digest)

    # ---- T3-05 objective resolution -------------------------------------
    #
    # CP-ADM-01: T3-05 is "every current additional proposal carries a persisted
    # final decision". It is *not* "every approved proposal was admitted".
    #
    # The predicate used to require a ``m2_bdj_objective_admissions`` row for
    # every approved proposal, which put a second, manual decision gate in front
    # of completion: approving an objective was not enough, the entrepreneur had
    # to press "Admit" as well. Admission is internal bookkeeping for downstream
    # question generation and measurement (see ``objective_admission``); it never
    # records a business decision, so it cannot be the thing that decides whether
    # the entrepreneur has finished. An approved objective whose admission has not
    # happened is reported as ``approved_without_admission`` — visible, and a real
    # downstream limitation — but it no longer blocks Stage 3.
    #
    # ``records["proposals"]`` is already scoped to the current business context
    # (``collect`` filters on ``context_id``), so proposals from a superseded
    # confirmation cannot block this predicate, and unused capacity cannot
    # either: only a row that exists and has no decision blocks.
    proposals = records["proposals"]
    undecided, approved_not_admitted, decided = [], [], 0
    for p in proposals:
        decision = records["decisions"].get(p["proposal_id"]) or []
        if not decision:
            undecided.append(str(p["proposal_id"]))
            continue
        decided += 1
        if decision[0]["decision"] == "APPROVED":
            admission = records["admissions"].get(p["proposal_id"]) or []
            if not admission:
                approved_not_admitted.append(str(p["proposal_id"]))

    if not proposals:
        satisfied = preds["T3-04"]["satisfied"]
        preds["T3-05"] = _pred(
            "T3-05", satisfied,
            "ZERO_PROPOSALS_VALID_OUTCOME" if satisfied else "ZERO_PROPOSALS_WITHOUT_EVALUATION",
            proposal_count=0,
            note=("an authorized evaluation established zero proposals" if satisfied else
                  "zero rows are not evidence of evaluation; T3-04 must hold first"))
    else:
        # Only a pending *current* proposal blocks. A rejection is a decision; an
        # approval is a decision; an unadmitted approval is a downstream hold.
        ok = not undecided
        preds["T3-05"] = _pred(
            "T3-05", ok,
            "ALL_OBJECTIVES_RESOLVED" if ok else "UNDECIDED_PROPOSAL",
            proposal_count=len(proposals), decided=decided,
            undecided=undecided,
            # Reported, never gating (CP-ADM-01).
            approved_without_admission=approved_not_admitted)

    # ---- T3-06 fixed objective integrity ---------------------------------
    #
    # ``blockers`` is still reported as ``result["blockers"]`` so an operator can
    # see the whole unsatisfied set in one place, but it no longer decides this
    # predicate: T3-01..T3-05 already gate completion on their own, and
    # re-counting them here reported the same failure twice.
    blockers = [code for code in ("T3-01", "T3-02", "T3-03", "T3-04", "T3-05")
                if not preds[code]["satisfied"]]
    registration = _registration(records)
    result["blockers"] = [{"predicate": c, "reason": preds[c]["reason"]} for c in blockers]
    result["registration"] = registration
    integrity = _registry_integrity()
    result["registry_integrity"] = integrity
    preds["T3-06"] = _pred(
        "T3-06", integrity["ok"], integrity["reason"],
        registry_version=integrity["registry_version"],
        objective_count=integrity["objective_count"],
        objective_ids=integrity["objective_ids"],
        missing=integrity["missing"],
        unexpected=integrity["unexpected"],
        duplicated=integrity["duplicated"],
        invalid_definition=integrity["invalid_definition"],
        not_mandatory=integrity["not_mandatory"],
        # Reported, never gating: the business declaration and the measurement
        # readiness it implies. An unreadable M2V2-09 answer lowers readiness;
        # it never unregisters a system-defined objective.
        registration_mode=registration["mode"],
        registration_reason=registration["reason"],
        registration_blocking=registration["blocking"],
        measurement_ready=registration.get("measurement_ready", []),
        measurement_pending=registration.get("measurement_pending", []),
    )

    result["complete"] = all(p["satisfied"] for p in preds.values())
    return result


def evaluate(cur, *, marketplace_assessment_id: UUID, m2_assessment_id: UUID,
             actor_id: UUID, assessment: dict | None = None,
             link: dict | None = None, ledger_cur=None,
             expected: dict | None = None) -> dict:
    """Collect then decide. Read-only end to end."""
    return decide(collect(cur, marketplace_assessment_id=marketplace_assessment_id,
                          m2_assessment_id=m2_assessment_id, actor_id=actor_id,
                          assessment=assessment, link=link, ledger_cur=ledger_cur,
                          expected=expected))
