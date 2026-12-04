"""QG V7 production binding: confirmed BCB + persisted Stage 3 decisions + active bank.

Why this module exists
----------------------
The V7 contract (``qg_v7.py``) is deliberately server-internal: it accepts a typed
envelope and never a browser payload. Nothing in ``src`` built that envelope from
the real records, so the candidate could only be exercised against synthetic
fixtures. This module is that builder. Its persisted inputs include:

1. ``m2_assessments``                 — owner, instrument, confirmed revision.
2. ``m2_confirmation_snapshots``      — the confirmed revision's digest.
3. ``m2_business_contexts``           — the confirmed BCB packet and its hash.
4. ``m2_item_versions``               — the *active* fixed questionnaire bank.
5. ``m2_bdj_objective_proposals`` / ``m2_bdj_objective_decisions`` /
   ``m2_bdj_objective_admissions``    — the owner's Stage 3 Approve/Reject record.
6. ``m2_measurement_specs`` / ``m2_measurement_decisions`` — reusable approved specifications.

What it refuses
---------------
* A BCB whose ``snapshot_digest`` is not the confirmation's digest (the packet was
  built from a different revision).
* A BCB that is not ``PERSISTED``, or that belongs to another owner.
* An assessment with no confirmed revision.
* An instrument that is not ``AUTHORIZED``.
* Any objective whose approval was recorded against a *different* confirmation or
  revision: the decision is kept, but ``applicability_revalidated`` is false, so
  ``Objective.eligible()`` is false and no question may be generated for it.

What it does not claim
----------------------
Permanent objective scope comes from the versioned registry. A BDJ proposal
link cannot supply or replace it. Current-context verification precedes the
assembly. Additional objectives retain their persisted admission and approval
requirements. Execution consent is a separate backend control for every call;
neither registry scope nor this input grants permission to dispatch or field.
"""
from __future__ import annotations

from sqlalchemy import text

from sitewise.project1 import objective_registry as registry
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.qg_v7 import (
    Applicability, Binding, ExistingQuestion, Fact, Input, Objective, Offer,
    Option, Policy, bank_digest,
)

#: Version of this builder. A persisted V7 run names it, so a behavioural change
#: is a new version rather than a silent reinterpretation of old rows.
INPUT_VERSION = 'QG-V7-INPUT/1.1'

#: The M2 instrument declares objectives as ``O1``..``O6``; the V7 contract uses
#: ``O01``..``O06``. This is a *format* normalisation of one identity, not a
#: positional mapping between different objective systems.
PERMANENT_ALIAS = {f'O{i}': f'O{i:02}' for i in range(1, 7)}

#: Additional-objective slots the V7 contract recognises.
ADDITIONAL_IDS = frozenset(f'AO{i:02}' for i in range(1, 8))

#: The measurement requirement vocabulary used for the six permanent objectives.
#: Each entry restates one registry construct as a partitionable requirement, so
#: the model's coverage claim is a partition of a *declared* set rather than of
#: a set it invented. ``O03`` carries the exact-offer requirement separately
#: because the BCB either declares all five offer terms or it does not.
REQUIREMENTS = {
    'O01': ('stated_interest_in_confirmed_concept',),
    'O02': ('stated_preference_among_specified_products',),
    'O03': ('stated_acceptability_of_exact_priced_offer', 'exact_offer_terms_complete'),
    'O04': ('stated_preference_among_allowed_service_modes',),
    'O05': ('stated_preference_for_experience_features',),
    'O06': ('interest_reported_by_verified_segment',),
}

#: Which permanent objective needs the five exact offer terms before a question
#: may be drafted for it.
EXACT_OFFER_OBJECTIVE = 'O03'

#: The five terms the restored offer contract requires, in the order the source
#: HTML names them. ``fulfil`` is the source's spelling of service fulfilment.
OFFER_TERMS = ('product', 'portion', 'price', 'service', 'charges')


def _bind(conn, actor_id) -> None:
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    from sitewise.services.business_context_v1 import ContextRefused
    try:
        bind_restricted_principal(conn, actor_id)
    except ContextRefused as exc:  # pragma: no cover - refusal path
        raise WorkflowHeld(exc.code) from None


