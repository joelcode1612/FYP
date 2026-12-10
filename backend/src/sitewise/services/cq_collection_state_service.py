"""Authoritative respondent target, collection progress and lifecycle (DD-097).

What this owns
--------------
* the entrepreneur's **respondent target** — the minimum number of valid
  completed respondents required before report access can be considered. It is
  stored on the server, not in browser state. It is a sufficient respondent
  count, not scientific sufficiency and not a report-release authority by
  itself.
* **collection progress** derived from the persisted sessions, controls,
  receipts and EE-01 snapshots — never from a cached browser number. Reaching
  the target does not end collection.
* the **collection lifecycle** for a campaign: OPEN, then ENDED by an explicit
  act. ``cq_lifecycle_events`` could not carry this — its ``action`` check admits
  only PAUSE/RESUME and its keys are session-scoped. Closure records an evidence
  cutoff; it is no longer itself a precondition for report access.

Principal and transaction discipline
------------------------------------
Every statement runs as ``p1_ee01_runtime`` (the CQ write principal) inside a
transaction with ``project1.actor_id`` bound, so the row-level policies on
``cq_collection_state`` decide what is visible. The DSN may log in as a
nonprivileged member of that NOLOGIN role; the existing CQ principal-binding
path establishes it with ``SET LOCAL ROLE`` and verifies the effective role and
actor. The service refuses to run under any other role rather than silently
returning zero rows, which is what an RLS-scoped read does when the principal is
wrong.

Concurrency
-----------
Target edits and closure both take ``pg_advisory_xact_lock*`` on the campaign's
own key **as their first statement**, before any row lock. Closure takes it
exclusively, target edits take it shared. That is the same discipline DD-116
established for ``cp12.write_barrier``: one gate taken first, then narrower
locks, so two transactions cannot acquire the same pair in opposite order. It
also serialises closure against the respondent session-start path, which takes
the shared form of the same key.

Absence is a state
------------------
A campaign with no row in ``cq_collection_state`` is *published, OPEN, target not
set*. That is the honest description of a freshly published questionnaire, and it
is why the row is created lazily rather than by the publication path: publication
is a verified path (DD-116, B-7) and is not modified to carry this.

Idempotency
-----------
Both writes take a ``request_id``. Replaying the same request returns the stored
state with ``replayed`` true and performs no second transition, so a retried tap
after a dropped response cannot move the lifecycle twice.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import bindparam, text

from sitewise.domain.cq_runtime import CqRefused
from sitewise.domain.customer_questionnaire import digest

CONTRACT = 'cq-collection-state/2'
PRINCIPAL = 'p1_ee01_runtime'
MIN_TARGET = 1
MAX_TARGET = 9999

#: Completion policies an owner may close under. ``TARGET_REACHED_ONLY`` refuses
#: a below-target closure; ``OWNER_DISCRETION`` records one. Neither is a default:
#: the caller must state which it is, because choosing silently would be
#: inventing the production rule DD-097 leaves open.
COMPLETION_POLICIES = ('TARGET_REACHED_ONLY', 'OWNER_DISCRETION')
#: How sessions still ACTIVE at closure are treated. Only ``LEAVE_OPEN`` is
#: expressible: ``cq_sessions_check1`` forbids withdrawing a consented session,
#: and ``cq_sessions.state`` admits no fourth value.
IN_PROGRESS_DISPOSITIONS = ('LEAVE_OPEN',)

RESEARCH_MODE_TO_SCOPE = {
    'DEVELOPER_PREVIEW': 'SYNTHETIC_DEVELOPER_PREVIEW',
    'CUSTOMER_DEMAND_SURVEY': 'CUSTOMER_RESEARCH',
}

#: The one fixed slot the legacy instrument used for eligibility. Read only when
#: a release genuinely contains it; never assumed for a generated questionnaire.
LEGACY_SCREENING_SLOT = 'Q01'

#: Per-slot measurement states (CP-R06). The vocabulary is fixed so a report
#: cannot say "measured" about a slot whose measurement failed, was refused, or
#: came from a different release.
MEASUREMENT_UNMEASURED = 'UNMEASURED'
MEASUREMENT_OUTDATED = 'OUTDATED'
MEASUREMENT_FAILED = 'MEASUREMENT_FAILED'
MEASUREMENT_NOT_SHOWN = 'NOT_SHOWN'
MEASUREMENT_NOT_ESTIMABLE = 'NOT_ESTIMABLE'
MEASUREMENT_WITHHELD = 'WITHHELD'
MEASUREMENT_MEASURED = 'MEASURED'
MEASUREMENT_VERIFIED = 'VERIFIED'
MEASUREMENT_REPORT_ADMITTED = 'REPORT_ADMITTED'

#: States that mean the slot has an explicit outcome. ``UNMEASURED`` and
#: ``OUTDATED`` are the two that leave a released question unaccounted for, so
#: they are the ones completeness must exclude.
_EXPLICIT_MEASUREMENT_STATES = frozenset({
    MEASUREMENT_FAILED, MEASUREMENT_NOT_SHOWN, MEASUREMENT_NOT_ESTIMABLE,
    MEASUREMENT_WITHHELD, MEASUREMENT_MEASURED, MEASUREMENT_VERIFIED,
    MEASUREMENT_REPORT_ADMITTED,
})

#: Snapshot statuses that describe an outcome rather than a drawable funnel.
_STATUS_STATES = {
    'NOT_SHOWN': MEASUREMENT_NOT_SHOWN,
    'NOT_ESTIMABLE': MEASUREMENT_NOT_ESTIMABLE,
    'WITHHELD': MEASUREMENT_WITHHELD,
    'WITHHELD_NOT_AUTHORIZED': MEASUREMENT_WITHHELD,
    'FAILED': MEASUREMENT_FAILED,
    'MEASUREMENT_FAILED': MEASUREMENT_FAILED,
    'ERROR': MEASUREMENT_FAILED,
}

_HEX_DIGITS = frozenset('0123456789abcdef')


def _is_hex64(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX_DIGITS


def _slot_state(*, measured, identity_ok, integrity_ok, status, authority,
                admitted, v):
    """One released slot's measurement state, and why.

    Order matters: a snapshot that does not belong to this release is
    ``OUTDATED`` before it is anything else, so a stale row can never be counted
    as this release's evidence.
    """
    if not measured:
        return MEASUREMENT_UNMEASURED, 'NO_SNAPSHOT_FOR_SLOT'
    if not identity_ok:
        return MEASUREMENT_OUTDATED, 'SNAPSHOT_QUESTION_VERSION_NOT_RELEASED'
    if not integrity_ok:
        return MEASUREMENT_FAILED, 'SNAPSHOT_INTEGRITY_UNVERIFIED'
    mapped = _STATUS_STATES.get(str(status or '').upper())
    if mapped is not None:
        return mapped, f'SNAPSHOT_STATUS_{str(status).upper()}'
    if str(admitted).lower() == 'true':
        return MEASUREMENT_REPORT_ADMITTED, 'A10_REPORT_ADMISSION_RECORDED'
    if str(authority) == 'AUTHORITY_VERIFIED':
        return MEASUREMENT_VERIFIED, None
    return MEASUREMENT_MEASURED, None


def _iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _gate_key(campaign_id):
    """The campaign's advisory-lock key. Must be the first lock taken."""
    return text("SELECT pg_advisory_xact_lock_shared("
                "hashtextextended('cq.collection/' || :cid, 12))")


