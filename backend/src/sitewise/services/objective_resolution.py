"""One authoritative answer to "which research objectives does this assessment have?"

Why this module exists
----------------------
Before it, four mechanisms answered that question from four different table sets,
and they disagreed about the same assessment:

* ``stage3_completion._registration`` read the ``M2V2-09`` answer and reported six
  registered objectives -- but could not see an admitted BDJ objective at all.
* ``assessment_progress._OBJECTIVES_SQL`` enumerated objective *rows* in
  ``m2_confirmed_uncertainties`` and therefore could not see the six fixed
  objectives, which exist by registry rather than by row. It also joined on
  ``confirmation_id`` alone, so a row from another revision could leak in.
* ``m2.read_questionnaire_preview`` ran its own queries.
* ``qg_candidate_read`` resolved per-objective authority correctly but under two
  separate vocabularies.

At revision 35 of assessment ``1ec3e873`` the first reported six objectives and the
second reported zero. Both were "correct" against their own tables, which is
exactly the problem.

What this module does not do
----------------------------
* It does not decide a stage. ``stage3_completion``, ``assessment_progress`` and
  ``questionnaire_readiness`` each apply their own rule to this answer.
* It does not write. Every statement is a SELECT.
* It does not invent an objective. ``objective_registry`` is the enumeration and
  ``m2_bdj_objective_admissions`` is the only source of an additional one.
* It does not treat "no disposition recorded" as permission. An absent or
  unrecognised disposition resolves to ``UNRESOLVED``, never to
  ``QUESTIONNAIRE``.

States are reported separately, never collapsed into one boolean: registered,
selected, applicable, approved, admitted, questionnaire-eligible,
other-evidence-required, measurement-pending, measurement-approved,
not-applicable, unresolved.
"""
from __future__ import annotations

from typing import Any, Iterable

from sitewise.project1 import objective_identity
from sitewise.project1.qg_v7_input import exact_offer_hold_reason

#: Version of this contract. A change to the state vocabulary or to the
#: derivation rules is a new version, because a stored traceability record has to
#: name the resolution it was computed under.
CONTRACT_VERSION = 'sitewise-objective-resolution/2'

#: Evidence-requirement vocabulary. Closed, and there is no default that grants
#: eligibility: anything unrecognised is ``UNRESOLVED``.
QUESTIONNAIRE = 'QUESTIONNAIRE'
OTHER_EVIDENCE = 'OTHER_EVIDENCE'
OUT_OF_SCOPE = 'OUT_OF_SCOPE'
UNRESOLVED = 'UNRESOLVED'

EVIDENCE_REQUIREMENTS = (QUESTIONNAIRE, OTHER_EVIDENCE, OUT_OF_SCOPE, UNRESOLVED)

#: Dispositions that make an admitted objective a questionnaire input.
#: ``LINK_EXISTING_OBJECTIVE`` binds a fixed objective, so the questionnaire is
#: the right instrument and the objective_id carries the construct.
_QUESTIONNAIRE_DISPOSITIONS = frozenset({
    'LINK_EXISTING_OBJECTIVE',
    'LINK_EXISTING_OBJECTIVE_OR_NO_ACTION',
})

#: Dispositions that name a real gap the questionnaire cannot answer.
_OTHER_EVIDENCE_DISPOSITIONS = frozenset({
    'OTHER_EVIDENCE_REQUIRED',
    # A novel candidate is survey-suitable in principle, but it is by definition
    # not one of the six fixed objectives, so it binds ``objective_id = NULL``
    # and no measurement specification can resolve for it yet. It therefore
    # needs something other than a questionnaire before it can be measured.
    'NEW_OPTIONAL_CANDIDATE',
})

#: Dispositions the policy refuses outright: the survey is the wrong instrument.
_REFUSED_DISPOSITIONS = frozenset({
    'BUSINESS_DECISION_REQUIRED', 'HOLD_REVIEW', 'NO_ACTION',
})

#: Admissible, but the question may not be drafted yet.
_CLARIFICATION_DISPOSITIONS = frozenset({'ENTREPRENEUR_CLARIFICATION'})