def load_confirmed_context(engine, *, actor_id, assessment_id) -> dict:
    """The confirmed revision, its BCB packet and the active instrument.

    Every join is on the confirmed revision. A packet built for revision 36 is
    not the source of revision 37's questions, and reading the newest packet
    regardless would silently bind a stale projection to a newer confirmation.
    """
    with engine.connect() as conn:
        _bind(conn, actor_id)
        assessment = conn.execute(text("""
            SELECT id, owner_user_id, instrument_id, revision, confirmed_revision
              FROM public.m2_assessments
             WHERE id = :a
        """), {'a': str(assessment_id)}).mappings().one_or_none()
        if assessment is None:
            raise WorkflowHeld('QG_V7_ASSESSMENT_NOT_FOUND')
        if str(assessment['owner_user_id']) != str(actor_id):
            raise WorkflowHeld('QG_V7_ASSESSMENT_NOT_OWNED')
        revision = assessment['confirmed_revision']
        if revision is None:
            raise WorkflowHeld('QG_V7_NO_CONFIRMED_REVISION')
        if assessment['revision'] != revision:
            raise WorkflowHeld('QG_V7_CONFIRMATION_NOT_CURRENT')

        snapshot = conn.execute(text("""
            SELECT id, assessment_revision, snapshot_digest
              FROM public.m2_confirmation_snapshots
             WHERE assessment_id = :a AND assessment_revision = :r
             ORDER BY created_at DESC
             LIMIT 1
        """), {'a': str(assessment_id), 'r': int(revision)}).mappings().one_or_none()
        if snapshot is None:
            raise WorkflowHeld('QG_V7_CONFIRMATION_NOT_FOUND')

        context = conn.execute(text("""
            SELECT c.context_id, c.confirmation_id, c.assessment_revision,
                   c.schema_version, c.builder_version, c.lifecycle_status,
                   c.snapshot_digest, c.packet_hash, c.packet_json
              FROM public.m2_business_context_builds b
              JOIN public.m2_business_contexts c ON c.context_id=b.context_id
             WHERE b.assessment_id = :a AND c.assessment_id=:a
               AND b.confirmation_id = :c AND c.confirmation_id=:c
               AND b.assessment_revision = :r AND c.assessment_revision=:r
               AND b.status='PERSISTED' AND c.lifecycle_status = 'PERSISTED'
        """), {'a': str(assessment_id), 'c': str(snapshot['id']),
               'r': int(revision)}).mappings().one_or_none()
        if context is None:
            raise WorkflowHeld('QG_V7_CONFIRMED_BCB_NOT_PERSISTED')
        if str(context['snapshot_digest']) != str(snapshot['snapshot_digest']):
            # The packet was built from a different confirmation than the one it
            # claims. Binding it would make the run cite a source that never
            # produced it.
            raise WorkflowHeld('QG_V7_BCB_CONFIRMATION_MISMATCH')

        instrument = conn.execute(text("""
            SELECT id, code, version_tag, approval_state, schema_digest
              FROM public.m2_instrument_versions
             WHERE id = :i
        """), {'i': str(assessment['instrument_id'])}).mappings().one_or_none()
        if instrument is None:
            raise WorkflowHeld('QG_V7_INSTRUMENT_NOT_FOUND')
        if str(instrument['approval_state']) != 'AUTHORIZED':
            raise WorkflowHeld('QG_V7_INSTRUMENT_NOT_AUTHORIZED')

        items = conn.execute(text("""
            SELECT item_key, question_text, requiredness, answer_kind,
                   option_values, allowed_states, lifecycle, sort_order
              FROM public.m2_item_versions
             WHERE instrument_id = :i AND lifecycle = 'ACTIVE'
             ORDER BY sort_order, item_key
        """), {'i': str(instrument['id'])}).mappings().all()

    # Generation, selection and objective readback use the same reproduction
    # guard as the authenticated application, not merely a persisted hash.
    from uuid import UUID
    from sitewise.repositories.business_context_repository import SqlBusinessContextStore
    from sitewise.repositories.m2_context_bindings import M2ContextBindings
    from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
    from sitewise.services.ports.business_context_store_port import ContextActor
    service = PersistedBusinessContextService(SqlBusinessContextStore(engine, M2ContextBindings))
    status = service.status(UUID(str(assessment_id)), UUID(str(snapshot['id'])),
                            ContextActor(UUID(str(actor_id)), 'entrepreneur'))
    if status.get('source_is_current') is not True:
        raise WorkflowHeld('QG_V7_CURRENT_CONTEXT_REQUIRED')

    packet = context['packet_json']
    if isinstance(packet, str):  # psycopg may hand back text for a jsonb column
        import json
        packet = json.loads(packet)
    return {
        'assessment_id': str(assessment['id']),
        'owner_user_id': str(assessment['owner_user_id']),
        'revision': int(revision),
        'confirmation_id': str(snapshot['id']),
        'snapshot_digest': str(snapshot['snapshot_digest']),
        'context_id': str(context['context_id']),
        'context_packet_hash': str(context['packet_hash']),
        'bcb_schema': str(context['schema_version']),
        'bcb_builder': str(context['builder_version']),
        'packet': packet,
        'instrument': dict(instrument),
        'items': [dict(i) for i in items],
    }