class CollectionStateService:
    def __init__(self, engine):
        self.engine = engine

    # -- plumbing ---------------------------------------------------------

    @contextmanager
    def connection(self, actor):
        with self.engine.begin() as c:
            # Reuse the same principal binding as the respondent path. A login
            # that is a member of the NOLOGIN runtime role reaches the effective
            # principal through SET LOCAL ROLE here; the previous literal-role
            # check rejected that legitimate production configuration before
            # the service could read anything.
            try:
                from sitewise.repositories.cq_repository import bind_cq_principal
                bind_cq_principal(c, actor)
            except CqRefused as exc:
                raise CqRefused('CQ_COLLECTION_STATE_PRINCIPAL_REQUIRED', 503) from exc
            yield c

    def _campaign(self, c, actor, assessment_id):
        """The owner's current campaign for this assessment.

        The query had no ordering and no owner predicate, so it returned an
        arbitrary row: on an assessment that has been republished, PostgreSQL
        returned whichever campaign was physically first — in practice the
        oldest. Every progress, target, measurement and eligibility figure was
        then computed against a superseded release, and the result looked like a
        genuine collection that had barely started. The reference assessment in
        this session has three campaigns; the read was landing on the first.

        "Current" means the most recently published campaign, ordered by
        creation with the id as a tie-break so the choice is deterministic. The
        owner predicate matches the module's own documented intent ("published
        by somebody else" is reported as not found), which the previous query
        did not enforce.
        """
        row = c.execute(text(
            'SELECT id, assessment_id, owner_user_id, release_id, created_at '
            'FROM cq_campaigns WHERE assessment_id = :aid '
            '  AND owner_user_id::text = :uid '
            'ORDER BY created_at DESC, id DESC LIMIT 1'),
            {'aid': str(assessment_id), 'uid': str(actor)}
        ).mappings().first()
        if row is None:
            # Not published, or published by somebody else. The policy makes the
            # two indistinguishable on purpose; neither is a collection.
            raise CqRefused('CQ_COLLECTION_CAMPAIGN_NOT_FOUND', 404)
        return row

    def _state(self, c, campaign_id):
        return c.execute(text(
            'SELECT campaign_id, respondent_target, lifecycle_state, ended_at, '
            '       end_reason, ended_by_user_id, state_revision, last_request_id, '
            '       evidence_cutoff, completion_policy, in_progress_disposition, '
            '       target_at_closure, reached_at_closure, created_at, updated_at '
            '  FROM cq_collection_state WHERE campaign_id = :cid'),
            {'cid': campaign_id}).mappings().first()

    # -- progress ---------------------------------------------------------

    def _counts(self, c, campaign_id, valid_sessions=None):
        """The ten distinguished counts, from persisted rows only.

        ``eligible_submitted_respondents`` is the operational completion metric
        the assignment asks for: distinct respondents, eligible per the
        ``cq_session_controls`` eligibility contract (the same column EE-01's own
        qualification reads), with a SUBMITTED session **and** a receipt that
        passes the integrity checks in :meth:`_receipts`. A submitted but
        receipt-less or integrity-failed session is reported in the diagnostic
        counts and never advances the respondent target.
        """
        row = c.execute(text("""
            WITH scope AS (
                SELECT s.id, s.respondent_user_id, s.state,
                       ctl.eligibility, ctl.research_mode,
                       (sc.session_id IS NOT NULL) AS synthetic
                  FROM cq_sessions s
                  LEFT JOIN cq_session_controls ctl ON ctl.session_id = s.id
                  LEFT JOIN cq_synthetic_cases  sc  ON sc.session_id = s.id
                 WHERE s.campaign_id = :cid
            )
            SELECT
              count(*)                                                        AS total_sessions,
              count(DISTINCT respondent_user_id)                              AS distinct_respondents,
              count(*) FILTER (WHERE state = 'ACTIVE')                        AS open_sessions,
              count(*) FILTER (WHERE state = 'SUBMITTED')                     AS submitted_sessions,
              count(DISTINCT respondent_user_id)
                FILTER (WHERE state = 'WITHDRAWN')                            AS withdrawn_respondents,
              count(DISTINCT respondent_user_id)
                FILTER (WHERE state = 'SUBMITTED'
                          AND eligibility = 'ELIGIBLE')                       AS eligible_submitted_respondents,
              count(DISTINCT respondent_user_id)
                FILTER (WHERE eligibility = 'INELIGIBLE')                     AS screened_out_respondents,
              count(DISTINCT respondent_user_id)
                FILTER (WHERE eligibility = 'UNRESOLVED')                     AS unresolved_respondents,
              count(*) FILTER (WHERE synthetic)                               AS synthetic_sessions,
              count(*) FILTER (WHERE NOT synthetic)                           AS genuine_sessions
              FROM scope
        """), {'cid': campaign_id}).mappings().one()
        out = dict(row)

        # Intersect with receipt integrity before the count can drive a target.
        # The stored eligibility column is authoritative for *who* is eligible;
        # the receipt is authoritative for *which sessions completed validly*.
        valid_ids = sorted(str(v) for v in (valid_sessions or ()))
        if valid_ids:
            valid_count = c.execute(text("""
                SELECT count(DISTINCT s.respondent_user_id)
                  FROM cq_sessions s
                  JOIN cq_session_controls ctl ON ctl.session_id = s.id
                 WHERE s.campaign_id = :cid
                   AND s.state = 'SUBMITTED'
                   AND ctl.eligibility = 'ELIGIBLE'
                   AND s.id::text IN :valid_ids
            """).bindparams(bindparam('valid_ids', expanding=True)),
                {'cid': campaign_id, 'valid_ids': valid_ids}).scalar()
        else:
            valid_count = 0
        out['valid_eligible_submitted_respondents'] = int(valid_count or 0)
        return out

    def _receipts(self, c, campaign_id):
        """Receipt integrity, using the same checks the session read path applies.

        A receipt is valid when its stored hash matches a recomputation over the
        payload minus the hash, the payload names this session, and it names the
        release's manifest. The routing-replay equality check (``decision_hash``
        against the routed rows) is enforced on the session read path and is not
        duplicated here; it is reported as not re-verified rather than assumed.
        """
        rows = c.execute(text("""
            SELECT r.id, r.session_id, r.receipt_hash, r.payload_json,
                   s.state AS session_state, s.respondent_user_id,
                   rel.manifest_hash AS release_manifest_hash
              FROM cq_submission_receipts r
              JOIN cq_sessions s        ON s.id = r.session_id
              JOIN cq_campaigns cmp     ON cmp.id = s.campaign_id
              JOIN cq_manifest_releases rel ON rel.id = cmp.release_id
             WHERE s.campaign_id = :cid
        """), {'cid': campaign_id}).mappings().all()

        valid = 0
        integrity_failures = 0
        not_submitted = 0
        per_session: dict[str, int] = {}
        valid_sessions: set[str] = set()
        for r in rows:
            per_session[r['session_id']] = per_session.get(r['session_id'], 0) + 1
            if r['session_state'] != 'SUBMITTED':
                not_submitted += 1
                continue
            body = dict(r['payload_json'])
            claimed = body.pop('receipt_hash', None)
            ok = (claimed == r['receipt_hash']
                  and digest(body) == claimed
                  and body.get('session_id') == str(r['session_id'])
                  and body.get('manifest_hash') == r['release_manifest_hash'])
            if ok:
                valid += 1
                valid_sessions.add(str(r['session_id']))
            else:
                integrity_failures += 1

        duplicates = sum(1 for n in per_session.values() if n > 1)
        return {
            'total_receipts': len(rows),
            'valid_receipts': valid,
            'integrity_failures': integrity_failures,
            'receipts_for_non_submitted_sessions': not_submitted,
            'sessions_with_multiple_receipts': duplicates,
            'routing_replay_equality': 'ENFORCED_ON_SESSION_READ_NOT_REVERIFIED_HERE',
            '_valid_sessions': valid_sessions,
        }

    def _ee01(self, c, campaign_id):
        """Q from the most recent persisted EE-01 snapshot, and which slot it is.

        Q is per (campaign, slot): it counts *qualified* sessions for one
        question, which is why it is reported with its slot rather than as a
        campaign-wide figure. The assignment forbids using Q as the completion
        count precisely because qualified is not submitted.
        """
        row = c.execute(text("""
            SELECT id, slot_id, q, s, a, v, status, cutoff, scope
              FROM ee01_measurement_snapshots
             WHERE campaign_id = :cid
             ORDER BY cutoff DESC, created_at DESC
             LIMIT 1
        """), {'cid': campaign_id}).mappings().first()
        if row is None:
            return {'snapshot_id': None, 'qualified_sessions': None,
                    'reason': 'NO_EE01_SNAPSHOT'}
        return {
            'snapshot_id': str(row['id']),
            'slot_id': row['slot_id'],
            'qualified_sessions': row['q'],
            'shown': row['s'], 'answered': row['a'], 'substantive': row['v'],
            'status': row['status'],
            'cutoff': _iso(row['cutoff']),
            'scope': row['scope'],
        }

    def _measurement_inventory(self, c, campaign):
        """Every released question's actual measurement state.

        ``_ee01`` answers "which snapshot is newest", which is not the same
        question as "is this release measured". A campaign with eleven released
        questions and one snapshot for one of them is not prepared, and reading
        the newest row as though it spoke for the release would say it was.

        Existence is not enough either. A snapshot is accepted for a slot only
        when it matches the release *and* the slot's own question version and
        carries an integrity fingerprint: a row for the same slot id from a
        different release, or a version the release no longer ships, is
        ``OUTDATED`` rather than counted. The join is therefore on
        ``(slot_id, release_id)``, never on ``slot_id`` alone, so two
        incompatible snapshots can never be combined into a fabricated
        completion.

        Every accepted measurement carries one of the fixed states below.
        ``NOT_SHOWN`` or ``NOT_ESTIMABLE`` is an *inventoried* outcome -- the
        measurement ran and found nothing showable, which an adaptive
        questionnaire may legitimately do -- so completeness means every
        released question has an explicit state, not that every question has a
        drawable chart.
        """
        rows = c.execute(text("""
            WITH released AS (
                SELECT slot_id, question_id, question_version
                  FROM cq_question_assignments
                 WHERE release_id = :rid
            ), latest AS (
                SELECT DISTINCT ON (slot_id)
                       slot_id, release_id, id, status, q, s, a, v, cutoff,
                       question_version, fingerprint, source_hash,
                       metadata_json->>'authority' AS authority,
                       metadata_json->>'report_admission_granted' AS admitted
                  FROM ee01_measurement_snapshots
                 WHERE campaign_id = :cid
                 ORDER BY slot_id, cutoff DESC, created_at DESC
            )
            SELECT r.slot_id, r.question_id, r.question_version AS released_version,
                   l.id AS snapshot_id, l.status, l.q, l.s, l.a, l.v, l.cutoff,
                   l.question_version AS snapshot_version, l.release_id AS snapshot_release,
                   l.authority, l.admitted, l.fingerprint, l.source_hash
              FROM released r
              LEFT JOIN latest l ON l.slot_id = r.slot_id
             ORDER BY r.slot_id
        """), {'rid': campaign['release_id'], 'cid': campaign['id']}).mappings().all()

        slots = []
        for r in rows:
            released_version = str(r['released_version'] or '')
            snapshot_version = (str(r['snapshot_version'])
                                if r['snapshot_version'] is not None else None)
            identity_ok = (snapshot_version is not None
                           and snapshot_version == released_version)
            integrity_ok = (_is_hex64(r['fingerprint'])
                            and _is_hex64(r['source_hash']))
            state, reason = _slot_state(
                measured=r['snapshot_id'] is not None,
                identity_ok=identity_ok,
                integrity_ok=integrity_ok,
                status=r['status'],
                authority=r['authority'],
                admitted=r['admitted'],
                v=r['v'])
            slots.append({
                'slot_id': r['slot_id'],
                'question_id': r['question_id'],
                'question_version': released_version or None,
                'state': state,
                'state_reason': reason,
                'snapshot_id': str(r['snapshot_id']) if r['snapshot_id'] else None,
                'measurement_status': r['status'],
                'authority': r['authority'],
                'identity_matches_release': bool(identity_ok) if r['snapshot_id'] else None,
                'integrity_ok': bool(integrity_ok) if r['snapshot_id'] else None,
                'q': r['q'], 's': r['s'], 'a': r['a'], 'v': r['v'],
                'cutoff': _iso(r['cutoff']),
            })

        by_state: dict[str, int] = {}
        for slot in slots:
            by_state[slot['state']] = by_state.get(slot['state'], 0) + 1

        released = len(slots)
        explicit = sum(1 for s in slots if s['state'] in _EXPLICIT_MEASUREMENT_STATES)
        return {
            'release_id': str(campaign['release_id']),
            'released_questions': released,
            # ``inventoried`` keeps its old meaning -- the slot has an outcome,
            # explicit or not -- so no existing consumer silently changes.
            'inventoried_questions': sum(1 for s in slots
                                         if s['state'] != MEASUREMENT_UNMEASURED),
            'authorized_questions': sum(1 for s in slots
                                        if s['authority'] == 'AUTHORITY_VERIFIED'),
            'report_admitted_questions': sum(1 for s in slots
                                             if s['state'] == MEASUREMENT_REPORT_ADMITTED),
            'drawable_questions': sum(1 for s in slots
                                      if s['state'] in (MEASUREMENT_MEASURED,
                                                        MEASUREMENT_VERIFIED,
                                                        MEASUREMENT_REPORT_ADMITTED)),
            'by_state': dict(sorted(by_state.items())),
            'unmeasured_questions': [s['slot_id'] for s in slots
                                     if s['state'] == MEASUREMENT_UNMEASURED],
            'outdated_questions': [s['slot_id'] for s in slots
                                   if s['state'] == MEASUREMENT_OUTDATED],
            # No released question means nothing to inventory; that is not
            # completeness and must not read as a prepared release. Completeness
            # is "every released question has an outcome", never "every question
            # has a drawable chart".
            'complete': released > 0 and explicit == released,
            'states': sorted(_EXPLICIT_MEASUREMENT_STATES | {
                MEASUREMENT_UNMEASURED, MEASUREMENT_OUTDATED}),
            'slots': slots,
        }

    def _scope_of(self, c, campaign_id):
        modes = [r[0] for r in c.execute(text("""
            SELECT DISTINCT ctl.research_mode
              FROM cq_sessions s
              JOIN cq_session_controls ctl ON ctl.session_id = s.id
             WHERE s.campaign_id = :cid
        """), {'cid': campaign_id}).fetchall()]
        scopes = sorted({RESEARCH_MODE_TO_SCOPE.get(m, 'UNKNOWN') for m in modes})
        if not scopes:
            # No sessions yet: fall back to the release's declared class, which is
            # what the campaign *will* collect.
            cls = c.execute(text("""
                SELECT rel.source_class
                  FROM cq_campaigns cmp
                  JOIN cq_manifest_releases rel ON rel.id = cmp.release_id
                 WHERE cmp.id = :cid
            """), {'cid': campaign_id}).scalar()
            return ('SYNTHETIC_DEVELOPER_PREVIEW' if cls == 'SYNTHETIC_FIXTURE'
                    else 'CUSTOMER_RESEARCH' if cls else 'UNKNOWN')
        return scopes[0] if len(scopes) == 1 else 'MIXED'

    def _screening_slot(self, c, release_id):
        """Which released item, if any, decides a respondent's eligibility.

        The legacy instrument expressed eligibility as one fixed screening slot,
        ``Q01``. A V7 release has no such fixed slot: a generated questionnaire
        may be independent, may screen adaptively, or may contain no screening
        item at all.

        The authoritative signal is the **routing design**, not question wording.
        A questionnaire screens only when its adopted transition design declares
        a ``SCREEN_OUT`` terminal, and the screening item is the question whose
        transition routes to it. ``question_purpose`` is deliberately not
        consulted: the release contract admits only ``VALIDATION`` and
        ``EXPLORATION`` there, so a purpose-based test could never fire and would
        silently misclassify a real screening design.

        Returns ``(slot_id, basis)``. ``slot_id`` is ``None`` when the release
        declares no screening item, and the caller must then report that the
        comparison does not apply rather than counting every session as a
        missing screening answer.
        """
        row = c.execute(text(
            'SELECT manifest_json, policy_json FROM cq_manifest_releases WHERE id=:r'
        ), {'r': release_id}).mappings().first()
        if row is None:
            return None, 'RELEASE_NOT_FOUND'
        manifest = row['manifest_json'] or {}
        policy = row['policy_json'] or {}
        questions = [q for q in (manifest.get('questions') or []) if q.get('id')]
        slots = [q['id'] for q in questions]

        design = (policy.get('confirmed_pool_transitions') or {}).get('design') or {}
        terminals = {str(t.get('terminal_id')): t for t in (design.get('terminals') or [])
                     if t.get('terminal_id')}
        screen_terminals = {tid for tid, t in terminals.items()
                            if str(t.get('kind') or '').upper() == 'SCREEN_OUT'}
        if screen_terminals:
            sources = sorted({str(tr.get('source')) for tr in (design.get('transitions') or [])
                              if tr.get('source')
                              and str(tr.get('destination')) in screen_terminals})
            if sources:
                return sources[0], 'TRANSITION_DESIGN_SCREEN_OUT'
            # A declared screen-out with no source question is an independent
            # qualification policy: eligibility is decided before the first
            # item, so no released slot carries it.
            return None, 'INDEPENDENT_QUALIFICATION_POLICY'

        # An item may declare its own screen-out in the release contract, which
        # is checked before falling back to the legacy fixed slot.
        for q in questions:
            if (q.get('validation') or {}).get('screen_out'):
                return q['id'], 'RELEASE_SCREEN_OUT_DECLARATION'

        # Historical compatibility: only when the release genuinely carries the
        # legacy slot does a Q01 reading mean anything.
        if LEGACY_SCREENING_SLOT in slots:
            return LEGACY_SCREENING_SLOT, 'LEGACY_FIXED_SLOT'
        return None, 'RELEASE_HAS_NO_SCREENING_ITEM'

    def _eligibility_cross_check(self, c, campaign):
        """Compare the stored eligibility with the release's screening answer.

        ``cq_session_controls.eligibility`` is the persisted contract and the
        column EE-01's own qualification reads, so it is what the headline counts
        use. It is not, however, derived at read time: the synthetic DSS import
        wrote ``ELIGIBLE`` for every imported session, including the ones whose
        test scenario is a screen-out or an unresolved case. Reporting the stored
        count without this comparison would let "0 screened out" read as "nobody
        was screened out", when what it means is "nobody is *recorded* as
        screened out".

        The comparison is only meaningful against an item the release actually
        uses for screening. A dynamic questionnaire without one reports
        ``applies: False`` and no screening counts, so an absent legacy ``Q01``
        is never read as an eligibility failure.

        This is a comparison, not a second source of truth: it does not change a
        single count, it states whether the two agree.
        """
        slot, basis = self._screening_slot(c, campaign['release_id'])
        if slot is None:
            stored = c.execute(text("""
                SELECT count(*) FILTER (WHERE ctl.eligibility = 'ELIGIBLE') AS stored_eligible,
                       count(*)                                             AS sessions
                  FROM cq_sessions s
                  LEFT JOIN cq_session_controls ctl ON ctl.session_id = s.id
                 WHERE s.campaign_id = :cid
            """), {'cid': campaign['id']}).mappings().one()
            return {
                'applies': False,
                'screening_slot': None,
                'basis': basis,
                'sessions': stored['sessions'],
                'stored_eligible': stored['stored_eligible'],
                # No screening item means no agreement can be asserted either way.
                'agrees': None,
                'note': ('This release declares no screening item, so stored '
                         'eligibility is not compared against a screening answer.'),
            }

        row = c.execute(text("""
            WITH scope AS (
                SELECT s.id, ctl.eligibility,
                       (SELECT e.state FROM cq_effective_answers e
                         WHERE e.session_id = s.id AND e.slot_id = :slot) AS screen_state
                  FROM cq_sessions s
                  LEFT JOIN cq_session_controls ctl ON ctl.session_id = s.id
                 WHERE s.campaign_id = :cid
            )
            SELECT
              count(*) FILTER (WHERE eligibility = 'ELIGIBLE')                    AS stored_eligible,
              count(*) FILTER (WHERE screen_state = 'ANSWERED_SUBSTANTIVE')       AS screening_substantive,
              count(*) FILTER (WHERE screen_state IS NULL)                        AS screening_absent,
              count(*) FILTER (WHERE eligibility = 'ELIGIBLE'
                                 AND screen_state IS DISTINCT FROM 'ANSWERED_SUBSTANTIVE')
                                                                                  AS eligible_but_not_substantive,
              count(*) FILTER (WHERE eligibility <> 'ELIGIBLE'
                                 AND screen_state = 'ANSWERED_SUBSTANTIVE')
                                                                                  AS substantive_but_not_eligible
              FROM scope
        """), {'cid': campaign['id'], 'slot': slot}).mappings().one()
        out = dict(row)
        out['applies'] = True
        out['screening_slot'] = slot
        out['basis'] = basis
        out['agrees'] = (out['eligible_but_not_substantive'] == 0
                         and out['substantive_but_not_eligible'] == 0)
        return out

    def _open_reasons(self, c, campaign_id):
        """Why the open sessions are open, so "17 open" is not a bare number.

        A synthetic scenario that never submitted and a respondent who is simply
        mid-questionnaire are both ACTIVE, and they are not the same fact.
        """
        rows = c.execute(text("""
            SELECT coalesce(sc.scenario, 'GENUINE') AS scenario, count(*) AS n
              FROM cq_sessions s
              LEFT JOIN cq_synthetic_cases sc ON sc.session_id = s.id
             WHERE s.campaign_id = :cid AND s.state = 'ACTIVE'
             GROUP BY 1 ORDER BY 2 DESC
        """), {'cid': campaign_id}).mappings().all()
        return {r['scenario']: r['n'] for r in rows}

    def _progress(self, c, campaign, state):
        receipts = self._receipts(c, campaign['id'])
        counts = self._counts(
            c, campaign['id'], frozenset(receipts['_valid_sessions'])
        )
        ee01 = self._ee01(c, campaign['id'])
        scope = self._scope_of(c, campaign['id'])

        target = state['respondent_target'] if state is not None else None
        actual = counts['valid_eligible_submitted_respondents']

        if target is None:
            remaining = None
            percent = None
            reached = None
        else:
            remaining = max(0, target - actual)
            # Never report above 100%: overshooting the target is a fact about
            # `actual`, not about the plan, and a 137% bar misreads as progress.
            percent = round(min(actual, target) * 100.0 / target, 2)
            reached = actual >= target

        return {
            # -- the ten distinguished counts -----------------------------
            'total_sessions': counts['total_sessions'],
            'distinct_respondents': counts['distinct_respondents'],
            'open_sessions': counts['open_sessions'],
            'submitted_sessions': counts['submitted_sessions'],
            'eligible_submitted_respondents': actual,
            'eligible_submitted_respondents_before_receipt_check':
                counts['eligible_submitted_respondents'],
            'screened_out_respondents': counts['screened_out_respondents'],
            'unresolved_respondents': counts['unresolved_respondents'],
            'withdrawn_respondents': counts['withdrawn_respondents'],
            'qualified_sessions_used_by_ee01': ee01['qualified_sessions'],
            'valid_submission_receipts': receipts['valid_receipts'],
            # -- receipt integrity, so a mismatch is visible not inferred ---
            'receipt_integrity': {
                'total_receipts': receipts['total_receipts'],
                'integrity_failures': receipts['integrity_failures'],
                'receipts_for_non_submitted_sessions':
                    receipts['receipts_for_non_submitted_sessions'],
                'sessions_with_multiple_receipts':
                    receipts['sessions_with_multiple_receipts'],
                'routing_replay_equality': receipts['routing_replay_equality'],
            },
            'ee01': ee01,
            # -- why the open sessions are open, and whether the stored
            #    eligibility agrees with the answers it should reflect ------
            'open_session_reasons': self._open_reasons(c, campaign['id']),
            'eligibility_cross_check': self._eligibility_cross_check(c, campaign),
            # -- release-level measurement state, not one arbitrary slot ---
            'measurement_inventory': self._measurement_inventory(c, campaign),
            # -- the operational target ----------------------------------
            'respondent_target': target,
            'remaining_respondents': remaining,
            'progress_percent': percent,
            'operational_target_reached': reached,
            # -- what kind of evidence these counts describe --------------
            'evidence_scope': scope,
            'synthetic_sessions': counts['synthetic_sessions'],
            'genuine_sessions': counts['genuine_sessions'],
            # ``real_reportable`` means: these counts describe real, non-preview
            # evidence, AND there is at least one valid submitted respondent to
            # report. The earlier expression tested only the scope, so a
            # customer-research campaign with zero valid responses reported
            # ``True`` while there was nothing to report (CP-R00H #15).
            #
            # Access is unchanged: ``report_access`` already required a reached
            # target (which implies ``actual >= 1``), so this narrows the claim
            # the field makes without moving any access decision.
            'real_reportable': (scope != 'SYNTHETIC_DEVELOPER_PREVIEW'
                                and actual > 0),
            'note': ('Valid completed respondents are distinct eligible '
                     'SUBMITTED sessions whose stored receipt passes integrity '
                     'checks. Reaching the target satisfies only the '
                     'respondent-count requirement; it is not scientific '
                     'sufficiency and does not authorise findings.'),
        }

    @staticmethod
    def _shape(assessment_id, campaign, state, progress, *, replayed=False):
        present = state is not None
        ended = bool(present and state['lifecycle_state'] == 'ENDED')
        return {
            'contract_version': CONTRACT,
            'assessment_id': str(assessment_id),
            'campaign_id': str(campaign['id']),
            'release_id': str(campaign['release_id']),
            # A missing row is a published campaign with collection open and no
            # target chosen. Reporting it as ENDED or as a zero target would both
            # be wrong.
            'state_row_present': present,
            'respondent_target': state['respondent_target'] if present else None,
            'target_set': bool(present and state['respondent_target'] is not None),
            'lifecycle_state': (state['lifecycle_state'] if present else 'OPEN'),
            'accepting_responses': not ended,
            'ended_at': _iso(state['ended_at']) if present else None,
            'end_reason': state['end_reason'] if present else None,
            'ended_by_user_id': (str(state['ended_by_user_id'])
                                 if present and state['ended_by_user_id'] else None),
            # The closure record, when there is one.
            'closure': ({
                'evidence_cutoff': _iso(state['evidence_cutoff']),
                'completion_policy': state['completion_policy'],
                'in_progress_disposition': state['in_progress_disposition'],
                'target_at_closure': state['target_at_closure'],
                'reached_at_closure': state['reached_at_closure'],
                'closed_below_target': (
                    state['target_at_closure'] is not None
                    and state['reached_at_closure'] is not None
                    and state['reached_at_closure'] < state['target_at_closure']),
            } if ended else None),
            'state_revision': state['state_revision'] if present else 0,
            'progress': progress,
            'replayed': replayed,
        }

    # -- read -------------------------------------------------------------

    def read(self, actor, assessment_id):
        with self.connection(actor) as c:
            campaign = self._campaign(c, actor, assessment_id)
            state = self._state(c, campaign['id'])
            return self._shape(assessment_id, campaign, state,
                               self._progress(c, campaign, state))

    # -- report eligibility ----------------------------------------------

    def report_eligibility(self, actor, assessment_id):
        """Separate report facts, with one explicit owner-facing gate.

        The respondent target is now a real respondent-count requirement: the
        report cannot be opened until the saved target is met by distinct valid
        completed respondents. It is still only that requirement. Scientific
        authority, findings authorization, evidence scope and report context
        remain independent gates and are never inferred from the count.

        Collection closure used to be appended to the blocking reasons. Owner
        direction 2026-12-08 removes it as a precondition: closing a collection
        creates an evidence cutoff and freezes that closure record, but the
        report may be read from an already accepted snapshot while collection is
        still open. The closure fact is therefore reported for provenance, not
        used to withhold the report.
        """
        with self.connection(actor) as c:
            campaign = self._campaign(c, actor, assessment_id)
            state = self._state(c, campaign['id'])
            progress = self._progress(c, campaign, state)
            snapshot = progress['ee01']

            concepts = {}
            reasons = []
            # CP-R03 §5.1: an access blocker and a disclosure limitation are
            # different sentences. `reasons` stops the document being opened;
            # `limitations` is carried into the document and narrows what a
            # section may say. Conflating them is what let one unmeasured
            # question withhold an otherwise readable report.
            limitations = []

            # 1. respondent-count requirement
            target = progress['respondent_target']
            valid_count = progress['eligible_submitted_respondents']
            if target is None:
                count_value = None
                count_reason = 'COLLECTION_TARGET_NOT_SET'
            else:
                count_value = bool(progress['operational_target_reached'])
                count_reason = None if count_value else 'COLLECTION_TARGET_NOT_REACHED'
            concepts['respondent_count_requirement_satisfied'] = {
                'value': count_value,
                'reason': count_reason,
                'respondent_target': target,
                'valid_completed_respondents': valid_count,
                'remaining_respondents': progress['remaining_respondents'],
            }
            concepts['operational_target_reached'] = {
                'value': count_value, 'reason': count_reason}
            if count_reason is not None:
                reasons.append(count_reason)

            # 2. collection closure, reported for evidence-cutoff provenance only.
            closed = bool(state is not None and state['lifecycle_state'] == 'ENDED')
            concepts['collection_closed'] = {
                'value': closed,
                'reason': None,
                'evidence_cutoff': _iso(state['evidence_cutoff']) if closed else None,
            }

            # 3. measurement computed. "Prepared" means every released question
            #    has an explicit measurement state; one snapshot for one slot
            #    does not speak for a release, and an arbitrary or stale snapshot
            #    must not be able to open the report on its own.
            inventory = self._measurement_inventory(c, campaign)
            computed = inventory['complete']
            concepts['measurement_computed'] = {
                'value': computed,
                'reason': None if computed else 'MEASUREMENT_NOT_COMPUTED',
                'detail': None if computed else snapshot.get('reason'),
                'released_questions': inventory['released_questions'],
                'inventoried_questions': inventory['inventoried_questions'],
                'unmeasured_questions': inventory['unmeasured_questions'],
                # The newest snapshot is reported for provenance only. It is not
                # the basis of the verdict above.
                'snapshot_id': snapshot.get('snapshot_id'),
                'slot_id': snapshot.get('slot_id'),
                'cutoff': snapshot.get('cutoff'),
                'q': snapshot.get('qualified_sessions'),
                'status': snapshot.get('status'),
            }
            if not computed:
                limitations.append('MEASUREMENT_NOT_COMPUTED')

            # 4. scientific evidence accepted. Read from persisted metadata, and
            #    counted over the release rather than over one arbitrary slot: a
            #    verified measurement of Q7 does not authorise a report whose
            #    newest snapshot happens to be an unshown Q3.
            authority = None
            gaps = []
            readback = None
            # Read from the newest snapshot whenever one exists, not only when
            # the whole release is measured. Gating this on `computed` made
            # report context unreachable for a partially measured release: no
            # readback meant no context, and no context closed the report —
            # the same all-or-nothing coupling the disclosure levels remove.
            # `computed` still governs `measurement_computed` and the
            # completeness limitation; it no longer gates these two reads.
            if snapshot.get('snapshot_id'):
                row = c.execute(text("""
                    SELECT metadata_json FROM ee01_measurement_snapshots WHERE id = :id
                """), {'id': snapshot['snapshot_id']}).mappings().one()
                authority = row['metadata_json'].get('authority')
                gaps = list(row['metadata_json'].get('scientific_gaps') or [])
                readback = c.execute(text("""
                    SELECT status FROM ee01_report_readbacks
                     WHERE snapshot_id = :id
                     ORDER BY created_at DESC LIMIT 1
                """), {'id': snapshot['snapshot_id']}).mappings().first()

            accepted = inventory['authorized_questions'] > 0
            concepts['scientific_evidence_accepted'] = {
                'value': accepted,
                'reason': (None if accepted
                           else ('MEASUREMENT_NOT_COMPUTED' if not computed
                                 else 'SCIENTIFIC_AUTHORITY_UNVERIFIED')),
                'authority': authority,
                'authorized_questions': inventory['authorized_questions'],
                'scientific_gaps': gaps,
            }
            if computed and not accepted:
                limitations.append('SCIENTIFIC_AUTHORITY_UNVERIFIED')

            # 5. findings authorized. Descriptive findings follow the
            #    measurement's own derived authority, not the explanation
            #    engine's readback: that readback is a *disclosure* artifact and
            #    is deliberately pinned to the withheld state (see
            #    `Ee01Service._store_held_context`). Coupling report access to it
            #    made the report depend on a subsystem that refuses an adopted
            #    authority by design. Claim-level admission remains A10's.
            readback_status = readback['status'] if readback else None
            authorised = accepted
            concepts['findings_authorized'] = {
                'value': authorised,
                'reason': None if authorised else 'NO_AUTHORIZED_MEASUREMENT',
                'basis': 'MEASUREMENT_AUTHORITY',
                'authorized_questions': inventory['authorized_questions'],
                # Provenance only; not the basis of the verdict above.
                'explanation_readback_status': readback_status,
            }
            if computed and not authorised:
                limitations.append('NO_AUTHORIZED_MEASUREMENT')

            # 6. report context is present. This preserves the older preview
            #    distinction without treating it as owner report access.
            context_present = readback_status is not None
            concepts['report_context_present'] = {
                'value': context_present,
                'reason': None if context_present else 'REPORT_CONTEXT_UNAVAILABLE',
                'readback_status': readback_status,
            }
            if not context_present:
                reasons.append('REPORT_CONTEXT_UNAVAILABLE')

            # 7. owner-facing report access, and the four disclosure levels
            #    beneath it (CP-R03 §5.1). Opening the document is one decision;
            #    disclosing a finding is another.
            reportable_scope = progress['real_reportable']
            if not reportable_scope:
                reasons.append('DEVELOPER_PREVIEW_EVIDENCE_NOT_REPORTABLE')

            # Level 1 — may the entrepreneur open the report?
            #
            #    Required: the saved respondent-count requirement, at least one
            #    accepted snapshot carrying report context, and evidence that is
            #    not developer-preview-only. Deliberately NOT required: every
            #    released question measured, measurement authority, or claim
            #    admission. A release with ten of eleven questions measured is a
            #    report with one stated limitation, not an unopenable document —
            #    requiring completeness let one unrelated question withhold the
            #    whole report, which is the defect this separation removes.
            has_measurement = inventory['inventoried_questions'] > 0
            access = bool(count_value is True and has_measurement
                          and context_present and reportable_scope)
            concepts['report_access'] = {
                'value': access,
                'reason': (None if access
                           else (reasons[0] if reasons else 'CQ_REPORT_NOT_ELIGIBLE')),
                'mode': 'FINAL' if access else None,
                'measured_questions': inventory['inventoried_questions'],
                'released_questions': inventory['released_questions'],
            }

            # Level 2 — is any question measurement available at all?
            concepts['measurement_available'] = {
                'value': has_measurement,
                'reason': None if has_measurement else 'NO_MEASUREMENT_SNAPSHOT',
                'measured_questions': inventory['inventoried_questions'],
                'unmeasured_questions': inventory['unmeasured_questions'],
                'complete': computed,
            }

            # Level 3 — may a descriptive distribution be drawn?
            concepts['chart_disclosure'] = {
                'value': bool(accepted and access),
                'reason': (None if (accepted and access)
                           else ('REPORT_NOT_OPEN' if not access
                                 else 'SCIENTIFIC_AUTHORITY_UNVERIFIED')),
                'basis': 'MEASUREMENT_AUTHORITY',
                'authorized_questions': inventory['authorized_questions'],
            }

            # Level 4 — may an analytical finding be disclosed?
            concepts['finding_disclosure'] = {
                'value': bool(authorised and access),
                'reason': (None if (authorised and access)
                           else ('REPORT_NOT_OPEN' if not access
                                 else 'NO_AUTHORIZED_MEASUREMENT')),
                'basis': 'MEASUREMENT_AUTHORITY',
                'claim_admission': 'A10_REPORT_ADMISSION_REQUIRED_PER_CLAIM',
            }

            # Level 5 — is a business recommendation supported?
            #
            #    Nothing in this instrument supports one. A10 admits descriptive
            #    claims only; no recommendation evidence is admitted anywhere,
            #    and this service is not the place to invent that authority.
            concepts['recommendation_support'] = {
                'value': False,
                'reason': 'NO_ADMITTED_RECOMMENDATION_EVIDENCE',
                'requires': 'A10_REPORT_ADMISSION',
            }

            # Wire-compatible alias. `report_viewable` was the single gate
            # before the levels were separated; it now means exactly level 1,
            # so the direct report-context API and the Stage 5 button keep
            # reading the same value they always did.
            concepts['report_viewable'] = {
                'value': access,
                'reason': concepts['report_access']['reason'],
                'mode': concepts['report_access']['mode'],
                'findings_included': bool(authorised and access),
            }

            return {
                'contract_version': 'cq-report-eligibility/2',
                'assessment_id': str(assessment_id),
                'campaign_id': str(campaign['id']),
                'release_id': str(campaign['release_id']),
                'concepts': concepts,
                'view_report_available': access,
                # The five levels, stated separately so no consumer has to infer
                # one from another. Access never implies disclosure.
                'report_access': access,
                'measurement_available': has_measurement,
                'chart_disclosure': concepts['chart_disclosure']['value'],
                'finding_disclosure': concepts['finding_disclosure']['value'],
                'recommendation_support': False,
                'report_preview_available': context_present,
                'findings_available': bool(authorised and access),
                'collection_closure_required': False,
                # Access blockers only. A limitation narrows what a section may
                # say; it does not close the document.
                'reasons': reasons,
                'limitations': limitations,
                'evidence_scope': progress['evidence_scope'],
                'real_reportable': progress['real_reportable'],
                'progress': progress,
                'note': ('The saved respondent target is a respondent-count '
                         'requirement, not scientific sufficiency. Collection '
                         'closure is not required to open an already admissible '
                         'report. Report access, chart disclosure, finding '
                         'disclosure and recommendation support are separate '
                         'levels: access does not imply any of the others.'),
            }

    # -- write: target ----------------------------------------------------

    def set_target(self, actor, assessment_id, target, request_id):
        if not isinstance(target, int) or isinstance(target, bool):
            raise CqRefused('CQ_COLLECTION_TARGET_INVALID', 422)
        if target < MIN_TARGET or target > MAX_TARGET:
            raise CqRefused('CQ_COLLECTION_TARGET_INVALID', 422)
        request_id = UUID(str(request_id))

        with self.connection(actor) as c:
            campaign = self._campaign(c, actor, assessment_id)
            # Shared gate first, before any row lock. Closure takes the exclusive
            # form, so a target edit either completes before the closure or waits
            # and then sees ENDED.
            c.execute(_gate_key(campaign['id']), {'cid': str(campaign['id'])})
            existing = self._state(c, campaign['id'])

            if existing is not None and existing['last_request_id'] == request_id:
                return self._shape(assessment_id, campaign, existing,
                                   self._progress(c, campaign, existing),
                                   replayed=True)

            if existing is not None and existing['lifecycle_state'] == 'ENDED':
                # The target is a planning figure. Rewriting it after collection
                # has ended would restate the goal in the light of the result.
                # Refusing is the conservative default; whether an ended
                # collection may ever be re-targeted is a policy decision and is
                # not taken here.
                raise CqRefused('CQ_COLLECTION_ENDED_TARGET_LOCKED', 409)

            row = c.execute(text("""
                INSERT INTO cq_collection_state
                       (campaign_id, respondent_target, lifecycle_state,
                        state_revision, last_request_id)
                VALUES (:cid, :target, 'OPEN', 1, :rid)
                ON CONFLICT (campaign_id) DO UPDATE
                   SET respondent_target = EXCLUDED.respondent_target,
                       state_revision    = cq_collection_state.state_revision + 1,
                       last_request_id   = EXCLUDED.last_request_id,
                       updated_at        = now()
                 WHERE cq_collection_state.lifecycle_state = 'OPEN'
                RETURNING campaign_id, respondent_target, lifecycle_state, ended_at,
                          end_reason, ended_by_user_id, state_revision,
                          last_request_id, evidence_cutoff, completion_policy,
                          in_progress_disposition, target_at_closure,
                          reached_at_closure, created_at, updated_at
            """), {'cid': campaign['id'], 'target': target, 'rid': request_id}
            ).mappings().first()

            if row is None:
                # Lost a race with a concurrent End Collection.
                raise CqRefused('CQ_COLLECTION_ENDED_TARGET_LOCKED', 409)
            return self._shape(assessment_id, campaign, row,
                               self._progress(c, campaign, row))

    # -- write: end collection -------------------------------------------

    def end_collection(self, actor, assessment_id, request_id, reason=None, *,
                       completion_policy, in_progress_disposition,
                       evidence_cutoff=None):
        """Close the campaign. Atomic, idempotent, and deletes nothing.

        The two policy arguments are required and have no default. The
        assignment forbids inventing the production rule for closing below target
        or for in-progress sessions; requiring the caller to state both means the
        rule is always recorded with the closure rather than assumed by code.
        """
        if completion_policy not in COMPLETION_POLICIES:
            raise CqRefused('CQ_COLLECTION_POLICY_UNSUPPORTED', 422)
        if in_progress_disposition not in IN_PROGRESS_DISPOSITIONS:
            raise CqRefused('CQ_COLLECTION_DISPOSITION_UNSUPPORTED', 422)

        request_id = UUID(str(request_id))
        reason = (reason or '').strip()[:200] or None

        # Owner directive 2026-11-25: OWNER_DISCRETION is the adopted policy for
        # closing below target, and it carries a mandatory reason. Refused here
        # as a typed 422 rather than left to the database CHECK, so the caller
        # gets a code it can act on instead of a constraint violation. The CHECK
        # (cq_collection_state_owner_reason_chk) still exists as the backstop for
        # any path that bypasses this service.
        if completion_policy == 'OWNER_DISCRETION' and reason is None:
            raise CqRefused('CQ_COLLECTION_REASON_REQUIRED', 422)

        with self.connection(actor) as c:
            campaign = self._campaign(c, actor, assessment_id)
            # Exclusive gate first. Serialises against session start (shared) and
            # against target edits (shared).
            c.execute(text("SELECT pg_advisory_xact_lock("
                           "hashtextextended('cq.collection/' || :cid, 12))"),
                      {'cid': str(campaign['id'])})
            existing = self._state(c, campaign['id'])

            if existing is not None:
                if existing['last_request_id'] == request_id \
                        or existing['lifecycle_state'] == 'ENDED':
                    # Either the same request replayed, or collection is already
                    # closed. Both are the caller's desired end state, and both
                    # return it without a second transition.
                    return self._shape(assessment_id, campaign, existing,
                                       self._progress(c, campaign, existing),
                                       replayed=existing['last_request_id'] == request_id)

            # The situation at closure, frozen. Counted before the transition so
            # the record describes the collection that was closed.
            progress = self._progress(c, campaign, existing)
            target = progress['respondent_target']
            reached = progress['eligible_submitted_respondents']

            if completion_policy == 'TARGET_REACHED_ONLY':
                if target is None:
                    raise CqRefused('CQ_COLLECTION_TARGET_NOT_SET', 409)
                if reached < target:
                    raise CqRefused('CQ_COLLECTION_TARGET_NOT_REACHED', 409)

            cutoff = evidence_cutoff or datetime.now(timezone.utc)

            if existing is not None:
                row = c.execute(text("""
                    UPDATE cq_collection_state
                       SET lifecycle_state         = 'ENDED',
                           ended_at                = now(),
                           end_reason              = :reason,
                           ended_by_user_id        = :actor,
                           evidence_cutoff         = :cutoff,
                           completion_policy       = :policy,
                           in_progress_disposition = :disposition,
                           target_at_closure       = :target,
                           reached_at_closure      = :reached,
                           state_revision          = state_revision + 1,
                           last_request_id         = :rid,
                           updated_at              = now()
                     WHERE campaign_id = :cid AND lifecycle_state = 'OPEN'
                    RETURNING campaign_id, respondent_target, lifecycle_state, ended_at,
                              end_reason, ended_by_user_id, state_revision,
                              last_request_id, evidence_cutoff, completion_policy,
                              in_progress_disposition, target_at_closure,
                              reached_at_closure, created_at, updated_at
                """), {'cid': campaign['id'], 'rid': request_id, 'reason': reason,
                       'actor': str(actor), 'cutoff': cutoff,
                       'policy': completion_policy,
                       'disposition': in_progress_disposition,
                       'target': target, 'reached': reached}).mappings().first()
                if row is None:
                    raise CqRefused('CQ_COLLECTION_STATE_CONTENDED', 409)
            else:
                # No row yet: ending collection before a target was ever chosen is
                # a legitimate act under OWNER_DISCRETION, so the row is created
                # already ended rather than the request being refused for the
                # absence of a planning figure.
                row = c.execute(text("""
                    INSERT INTO cq_collection_state
                           (campaign_id, respondent_target, lifecycle_state, ended_at,
                            end_reason, ended_by_user_id, evidence_cutoff,
                            completion_policy, in_progress_disposition,
                            target_at_closure, reached_at_closure,
                            state_revision, last_request_id)
                    VALUES (:cid, NULL, 'ENDED', now(), :reason, :actor, :cutoff,
                            :policy, :disposition, NULL, :reached, 1, :rid)
                    RETURNING campaign_id, respondent_target, lifecycle_state, ended_at,
                              end_reason, ended_by_user_id, state_revision,
                              last_request_id, evidence_cutoff, completion_policy,
                              in_progress_disposition, target_at_closure,
                              reached_at_closure, created_at, updated_at
                """), {'cid': campaign['id'], 'rid': request_id, 'reason': reason,
                       'actor': str(actor), 'cutoff': cutoff,
                       'policy': completion_policy,
                       'disposition': in_progress_disposition,
                       'reached': reached}).mappings().first()

            return self._shape(assessment_id, campaign, row,
                               self._progress(c, campaign, row))