def _fixed_rows(answers: dict) -> list[dict]:
    """The six permanent objectives, identified by the Restored V3 catalogue.

    Pure. ``answers`` is the ``research_intention`` mapping from the M2 store.
    Registration is a disposition over a system-defined set: no entrepreneur
    action creates or retires one of the six, and no objective row is required
    for one to exist.  The application boundary uses the Restored V3 canonical
    spelling ``O01``..``O06``; the historical ``O1``..``O6`` value is carried
    beside it so legacy records and contracts remain readable.
    """
    from sitewise.project1.issue_resolution import TOPIC_TO_OBJECTIVE
    from sitewise.project1.objective_registry import OBJECTIVES

    topic_item = 'M2V2-09'
    answer = (answers or {}).get(topic_item)
    readable = bool(answer) and answer.get('answer_state') == 'ANSWERED'

    value = (answer or {}).get('value') or []
    if isinstance(value, str):
        value = [value]
    codes = {str(code) for code in value}
    declined = 'NONE' in codes

    by_legacy = {o.objective_id: o for o in OBJECTIVES}
    definitions = objective_identity.permanent_definitions()
    objective_identity.validate_definitions(definitions)
    rows: list[dict] = []
    for topic_code, legacy_id in TOPIC_TO_OBJECTIVE.items():
        canon = objective_identity.canonical(legacy_id)
        objective = by_legacy[legacy_id]
        definition = definitions[canon]
        selected = readable and (topic_code in codes) and not declined
        # The declaration records a research *intention*. It does not decide
        # whether a permanent fixed objective is in scope: OD-03's derivation
        # (``NOT_SELECTED -> OUT_OF_SCOPE``) is an unadopted proposal
        # (``TOPIC_MAPPING_STATUS = 'PROPOSED_NOT_ADOPTED'``), and no owner
        # decision authorises M2V2-09 to retire one of the six. Selection is
        # therefore reported as ``disposition`` only.
        if not readable:
            disposition = 'UNRESOLVED'
        elif declined:
            disposition = 'DECLINED'
        elif selected:
            disposition = 'SELECTED'
        else:
            disposition = 'NOT_SELECTED'
        # All six are the instrument's own topic codes, so the questionnaire is
        # the instrument that measures them by construction. That is measurement
        # *applicability*, not a demand that a new question be generated: whether
        # an objective is already covered is decided by
        # ``question_coverage.derive`` from items that exist.
        requirement = QUESTIONNAIRE
        rows.append({
            'objective_id': canon,
            'legacy_objective_id': legacy_id,
            'kind': 'FIXED',
            'name': definition['name'],
            'construct': definition['definition'],
            'topic_code': topic_code,
            'registry_version': objective_identity.REGISTRY_VERSION,
            'mandatory': objective.mandatory,
            'disposition': disposition,
            # Permanent scope, independent of the declaration.
            'in_scope': True,
            'scope': 'PERMANENT',
            'selection': disposition,
            'applicable': requirement == QUESTIONNAIRE,
            'evidence_requirement': requirement,
            'qg_identity': canon,
            'identity_authority': objective_identity.SOURCE_SHA256,
            'report_section': objective.report_section,
            'mapping_blocker': objective.mapping_blocker,
        })
    return rows