def _coded_options(item: dict) -> list[Option]:
    values = item.get('option_values') or {}
    if isinstance(values, str):
        import json
        values = json.loads(values)
    options = values.get('options') or []
    return [Option(code=str(o['code']), label=str(o['label']), exclusive=False)
            for o in options if o.get('code') and o.get('label')]


def _derived_options(item: dict, bank: dict[str, dict]) -> list[Option]:
    """Options an item inherits from its declared source item.

    ``M2V2-05`` and ``M2V2-10`` declare ``derive_single`` over another item's
    answers instead of repeating the option list. Reading that rule is not
    invention: the instrument states the derivation, including which codes are
    excluded. Treating them as open-ended instead would drop two coded items out
    of coverage evaluation and invite duplicate drafts.
    """
    values = item.get('option_values') or {}
    if isinstance(values, str):
        import json
        values = json.loads(values)
    rules = values.get('rules') or {}
    source_item = rules.get('source_item')
    if not rules.get('derive_single') or source_item not in bank:
        return []
    excluded = set(rules.get('exclude') or [])
    return [o for o in _coded_options(bank[source_item]) if o.code not in excluded]


def _applicability(item: dict, bank: dict[str, dict]) -> list[Applicability]:
    """Fixed-question prerequisites, read from the instrument's own item rules.

    Only ``rules.source_item`` is a question dependency. Other rule keys
    (``category_domain_from``, ``product_reference_from``, ``governed_feature_bank``)
    describe value domains, not "ask this only if that was answered", so turning
    them into prerequisites would invent a routing rule the instrument never
    declared.
    """
    values = item.get('option_values') or {}
    if isinstance(values, str):
        import json
        values = json.loads(values)
    rules = values.get('rules') or {}
    source_item = rules.get('source_item')
    if not source_item or source_item not in bank:
        return []
    excluded = set(rules.get('exclude') or [])
    codes = [o.code for o in _coded_options(bank[source_item]) if o.code not in excluded]
    if not codes:
        # A prerequisite with no permitted trigger code cannot be expressed; the
        # item is then treated as unconditional rather than given a fabricated
        # trigger set.
        return []
    return [Applicability(question_ref=str(source_item), selected_codes=codes)]


def questions_from_bank(items: list[dict]) -> list[ExistingQuestion]:
    """The active fixed bank as V7 existing questions, with no rewriting.

    A composite/free-text item has no response options by design. It is carried
    as an open-ended existing question so its coverage is still evaluated; it is
    never given synthetic codes.
    """
    bank = {str(i['item_key']): i for i in items}
    questions: list[ExistingQuestion] = []
    for item in items:
        key = str(item['item_key'])
        options = _coded_options(item) or _derived_options(item, bank)
        source_ref = f'bank:{key}'
        questions.append(ExistingQuestion(
            question_id=key,
            stem=str(item['question_text']),
            options=options,
            open_ended=not options,
            min_selections=0 if not options else 1,
            max_selections=len(options) if len(options) > 1 else 1,
            applicability=_applicability(item, bank),
            measurement_requirements=[f'ITEM:{key}'],
            source_refs=[source_ref],
        ))
    return questions


def _stimuli(packet: dict) -> dict:
    sections = packet.get('sections') or {}
    return sections.get('questionnaire_stimuli') or {}


def _stimulus_ref(block: dict | None) -> str | None:
    """A stable, verifiable source reference for one stimulus block.

    The item key names *which* confirmed answer the value came from and the
    source hash names *which* answer revision. Both are needed: the key alone
    cannot detect a re-answered item.
    """
    if not isinstance(block, dict):
        return None
    ref = block.get('ref') or {}
    key = ref.get('item_key')
    sha = ref.get('source_hash')
    if not key or not sha:
        return None
    return f'bcb:{key}@{sha}'


def offer_from_packet(packet: dict) -> tuple[Offer, dict[str, str], list[Fact]]:
    """The confirmed exact offer, from the real BCB layout — not the demo schema.

    The restored reference engine emits ``details.{product,portion,price,fulfil,
    charges}``; the application's confirmed BCB stores the same facts under
    ``sections.questionnaire_stimuli``. This reads the application layout and
    refuses the demo packet, which is evidence only.

    ``total_price_details`` is the charges declaration. When it is null the
    charges term is genuinely absent, so the offer is *incomplete* and an
    exact-offer question must abstain rather than assert "no extra charges".
    """
    if (packet.get('schema') or '').startswith('SITEWISE-BCB-DEMO'):
        raise WorkflowHeld('QG_V7_DEMO_BCB_NOT_AUTHORITY')
    stimuli = _stimuli(packet)
    price = stimuli.get('price_offer') or {}
    products = stimuli.get('products') or {}
    services = stimuli.get('service_formats') or {}

    refs: dict[str, str] = {}
    facts: list[Fact] = []

    def take(term: str, value, block: dict) -> Fact | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        ref = _stimulus_ref(block)
        if ref is None:
            raise WorkflowHeld('QG_V7_OFFER_SOURCE_MISSING')
        refs[term] = ref
        fact = Fact(source_ref=ref, value=str(value))
        facts.append(fact)
        return fact

    product = None
    if str(price.get('decision') or '') == 'PRICED' and price.get('product_ref'):
        product = take('product', price.get('product_ref'), price)
    if product is None:
        named = [p.get('name') for p in (products.get('products') or []) if p.get('name')]
        if len(named) == 1:
            product = take('product', named[0], products)

    portion = take('portion', price.get('size_quantity'), price)
    price_fact = take('price', price.get('amount_myr'), price)
    service = None
    labels = services.get('labels') or []
    if labels:
        service = take('service', ', '.join(str(v) for v in labels), services)
    charges = None
    details = price.get('total_price_details')
    if isinstance(details, str) and details.strip():
        charges = take('charges', details, price)

    return Offer(product=product, portion=portion, price=price_fact,
                 service=service, charges=charges), refs, facts


def confirmed_facts(packet: dict, *, offer_refs: dict[str, str]) -> list[Fact]:
    """The confirmed BCB projection as cited facts.

    Only values that carry a resolvable source reference are included. A fact
    with no reference cannot be checked against the packet, and V7 requires every
    claim to name a permitted source.
    """
    facts: list[Fact] = []
    stimuli = _stimuli(packet)
    for key in ('products', 'price_offer', 'service_formats',
                'customer_segments', 'experience_features'):
        block = stimuli.get(key) or {}
        ref = _stimulus_ref(block)
        if ref is None:
            continue
        if key == 'products':
            names = [p.get('name') for p in (block.get('products') or []) if p.get('name')]
            if names:
                facts.append(Fact(source_ref=ref, value=', '.join(names)))
        elif key == 'price_offer':
            if block.get('amount_myr'):
                facts.append(Fact(source_ref=ref,
                                  value=f"{block.get('product_ref') or ''} {block.get('size_quantity') or ''} "
                                        f"RM{block.get('amount_myr')}".strip()))
        elif key == 'service_formats':
            labels = [str(v) for v in (block.get('labels') or [])]
            if labels:
                facts.append(Fact(source_ref=ref, value=', '.join(labels)))
        elif key == 'customer_segments':
            groups = [str(s.get('group')) for s in (block.get('segments') or []) if s.get('group')]
            if groups:
                facts.append(Fact(source_ref=ref, value=', '.join(groups)))
        elif key == 'experience_features':
            features = [str(v) for v in (block.get('features') or [])]
            if features:
                facts.append(Fact(source_ref=ref, value=', '.join(features)))

    description = ((packet.get('concept') or {}).get('content') or {}).get('description')
    if isinstance(description, str) and description.strip():
        facts.append(Fact(source_ref='bcb:concept', value=description.strip()))

    # Integration correction, 2026-12-01. The confirmed BCB projects the named
    # study area, the declared service model and the offered formats under
    # ``sections.business_description`` — with their own answer refs — while the
    # top-level ``geography`` key stays null. Reading only the concept and the
    # questionnaire stimuli told the model there was no named area, so every
    # location-dependent prerequisite looked unmet even though the answer was
    # confirmed. Each block is emitted with its own ref, so the fact is still
    # traceable to one answer revision.
    business = ((packet.get('sections') or {}).get('business_description') or {})
    for key, label in (('study_area', 'Study area'),
                       ('service_format', 'Planned service model'),
                       ('offered_service_formats', 'Offered service formats'),
                       ('customer_groups', 'Intended customer groups'),
                       ('concept_emphasis', 'Planned emphasis'),
                       ('business_stage', 'Business stage'),
                       ('customer_occasion', 'Intended occasion')):
        block = business.get(key)
        if not isinstance(block, dict):
            continue
        ref = _stimulus_ref(block)
        if ref is None:
            continue
        value = block.get('label')
        if not value:
            raw = block.get('value')
            if isinstance(raw, dict):
                value = (raw.get('jurisdiction') or raw.get('area_ref')
                         or ', '.join(str(v) for v in raw.values() if v))
            elif isinstance(raw, list):
                value = ', '.join(str(v) for v in raw)
            else:
                value = raw
        if value is None or str(value).strip() == '':
            continue
        facts.append(Fact(source_ref=ref, value=f'{label}: {value}'))

    seen: set[tuple[str, str]] = set()
    unique = []
    for fact in facts:
        key = (fact.source_ref, fact.value)
        if key not in seen:
            seen.add(key)
            unique.append(fact)
    return unique