def _additional_rows(proposals: Iterable[dict], decisions: dict,
                     admissions: dict) -> list[dict]:
    """Admitted BDJ objectives, one row per approved-and-admitted proposal.

    Pure. A proposal with no decision is not an objective; a rejected proposal is
    not an objective; an approved proposal with no admission is an objective that
    Stage 3's T3-05 reports as ``APPROVED_NOT_ADMITTED`` and which this resolver
    deliberately does **not** report as resolved.
    """
    rows: list[dict] = []
    for proposal in proposals:
        pid = str(proposal['proposal_id'])
        decision = (decisions.get(proposal['proposal_id']) or [])
        if not decision or decision[0].get('decision') != 'APPROVED':
            continue
        admission = (admissions.get(proposal['proposal_id']) or [])
        if not admission:
            continue
        record = admission[0]
        objective_id = record.get('objective_id')
        disposition = record.get('policy_disposition')

        if disposition is None:
            requirement = UNRESOLVED
        elif disposition in _REFUSED_DISPOSITIONS:
            requirement = OUT_OF_SCOPE
        elif disposition in _CLARIFICATION_DISPOSITIONS:
            # Admissible, but the question may not be drafted yet.
            requirement = UNRESOLVED
        elif disposition in _OTHER_EVIDENCE_DISPOSITIONS:
            requirement = OTHER_EVIDENCE
        elif disposition in _QUESTIONNAIRE_DISPOSITIONS and objective_id:
            requirement = QUESTIONNAIRE
        elif disposition in _QUESTIONNAIRE_DISPOSITIONS:
            # Binds no fixed objective, so no measurement specification can
            # resolve: it is a gap that needs something else first.
            requirement = OTHER_EVIDENCE
        else:
            # A disposition this module does not know must never become a
            # questionnaire authorisation by omission.
            requirement = UNRESOLVED

        qg_eligible = (requirement == QUESTIONNAIRE
                       and disposition is not None
                       and objective_id is not None)
        canon = objective_identity.canonical(objective_id) if objective_id else None
        catalogue = objective_identity.additional_definitions()
        additional_id = canon if canon in catalogue else None
        qg_eligible = qg_eligible and additional_id is not None
        definition = catalogue.get(additional_id) or {}
        rows.append({
            'objective_id': additional_id,
            'legacy_objective_id': objective_id,
            'kind': 'ADDITIONAL',
            'name': definition.get('name') or proposal.get('research_objective') or proposal.get('problem'),
            'construct': definition.get('definition') or proposal.get('research_objective') or proposal.get('problem'),
            'topic_code': None,
            'registry_version': None,
            'mandatory': False,
            'disposition': 'ADMITTED',
            'in_scope': True,
            'scope': 'ADDITIONAL',
            # An additional objective has its own identity. Reporting the bare
            # fixed id here made an admitted objective collide with the
            # permanent one it links to: two rows named ``O3`` with different
            # evidence requirements, and coverage keyed on the shared name could
            # not tell them apart. The fixed binding is carried separately, so a
            # disposition on the additional objective can never overwrite the
            # fixed objective's own requirement.
            'fixed_objective_id': canon if canon in objective_identity.CANONICAL_IDS else None,
            'applicable': requirement == QUESTIONNAIRE,
            'evidence_requirement': requirement,
            'qg_identity': additional_id,
            'proposal_ref': f'proposal:{pid}',
            'report_section': None,
            'mapping_blocker': None if additional_id else 'OBJECTIVE_CATALOGUE_MAPPING_REQUIRED',
            'admission_id': str(record.get('admission_id') or '') or None,
            'proposal_id': pid,
            'policy_disposition': disposition,
            'policy_version': record.get('policy_version'),
            'decision': 'APPROVED',
            'qg_eligible': qg_eligible,
            'reason_not_eligible': None if qg_eligible else (
                'OBJECTIVE_CATALOGUE_MAPPING_REQUIRED' if additional_id is None else
                'OTHER_EVIDENCE_REQUIRED' if requirement == OTHER_EVIDENCE
                else 'ADMISSION_DISPOSITION_UNRESOLVED' if requirement == UNRESOLVED
                else 'ADMISSION_BINDS_NO_FIXED_OBJECTIVE'
                if objective_id is None else 'NOT_APPLICABLE'),
        })
    return rows