def _readiness(packet: dict, offer: Offer) -> dict[str, bool]:
    """Which permanent objectives have their stimulus, from the BCB itself.

    Mirrors the restored reference engine's ``evaluate`` readiness rules, so the
    integration does not invent a second, disagreeing definition of "ready".
    """
    stimuli = _stimuli(packet)
    concept = (packet.get('concept') or {}).get('content') or {}
    has_concept = bool((concept.get('description') or '').strip())
    products = [p for p in ((stimuli.get('products') or {}).get('products') or []) if p.get('name')]
    services = ((stimuli.get('service_formats') or {}).get('value') or [])
    features = ((stimuli.get('experience_features') or {}).get('features') or [])
    return {
        'O01': has_concept,
        'O02': has_concept and bool(products),
        'O03': has_concept and not offer.missing(),
        'O04': has_concept and bool(services),
        'O05': has_concept and bool(features),
        'O06': has_concept,
    }


def _admissions(conn, *, assessment_id, confirmation_id, revision) -> dict[str, dict]:
    """Persisted authorizations for permanent objectives, keyed by V7 id."""
    rows = conn.execute(text("""
        SELECT admission_id, proposal_id, objective_id, decision,
               confirmation_id, confirmation_revision
          FROM public.m2_bdj_objective_admissions
         WHERE assessment_id = :a AND decision = 'WORTH_RESEARCHING'
    """), {'a': str(assessment_id)}).mappings().all()
    found: dict[str, dict] = {}
    for row in rows:
        raw = row['objective_id']
        if raw is None:
            continue
        key = PERMANENT_ALIAS.get(str(raw), str(raw))
        if key not in REQUIREMENTS:
            continue
        same_revision = (str(row['confirmation_id']) == str(confirmation_id)
                         and int(row['confirmation_revision']) == int(revision))
        # A later admission for the same objective replaces the earlier record
        # for eligibility, but the earlier one is not deleted or rewritten.
        if key not in found or same_revision:
            found[key] = {'admission_id': str(row['admission_id']),
                          'proposal_id': str(row['proposal_id']),
                          'same_revision': same_revision}
    return found


def _decisions(conn, *, assessment_id, confirmation_id, revision) -> list[dict]:
    rows = conn.execute(text("""
        SELECT p.proposal_id, p.confirmation_id, p.confirmation_revision,
               p.research_objective, p.problem, p.problem_type, p.review_state,
               d.decision_id, d.decision, d.decided_by, d.decided_at
          FROM public.m2_bdj_objective_proposals p
          LEFT JOIN LATERAL (
                SELECT decision_id, decision, decided_by, decided_at
                  FROM public.m2_bdj_objective_decisions
                 WHERE proposal_id = p.proposal_id
                 ORDER BY decided_at DESC
                 LIMIT 1) d ON TRUE
         WHERE p.assessment_id = :a
         ORDER BY p.created_at
    """), {'a': str(assessment_id)}).mappings().all()
    out = []
    for row in rows:
        out.append({
            'proposal_id': str(row['proposal_id']),
            'objective_text': str(row['research_objective'] or row['problem'] or ''),
            'decision': (str(row['decision']) if row['decision'] else 'PENDING'),
            'decision_id': (str(row['decision_id']) if row['decision_id'] else None),
            'review_state': str(row['review_state'] or 'CANDIDATE'),
            'same_revision': (str(row['confirmation_id']) == str(confirmation_id)
                              and int(row['confirmation_revision'] or 0) == int(revision)),
        })
    return out


def objectives_for(*, packet: dict, offer: Offer, admissions: dict[str, dict],
                   decisions: list[dict]) -> tuple[list[Objective], dict]:
    """Permanent objectives from the registry; additional ones only when bound.

    An approved proposal with no persisted ``AO0x`` identity is *not* silently
    given one. It is reported in ``additional_unmapped`` with its decision, so
    the reader sees an approval that exists and still cannot generate — which is
    the difference between "approved" and "authorized" that C02 is about.
    """
    ready = _readiness(packet, offer)
    out: list[Objective] = []
    for fixed in registry.OBJECTIVES:
        v7_id = PERMANENT_ALIAS[fixed.objective_id]
        out.append(Objective(
            objective_id=v7_id,
            name=fixed.name,
            construct=fixed.construct,
            version=registry.REGISTRY_VERSION,
            relevance='RELEVANT',
            justification_decision='PERMANENT',
            # Permanent scope comes from the registry, never a BDJ proposal
            # that happened to link to this id. Execution consent is separate.
            objective_authorized=True,
            separately_authorized=False,
            applicability_revalidated=True,
            measurement_ready=bool(ready[v7_id]),
            exact_offer_required=(v7_id == EXACT_OFFER_OBJECTIVE),
            measurement_requirements=list(REQUIREMENTS[v7_id]),
            source_refs=['registry:' + registry.REGISTRY_VERSION, 'bcb:concept'],
            bp_findings=[],
            decision_ref='registry:' + registry.REGISTRY_VERSION + ':' + v7_id,
        ))

    unmapped = []
    for row in decisions:
        if row['decision'] == 'PENDING':
            continue
        # A proposal may be bound twice: once to a permanent objective (the
        # legacy admission form) and once to an additional slot. The additional
        # binding is the one that makes the proposal a *new* objective, so it is
        # preferred; otherwise a permanent admission would shadow it and the
        # approved additional objective would silently disappear.
        candidates = [k for k, v in admissions.items()
                      if v['proposal_id'] == row['proposal_id']]
        target = next((k for k in candidates if k in ADDITIONAL_IDS), None)
        if target is None or target not in ADDITIONAL_IDS:
            unmapped.append({'proposal_id': row['proposal_id'],
                             'decision': row['decision'],
                             'reason': 'NO_PERSISTED_ADDITIONAL_OBJECTIVE_ID'})
            continue
        out.append(Objective(
            objective_id=target,
            name='Additional research objective',
            construct=row['objective_text'][:200] or 'Additional objective',
            version='stage3/' + (row['decision_id'] or 'pending'),
            relevance='RELEVANT',
            justification_decision=row['decision'],
            objective_authorized=bool(admissions[target]['same_revision']),
            separately_authorized=(target in {'AO04', 'AO05', 'AO06', 'AO07'}
                                   and bool(admissions[target]['same_revision'])),
            applicability_revalidated=bool(row['same_revision']),
            measurement_ready=False,
            exact_offer_required=False,
            measurement_requirements=['stated_response_to_additional_objective'],
            source_refs=['stage3:' + (row['decision_id'] or row['proposal_id'])],
            bp_findings=[],
            decision_ref=('decision:' + row['decision_id']) if row['decision_id'] else None,
        ))
    return out, {'additional_unmapped': unmapped}