def _apply_measurement(rows: list[dict], verified_objectives: Iterable[dict],
                       candidates: Iterable[dict]) -> None:
    """Attach measurement readiness. Mutates in place; pure over its inputs.

    ``verified_objectives`` are entrepreneur-authored objective rows with their
    provenance verdict, each carrying the ``priority`` topic it resolves. A
    verified row whose ``priority`` is a topic code makes that fixed objective
    measurement-ready -- this is the same fact ``_registration`` reported as
    ``measurement_ready``.

    A verified QG candidate with a measurement specification makes its objective
    measurement-ready too, which is the additional-objective path.
    """
    from sitewise.project1.issue_resolution import TOPIC_TO_OBJECTIVE

    ready_topics = {row.get('priority') for row in verified_objectives
                    if row.get('verified')}
    measured_identities = {
        str(c.get('objective_id')) for c in candidates
        if c.get('measurement_id') and c.get('candidate_state') == 'VALIDATED'
    }

    for row in rows:
        if row['kind'] == 'FIXED':
            measured = row['topic_code'] in ready_topics
        else:
            measured = row['qg_identity'] in measured_identities
        row['measurement_ready'] = bool(measured)
        row['measurement_state'] = ('APPROVED' if measured else 'PENDING'
                                    if row['evidence_requirement'] == QUESTIONNAIRE
                                    else 'NOT_REQUIRED'
                                    if row['evidence_requirement'] == OUT_OF_SCOPE
                                    else 'PENDING')


def canonicalize_candidate_rows(candidates: list[dict], *, revision) -> list[dict]:
    """Apply the same identity and selection rule to collected candidate rows."""
    for candidate in candidates:
        raw = candidate.get('objective_id')
        if raw is not None:
            candidate['legacy_objective_id'] = str(raw)
            try:
                candidate['objective_id'] = objective_identity.canonical(raw)
            except objective_identity.ObjectiveIdentityError as exc:
                candidate['identity_error'] = exc.code
        candidate['selection_confirmed'] = bool(
            candidate.get('selection_id')
            and candidate.get('selection_revision') == revision)
    return candidates


def fixed_registration(answers: dict,
                       verified_objectives: Iterable[dict]) -> dict:
    """The six fixed objectives, dispositions and measurement readiness.

    Public, pure, and the **only** derivation of "which topics are selected".
    ``resolve_from_records`` builds these same rows and then adds the admitted
    objectives; Stage 3's registration step projects this result into the
    ``sitewise-stage3-completion/3`` payload. Two copies of this derivation is
    precisely how Stages 3, 4 and 5 came to disagree about the selected set, so
    a second copy is not permitted -- consumers call here.

    ``declaration_readable`` is False only when the research-intention answer
    itself cannot be read, which is a real gap in the declaration. A selected
    topic with no verified objective is still SELECTED: readiness is reported
    separately as ``measurement_pending`` and never unregisters the objective.
    """
    rows = _fixed_rows(answers)
    _apply_measurement(rows, verified_objectives, [])
    return {
        'contract_version': CONTRACT_VERSION,
        'rows': rows,
        'declaration_readable': any(r['disposition'] != 'UNRESOLVED'
                                    for r in rows),
        'declined': all(r['disposition'] == 'DECLINED' for r in rows),
        'selected': [r['objective_id'] for r in rows
                     if r['disposition'] == 'SELECTED'],
        'measurement_ready': [r['objective_id'] for r in rows
                              if r['disposition'] == 'SELECTED'
                              and r['measurement_ready']],
        'measurement_pending': [r['objective_id'] for r in rows
                                if r['disposition'] == 'SELECTED'
                                and not r['measurement_ready']],
    }