def customer_bank_questions() -> tuple[list[ExistingQuestion], dict]:
    """The sealed customer candidate bank (Q01–Q13) as V7 existing questions.

    Integration correction, 2026-12-01: QG drafts *customer questionnaire*
    questions, so the bank it evaluates must be the sealed customer candidate
    contract, not the entrepreneur's M2V2 assessment instrument. Binding M2V2
    here made the model review entrepreneur intake items instead of the
    questionnaire it is supposed to extend.

    The sealed source declares response *codes* but no respondent-facing
    *labels*. A label is therefore set equal to its code and never invented:
    the item is being described, not rewritten, and any drafted question still
    has to supply its own wording.
    """
    import hashlib
    import json
    from pathlib import Path

    path = (Path(__file__).resolve().parents[1]
            / 'customer_contracts/reference/CUST_RECOVERY_20261027'
            / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
    raw = path.read_bytes()
    source = json.loads(raw)
    questions: list[ExistingQuestion] = []
    for item in source['items']:
        codes = [str(c) for c in item.get('codes') or []]
        exclusive = {str(c) for c in item.get('exclusive_codes') or []}
        options = [Option(code=code, label=code, exclusive=code in exclusive)
                   for code in codes]
        questions.append(ExistingQuestion(
            question_id=str(item['id']),
            stem=str(item['stem']),
            options=options,
            open_ended=not options,
            min_selections=0 if not options else 1,
            max_selections=(len(options) if item.get('max_selections') is None
                            else min(int(item['max_selections']), len(options)))
            if options else 1,
            applicability=[],
            measurement_requirements=[f"ITEM:{item['id']}:{item['construct']}"],
            source_refs=[f"bank:{item['id']}"],
        ))
    meta = {'version': source.get('spec_version'), 'items': len(questions),
            'sha256': hashlib.sha256(raw).hexdigest(),
            'source': str(path.name),
            'labels': 'CODE_AS_LABEL_SOURCE_DECLARES_CODES_ONLY'}
    return questions, meta


def data_conflicts(packet: dict, offer: Offer) -> list[dict]:
    """Confirmed-answer contradictions that block a measurement, named exactly.

    These are not validation failures — the answers are legitimately confirmed.
    They are contradictions *between* confirmed answers, so the correction is an
    owner re-confirmation in Stage 2, never an inference by QG. Reporting them
    here stops the previous behaviour where a contradiction surfaced only as a
    generic "stimulus missing" hold and the reader had to guess the cause.
    """
    business = ((packet.get('sections') or {}).get('business_description') or {})
    conflicts: list[dict] = []

    declared = (business.get('service_format') or {}).get('value')
    offered_block = business.get('offered_service_formats') or {}
    offered = offered_block.get('value') or []
    if isinstance(declared, str) and isinstance(offered, list) and offered:
        if declared not in offered:
            conflicts.append({
                'code': 'SERVICE_MODEL_NOT_OFFERED',
                'detail': (f'The declared primary service model is {declared} but the '
                           f'offered formats are {", ".join(map(str, offered))}; a '
                           f'respondent cannot be shown one stimulus.'),
                'source_refs': [r for r in (_stimulus_ref(business.get('service_format')),
                                            _stimulus_ref(offered_block)) if r],
                'requires': 'OWNER_RECONFIRM_STAGE2_SERVICE_FORMAT',
                'affected_objective_ids': ['O01', 'O03', 'O04'],
                'handling': 'Preserve both declarations. Hold only items requiring one resolved service model; other measurements may proceed.',
            })

    if offer.price is not None and offer.charges is None:
        conflicts.append({
            'code': 'CHARGES_NOT_DECLARED',
            'detail': ('A price is confirmed but the charges term is null. "No extra '
                       'charges" may not be inferred, so no exact-offer item can be drafted.'),
            'source_refs': [r for r in (offer.price.source_ref,) if r],
            'requires': 'OWNER_DECLARE_CHARGES_OR_ZERO',
            'affected_objective_ids': ['O03'],
            'handling': 'Hold exact-offer price items only. Never assume zero charges.',
        })

    if not (business.get('study_area') or {}):
        conflicts.append({
            'code': 'STUDY_AREA_NOT_CONFIRMED',
            'detail': 'No confirmed study area; location-dependent items cannot be shown.',
            'source_refs': ['bcb:concept'],
            'requires': 'OWNER_CONFIRM_M2V2_01',
            'affected_objective_ids': [],
            'handling': 'Do not draft location-dependent items; do not block location-independent measurements.',
        })

    return conflicts


def reuse_measurements(engine, *, actor_id, objectives, packet):
    """Reuse only production-approved, matching specifications; drafts remain legal.

    An objective code alone does not establish construct or population
    applicability. For an existing specification, its supplied stimuli must
    still match this BCB, including the declared respondent groups. No fuzzy
    mapping or synthetic approval is accepted.
    """
    from sitewise.project1.measurement_library import PostgresMeasurementStore, approval_state, spec_digest
    from sitewise.project1.measurement_stimulus import from_packet
    from sitewise.project1.qg_measurement_authority import measurement_requirements
    store = PostgresMeasurementStore(engine, actor_id)
    stimulus = from_packet(packet)
    segments = (_stimuli(packet).get('customer_segments') or {}).get('segments') or []
    population = {str(s.get('group')) for s in segments if s.get('group')}
    def normalize(value):
        import re
        return re.sub(r'[^a-z0-9]+', ' ', value.casefold()).strip()
    group_names = [str(s['group']) for s in segments if s.get('group')]
    named_populations = {normalize(', '.join(group_names)), normalize(' and '.join(group_names))}
    for objective in objectives:
        if objective.objective_id not in REQUIREMENTS or not objective.measurement_ready:
            continue
        legacy = 'O' + str(int(objective.objective_id[1:]))
        for spec in store.specs(legacy) + store.specs(objective.objective_id):
            state = approval_state(spec, store.decisions(*spec.key))
            supplied = spec.spec.get('stimulus_values_supplied') or {}
            population_matches = (set(spec.spec.get('population_codes') or []) == population
                                  or normalize(spec.population) in named_populations)
            if (not state['scientifically_approved']
                    or spec_digest(spec.spec) != spec.content_digest
                    or spec.construct != objective.construct_name
                    or spec.response_format not in {'SINGLE_CHOICE', 'MULTIPLE_CHOICE', 'ORDERED_SCALE'}
                    or spec.spec.get('construct') != spec.construct
                    or spec.spec.get('population') != spec.population
                    or not population or not population_matches
                    or any(k not in stimulus or k not in supplied or supplied[k] != stimulus[k]
                           for k in spec.allowed_parameter_names)):
                continue
            objective.approved_measurement = measurement_requirements(spec)
            objective.measurement_basis = 'APPROVED_SPECIFICATION'
            break


def build_input(engine, *, actor_id, assessment_id, policy: Policy | None = None,
                candidate_pool_cap: int = 20, respondent_exposure_cap: int = 20,
                bank: str = 'entrepreneur', requested_count: int | None = None,
                objective_ids: list[str] | None = None
                ) -> tuple[Input, dict]:
    """Assemble the V7 envelope from the real records, or refuse by name.

    ``bank`` selects which fixed bank the envelope evaluates:
    ``entrepreneur`` (the M2V2 intake instrument) or ``customer`` (the sealed
    Q01–Q13 candidate questionnaire). QG question generation must use
    ``customer``; the entrepreneur bank is only the assessment instrument the
    confirmed BCB was built from.
    """
    context = load_confirmed_context(engine, actor_id=actor_id,
                                     assessment_id=assessment_id)
    packet = context['packet']
    offer, offer_refs, offer_facts = offer_from_packet(packet)
    bank_meta = None
    if bank == 'customer':
        questions, bank_meta = customer_bank_questions()
    elif bank == 'entrepreneur':
        questions = questions_from_bank(context['items'])
    else:
        raise WorkflowHeld('QG_V7_UNKNOWN_BANK')
    if not questions:
        raise WorkflowHeld('QG_V7_NO_ACTIVE_BANK')

    with engine.connect() as conn:
        _bind(conn, actor_id)
        admissions = _admissions(conn, assessment_id=context['assessment_id'],
                                 confirmation_id=context['confirmation_id'],
                                 revision=context['revision'])
        decisions = _decisions(conn, assessment_id=context['assessment_id'],
                               confirmation_id=context['confirmation_id'],
                               revision=context['revision'])

    objectives, extra = objectives_for(packet=packet, offer=offer,
                                       admissions=admissions, decisions=decisions)
    reuse_measurements(engine, actor_id=actor_id, objectives=objectives, packet=packet)
    conflicts = data_conflicts(packet, offer)

    facts = confirmed_facts(packet, offer_refs=offer_refs)
    for fact in offer_facts:  # exact terms are facts too, once, with their refs
        if all((f.source_ref, f.value) != (fact.source_ref, fact.value) for f in facts):
            facts.append(fact)

    resolved_policy = policy or Policy(
        candidate_pool_cap=candidate_pool_cap,
        respondent_exposure_cap=respondent_exposure_cap,
        allowed_obligations=['OPTIONAL', 'CONDITIONAL_REQUIRED'],
        policy_ref='qg-v7/grounded-exploration/1',
        requested_count=requested_count,
        selected_objective_ids=list(objective_ids or []),
    )
    # The policy reference is itself a citable source: an obligation is only
    # permitted because a policy says so, and the validator requires every cited
    # ref to be permitted.
    permitted = sorted({q.source_refs[0] for q in questions}
                       | {f.source_ref for f in facts}
                       | {r for o in objectives for r in o.source_refs}
                       | {r for conflict in conflicts for r in conflict['source_refs']}
                       | {resolved_policy.policy_ref})

    binding = Binding(
        assessment_id=context['assessment_id'],
        confirmation_id=context['confirmation_id'],
        revision=context['revision'],
        bcb_fingerprint=context['context_packet_hash'],
        instrument_id=str(context['instrument']['id']),
        instrument_version=str(context['instrument']['version_tag']),
        bank_fingerprint=bank_digest(questions),
    )
    source = Input(
        contract_version='qg-v7-draft-02',
        binding=binding,
        confirmed_bcb=facts,
        offer=offer,
        objectives=objectives,
        existing_questions=questions,
        permitted_source_refs=permitted,
        policy=resolved_policy,
        business_conflicts=conflicts,
        business_uncertainties={
            'unknowns': packet.get('unknowns') or [],
            'confirmed_uncertainty': packet.get('confirmed_uncertainty'),
        },
    )
    provenance = {
        'input_version': INPUT_VERSION,
        'bank_kind': bank,
        'data_conflicts': conflicts,
        'requested_count': resolved_policy.requested_count,
        'selected_objective_ids': resolved_policy.selected_objective_ids,
        'bank_meta': bank_meta,
        'assessment_id': context['assessment_id'],
        'confirmation_id': context['confirmation_id'],
        'revision': context['revision'],
        'context_id': context['context_id'],
        'bcb_schema': context['bcb_schema'],
        'bcb_builder': context['bcb_builder'],
        'bcb_fingerprint': context['context_packet_hash'],
        'bank_instrument': context['instrument']['version_tag'],
        'bank_items': len(questions),
        'bank_open_ended': sum(1 for q in questions if q.open_ended),
        'offer_terms_present': [t for t in OFFER_TERMS if getattr(offer, t)],
        'offer_terms_missing': offer.missing(),
        'eligible_objectives': [o.objective_id for o in objectives if o.eligible()],
        'authorized_objectives': [o.objective_id for o in objectives
                                  if o.objective_authorized],
        'decisions_observed': len(decisions),
        'decisions_approved': sum(1 for d in decisions if d['decision'] == 'APPROVED'),
        'decisions_rejected': sum(1 for d in decisions if d['decision'] == 'REJECTED'),
        **extra,
    }
    return source, provenance


__all__ = ['ADDITIONAL_IDS', 'EXACT_OFFER_OBJECTIVE', 'INPUT_VERSION', 'OFFER_TERMS', 'data_conflicts',
           'PERMANENT_ALIAS', 'REQUIREMENTS', 'build_input', 'confirmed_facts',
           'load_confirmed_context', 'objectives_for', 'offer_from_packet',
           'questions_from_bank']