def resolve_from_records(records: dict) -> dict:
    """Resolve objectives from already-collected records. Pure, no I/O.

    ``records`` carries: ``answers`` (research-intention mapping),
    ``proposals``, ``decisions``, ``admissions``, ``verified_objectives``,
    ``candidates``, plus the provenance keys echoed into the result.
    """
    fixed = _fixed_rows(records.get('answers') or {})
    restored=records.get('restored_v3_packet')
    additional = _additional_rows(records.get('proposals') or [],
                                 records.get('decisions') or {},
                                 records.get('admissions') or {})
    if restored:
        from sitewise.project1.qg_v7_input import _append_restored_additional
        approved,_=_append_restored_additional([],packet=restored,
            justifications=records.get('restored_justifications') or {})
        for objective in approved:
            additional.append({'objective_id':objective.objective_id,
                'qg_identity':objective.objective_id,'kind':'ADDITIONAL',
                'name':objective.name,'construct':objective.construct_name,
                'mandatory':False,'disposition':'ADMITTED','decision':'APPROVED',
                'in_scope':True,'scope':'ADDITIONAL',
                'applicable':objective.eligible(),'evidence_requirement':QUESTIONNAIRE,
                'qg_eligible':objective.eligible() and objective.measurement_ready,
                'decision_ref':objective.decision_ref,
                'measurement_readiness_basis':'CONFIRMED_BCB_ENGINE',
                'generation_measurement_ready':objective.measurement_ready,
                'report_section':None,'mapping_blocker':None})
    rows = fixed + additional
    _apply_measurement(rows, records.get('verified_objectives') or [],
                       records.get('candidates') or [])
    if restored:
        # Restored V3 registers permanent scope directly; it has no M2V2-09.
        # Stimulus readiness is not scientific measurement approval.
        from sitewise.project1.qg_v7_input import offer_from_packet,_readiness
        offer,_,_=offer_from_packet(restored)
        readiness=_readiness(restored,offer)
        for row in fixed:
            row.update(disposition='SELECTED',selection='SELECTED',selection_basis='PERMANENT_REGISTRY_SCOPE',
                measurement_ready=bool(readiness.get(row['objective_id'])),
                measurement_state='STIMULUS_READY' if readiness.get(row['objective_id']) else 'STIMULUS_PENDING',
                measurement_readiness_basis='CONFIRMED_BCB_ENGINE',scientifically_approved=False)
    # The confirmed declaration's own engine verdict (``measurement_readiness``
    # rows in a restored-V3 BCB packet), collected at read time and attached
    # per objective. Coverage consumes this to report a legitimate hold as a
    # hold rather than as an owner-actionable uncovered gap.
    engine_holds = records.get('engine_holds') or {}
    for row in rows:
        row['engine_hold'] = engine_holds.get(str(row['qg_identity']))

    eligible = [r for r in rows if r['evidence_requirement'] == QUESTIONNAIRE]
    return {
        'contract_version': CONTRACT_VERSION,
        'assessment_id': records.get('assessment_id'),
        'revision': records.get('revision'),
        'confirmation_id': records.get('confirmation_id'),
        'source_fingerprint': records.get('source_fingerprint'),
        'declaration_readable': any(r['disposition'] != 'UNRESOLVED' for r in fixed),
        'declined': all(r['disposition'] == 'DECLINED' for r in fixed),
        'fixed': fixed,
        'additional': additional,
        'objectives': rows,
        'counts': {
            'fixed_total': len(fixed),
            'fixed_selected': sum(1 for r in fixed if r['disposition'] == 'SELECTED'),
            'additional_admitted': len(additional),
            'questionnaire_eligible': len(eligible),
            'other_evidence': sum(1 for r in rows
                                  if r['evidence_requirement'] == OTHER_EVIDENCE),
            'unresolved': sum(1 for r in rows
                              if r['evidence_requirement'] == UNRESOLVED),
            'out_of_scope': sum(1 for r in rows
                                if r['evidence_requirement'] == OUT_OF_SCOPE),
            'measurement_ready': sum(1 for r in rows if r['measurement_ready']),
        },
    }


def collect(cur, *, assessment_id, actor_id: Any) -> dict:
    """Read the authoritative records for one assessment at its current revision.

    Read-only. Scoped to the current confirmation: a row from a superseded
    revision is never returned, because downstream evidence is only evidence for
    the revision it was produced under.
    """
    def rows(sql, params):
        cur.execute(sql, params)
        return [dict(zip([d[0] for d in cur.description], r))
                for r in cur.fetchall()]

    head = rows(
        "select a.id, a.owner_user_id, a.revision, a.confirmed_revision, "
        "       c.id as confirmation_id, c.assessment_revision, c.snapshot_digest "
        "from public.m2_assessments a "
        "left join public.m2_confirmation_snapshots c "
        "       on c.assessment_id = a.id "
        "      and c.assessment_revision = a.revision "
        "      and a.confirmed_revision = a.revision "
        "      and c.actor_user_id = a.owner_user_id "
        "where a.id = %s", (assessment_id,))
    if not head:
        return {'assessment_id': str(assessment_id), 'revision': None,
                'confirmation_id': None, 'source_fingerprint': None,
                'answers': {}, 'proposals': [], 'decisions': {},
                'admissions': {}, 'verified_objectives': [], 'candidates': []}
    h = head[0]
    revision = h['assessment_revision']

    answers = {}
    if revision is not None:
        for row in rows(
                "select distinct on (iv.item_key) iv.item_key, ar.answer_state, "
                "       ar.value_json "
                "from public.m2_answer_revisions ar "
                "join public.m2_item_versions iv on iv.id = ar.item_version_id "
                "where ar.assessment_id = %s "
                "  and iv.item_key in ('M2V2-09','M2V2-10','M2V2-11') "
                "  and ar.assessment_revision <= %s "
                "order by iv.item_key, ar.assessment_revision desc, ar.created_at desc",
                (assessment_id, revision)):
            answers[row['item_key']] = {'answer_state': row['answer_state'],
                                        'value': row['value_json']}

    proposals, decisions, admissions = [], {}, {}
    if revision is not None:
        proposals = rows(
            "select proposal_id, review_state, context_packet_hash, "
            "       confirmation_revision, execution_mode, research_objective, problem "
            "from public.m2_bdj_objective_proposals "
            "where assessment_id = %s and confirmation_revision = %s "
            "order by created_at", (assessment_id, revision))
        for p in proposals:
            decisions[p['proposal_id']] = rows(
                "select decision from public.m2_bdj_objective_decisions "
                "where proposal_id = %s order by decided_at desc",
                (p['proposal_id'],))
            admissions[p['proposal_id']] = rows(
                "select admission_id, objective_id, policy_disposition, "
                "       policy_version, decision "
                "from public.m2_bdj_objective_admissions "
                "where proposal_id = %s order by created_at desc",
                (p['proposal_id'],))

    from sitewise.services.assessment_progress import VERIFIED_OBJECTIVE_SQL
    verified = []
    if h['confirmation_id'] is not None:
        verified = rows(
            "with cur as (select %s::uuid as m2_id, %s::uuid as confirmation_id, "
            "                    %s::integer as assessment_revision, "
            "                    %s::text as snapshot_digest, %s::uuid as owner_user_id) "
            "select u.id, s.provenance->>'priority' as priority, "
            f"       coalesce({VERIFIED_OBJECTIVE_SQL}, false) as verified "
            "from cur join public.m2_confirmed_uncertainties u "
            "  on u.confirmation_id = cur.confirmation_id "
            "left join public.m2_research_objective_sources s on s.objective_id = u.id",
            (assessment_id, h['confirmation_id'], revision,
             h['snapshot_digest'], actor_id))

    # The engine's own measurement verdict for this confirmation. Only a
    # packet that carries ``measurement_readiness`` rows (BCB-RESTORED-V3/1)
    # can express a hold; a v1 packet yields an empty mapping and coverage
    # behaves exactly as before.
    engine_holds: dict = {}
    packet = {}
    if revision is not None and h['confirmation_id'] is not None:
        packet_rows = rows(
            "select packet_json from public.m2_business_contexts "
            "where confirmation_id = %s AND lifecycle_status='PERSISTED' order by created_at desc limit 1",
            (h['confirmation_id'],))
        packet = (packet_rows[0]['packet_json'] or {}) if packet_rows else {}
        readiness = packet.get('measurement_readiness')
        if isinstance(readiness, list):
            for entry in readiness:
                if not isinstance(entry, dict):
                    continue
                oid = entry.get('id')
                if oid and entry.get('ready') is False:
                    reason = entry.get('reason') or ''
                    # O03's engine row has no reason text of its own: the
                    # deterministic rule only sets `ready`. Name the exact
                    # missing terms from the very packet the engine judged, so
                    # the blocking reason is actionable without ever relaxing
                    # the hold or inventing an offer value.
                    if str(oid) == 'O03' and not reason:
                        reason = exact_offer_hold_reason(packet)
                    engine_holds[str(oid)] = {
                        'status': entry.get('status') or '',
                        'reason': reason,
                    }

    candidates = []
    if revision is not None:
        # One row per current candidate, with the authoritative review and
        # entrepreneur selection joined from their own append-only records.
        # A plain review join could fan out or read a superseded decision;
        # LATERAL keeps the newest one.  Selection is deliberately a separate
        # fact: APPROVE_FOR_REVIEW is not questionnaire admission.
        candidates = rows(
            "select c.candidate_id, c.objective_id, c.objective_kind, "
            "       c.candidate_state, c.structural_status, c.semantic_status, "
            "       c.provenance_status, c.measurement_id, "
            "       rv.decision as review_decision, "
            "       rv.recorded_at as review_recorded_at, "
            "       aq.selection_id::text as selection_id, "
            "       aq.assessment_revision as selection_revision, "
            "       aq.selected_by::text as selected_by, "
            "       aq.recorded_at as selection_recorded_at "
            "from public.m2_qg_candidates c "
            "left join lateral ("
            "  select r.decision, r.recorded_at "
            "    from public.m2_qg_candidate_reviews r "
            "   where r.candidate_id = c.candidate_id "
            "   order by r.recorded_at desc limit 1) rv on true "
            "left join lateral ("
            "  select a.selection_id, a.assessment_revision, a.selected_by, a.recorded_at "
            "    from public.m2_qg_active_question_current a "
            "   where a.candidate_id = c.candidate_id "
            "     and a.assessment_id = c.assessment_id "
            "     and a.assessment_revision = c.assessment_revision "
            "   order by a.recorded_at desc limit 1) aq on true "
            "where c.assessment_id = %s and c.assessment_revision = %s",
            (assessment_id, revision))
        candidates = canonicalize_candidate_rows(candidates, revision=revision)

    restored_justifications={}
    if packet.get('restored_v3'):
        from sitewise.project1.qg_v7_input import applicable_restored_decisions
        historical=rows(
            "select distinct on (objective_id) * from public.m2_restored_v3_justification_decisions "
            "where assessment_id=%s order by objective_id,decided_at desc",(assessment_id,))
        def association(old):
            from sitewise.services.restored_objective_applicability import ao03_applicability
            from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
            original=rows("select * from public.m2_business_contexts where assessment_id=%s "
                "and confirmation_id=%s and packet_hash=%s and lifecycle_status='PERSISTED' "
                "order by created_at desc limit 1",(assessment_id,old['confirmation_id'],old['context_packet_hash']))
            if not original:return None
            PersistedBusinessContextService._response(dict(original[0]))
            return ao03_applicability(old,packet,original[0]['packet_json'])
        restored_justifications=applicable_restored_decisions(historical,packet,revalidate=association)
    return {
        'assessment_id': str(assessment_id),
        'revision': revision,
        'confirmation_id': (str(h['confirmation_id'])
                            if h['confirmation_id'] else None),
        'source_fingerprint': None,
        'answers': answers,
        'proposals': proposals,
        'decisions': decisions,
        'admissions': admissions,
        'verified_objectives': [{'id': str(r['id']), 'priority': r['priority'],
                                 'verified': bool(r['verified'])} for r in verified],
        'candidates': candidates,
        'engine_holds': engine_holds,
        'restored_v3_packet': packet if packet.get('restored_v3') else None,
        'restored_justifications':restored_justifications,
    }


def resolve(cur, *, assessment_id, actor_id) -> dict:
    """Collect then resolve. Read-only end to end."""
    return resolve_from_records(collect(cur, assessment_id=assessment_id,
                                        actor_id=actor_id))


__all__ = [
    'CONTRACT_VERSION', 'EVIDENCE_REQUIREMENTS',
    'QUESTIONNAIRE', 'OTHER_EVIDENCE', 'OUT_OF_SCOPE', 'UNRESOLVED',
    'collect', 'resolve', 'resolve_from_records',
]
