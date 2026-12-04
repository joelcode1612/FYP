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

import json
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text

from sitewise.project1 import objective_registry as registry
from sitewise.project1.objective_identity import ADDITIONAL_IDS as CATALOGUE_ADDITIONAL_IDS
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.qg_v7 import (
    BACKLOG, Applicability, Binding, ExistingQuestion, Fact, Input, Objective,
    Offer, Option, Policy, bank_digest,
)

#: Version of this builder. A persisted V7 run names it, so a behavioural change
#: is a new version rather than a silent reinterpretation of old rows.
INPUT_VERSION = 'QG-V7-INPUT/1.2'

#: The M2 instrument declares objectives as ``O1``..``O6``; the V7 contract uses
#: ``O01``..``O06``. This is a *format* normalisation of one identity, not a
#: positional mapping between different objective systems.
PERMANENT_ALIAS = {f'O{i}': f'O{i:02}' for i in range(1, 7)}

#: Additional-objective slots the V7 contract recognises.
ADDITIONAL_IDS = frozenset(CATALOGUE_ADDITIONAL_IDS)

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

#: Version of the purpose-specific readiness policy. A verdict names the policy
#: it was computed under, so a later rule change cannot silently reinterpret an
#: earlier one. Adding a purpose is a new version, not an edit in place.
PURPOSE_READINESS_VERSION = 'qg-v7-purpose-readiness-1'

#: Requirements an EXPLORATION question may claim where the validation
#: construct needs stimulus the owner has not declared. They are separate
#: constructs, never substitutes: an exploration question cannot discharge the
#: exact-offer obligation, and its result is not stated acceptability or
#: willingness to pay. Only O03 has such a construct today.
EXPLORATION_REQUIREMENTS = {
    'O03': ('pricing_information_preferences',),
}

#: Restored-V3 charge-condition values that are **not** a declaration of the
#: charge term. "All charges included" is a declaration; "not decided" and
#: "additional charges not yet specified" leave the total price undetermined,
#: so the exact offer is incomplete and O03 validation must stay held. They are
#: still legitimate answers — an owner may genuinely not know yet — they simply
#: do not supply the stimulus a price-acceptability measurement needs.
UNDECIDED_CHARGES = frozenset({'not decided', 'additional charges not yet specified'})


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


#: The only BCB contract whose projection lives under ``restored_v3`` rather
#: than ``sections``. Its confirmation binding omits ``status`` and its
#: stimulus values are the engine's own ``measurement_readiness`` rows, so
#: every read below is contract-aware instead of assuming the v1 layout.
RESTORED_CONTEXT_VERSION = 'BCB-RESTORED-V3/1'


def _is_restored_v3(packet: dict) -> bool:
    return packet.get('context_version') == RESTORED_CONTEXT_VERSION


def _restored_answer_ref(packet: dict, key: str, value) -> str | None:
    """The source reference of the answer revision that produced ``value``.

    An item can carry several revisions. Matching on the value as well as the
    key is what keeps the citation pointing at the revision the frozen packet
    actually used — keying on the item alone would cite whichever revision the
    list happens to end on, which for an re-answered item is the older one.
    """
    for row in (packet.get('source_references') or {}).get('answer_revisions') or []:
        if row.get('item_key') != key:
            continue
        if str(row.get('value')) != str(value):
            continue
        revision = row.get('answer_revision_id')
        if revision:
            return f'bcb:{key}@{revision}'
    return None


def _restored_detail_ref(packet: dict, field: str, value) -> str | None:
    """Cite the exact V3_DETAILS answer revision, without flattening list values."""
    for row in (packet.get('source_references') or {}).get('answer_revisions') or []:
        if row.get('item_key')=='V3_DETAILS' and isinstance(row.get('value'),dict):
            if row['value'].get(field)==value and row.get('answer_revision_id'):
                return 'bcb:V3_DETAILS@'+str(row['answer_revision_id'])
    return None


def _restored_block_ref(packet: dict) -> str:
    digest = ((packet.get('source_references') or {}).get('snapshot_digest') or '')
    return f'bcb:restored_v3@{digest}'


def _restored_readiness(packet: dict, offer: Offer) -> dict[str, bool]:
    """Restored V3's own engine verdict, keyed by V7 objective id.

    The engine already evaluated these six rows against the confirmed answers;
    this reads them rather than re-deriving a second opinion. The exact-offer
    rule is additionally enforced here: an objective that requires the full
    five-term offer stays held while ``offer.missing()`` is non-empty, whatever
    the engine says.

    This is the **VALIDATION** verdict. Exploration readiness is separate, so an
    objective whose validation stimulus is absent can still have a construct
    that is legitimately available (see ``_restored_exploration_readiness``).
    """
    rows = packet.get('measurement_readiness') or []
    engine = {str(row.get('id')): bool(row.get('ready'))
              for row in rows if isinstance(row, dict) and row.get('id')}
    out: dict[str, bool] = {}
    for v7_id in set(PERMANENT_ALIAS.values()):
        ready = engine.get(v7_id, False)
        if v7_id == EXACT_OFFER_OBJECTIVE:
            ready = ready and not offer.missing()
        out[v7_id] = ready
    return out


def _restored_exploration_readiness(packet: dict, offer: Offer) -> dict[str, bool]:
    """Which objectives have an EXPLORATION construct, from the confirmed packet.

    Only O03 has one. Pricing exploration asks which price and mandatory-charge
    information a customer needs before judging value; it needs the confirmed
    concept, at least one declared product category and a purchasing context
    (the declared spending band, preparation or occasion). It deliberately does
    **not** need a price the owner has not declared — inventing one would
    manufacture the very stimulus the measurement is supposed to test.

    The exact offer is irrelevant here: a complete offer makes exploration
    available too, it does not remove it.
    """
    block = packet.get('restored_v3') or {}
    fixed = block.get('fixed') or {}
    details = block.get('details') or {}
    engine = {str(row.get('id')): bool(row.get('ready'))
              for row in (packet.get('measurement_readiness') or [])
              if isinstance(row, dict) and row.get('id')}
    products = [p for p in (details.get('products') or [])
                if str(p).strip().casefold() not in {'not decided', 'none planned'}]
    concept = engine.get('O01', False) or (
        bool(str(fixed.get('F2') or '').strip())
        and str(fixed.get('F2')).strip().casefold() not in {'not decided', 'undecided'})
    context = (bool(str(fixed.get('F4') or '').strip())
               or bool(fixed.get('F5'))
               or bool(fixed.get('A6'))
               or bool(str(details.get('occasion') or '').strip()))
    out = {v7_id: False for v7_id in set(PERMANENT_ALIAS.values())}
    # Existing legacy individual generation permits grounded exploration for
    # every permanent construct. Preserve its context needs, not an O03-only
    # historical whitelist. Exact-offer validation remains unchanged.
    for oid in ('O01','O02','O04','O05','O06'):
        out[oid]=bool(concept and (products if oid=='O02' else True))
    out[EXACT_OFFER_OBJECTIVE] = bool(concept and products and context)
    return out


def _exploration_readiness(packet: dict, offer: Offer) -> dict[str, bool]:
    """Purpose-specific EXPLORATION verdict, independent of the exact offer."""
    if _is_restored_v3(packet):
        return _restored_exploration_readiness(packet, offer)
    stimuli = _stimuli(packet)
    concept = (packet.get('concept') or {}).get('content') or {}
    has_concept = bool((concept.get('description') or '').strip())
    products = [p for p in ((stimuli.get('products') or {}).get('products') or [])
                if p.get('name')]
    out = {v7_id: False for v7_id in set(PERMANENT_ALIAS.values())}
    out[EXACT_OFFER_OBJECTIVE] = has_concept and bool(products)
    return out


def _restored_facts(packet: dict) -> list[Fact]:
    """The confirmed business inputs, each named to its own source.

    Every value is read from the packet the owner confirmed: the frozen
    answers (``restored_v3.fixed`` / ``restored_v3.adaptive``), the stimulus
    details (``restored_v3.details``), the confirmed property block, and the
    per-answer revision ids in ``source_references``. Nothing is invented and
    nothing is re-derived.
    """
    r = packet.get('restored_v3') or {}
    details = r.get('details') or {}
    fixed = r.get('fixed') or {}
    adaptive = r.get('adaptive') or {}
    prop = r.get('property') or {}
    block_ref = _restored_block_ref(packet)

    facts: list[Fact] = []

    def add(label: str, key: str | None, value, detail_field: str | None = None) -> None:
        # Match provenance before converting a list/dict into display text.
        ref=(_restored_detail_ref(packet,detail_field,value) if detail_field else
             _restored_answer_ref(packet,key,value) if key else None) or block_ref
        if isinstance(value, list):
            value = ', '.join(str(v) for v in value if v)
        if value is None or not str(value).strip():
            return
        facts.append(Fact(source_ref=ref, value=f'{label}: {str(value).strip()}'))

    location = ', '.join(str(x) for x in (
        prop.get('address'), prop.get('state')) if x)
    add('Confirmed business concept', 'F2', fixed.get('F2'))
    add('Selected property', None, prop.get('id'))
    add('Property listing title (not the business concept)', None, prop.get('title'))
    add('Confirmed location', None, location)
    add('Business stage', 'F1', fixed.get('F1'))
    add('Planned F&B type', 'F2', fixed.get('F2'))
    add('Target customers', 'F3', fixed.get('F3'))
    add('Price band per customer', 'F4', fixed.get('F4'))
    add('Preparations completed', 'F5', fixed.get('F5'))
    add('Planned product categories', None, details.get('products'),'products')
    add('Service fulfilment formats', None, details.get('services'),'services')
    add('Customer-facing features', None, details.get('features'),'features')
    add('Intended occasion', None, details.get('occasion'),'occasion')
    add('Expected customer travel mode (not service fulfilment)', 'A5', adaptive.get('A5'))
    add('Reported basis for spending range', 'A6', adaptive.get('A6'))

    seen: set[tuple[str, str]] = set()
    unique = []
    for fact in facts:
        key = (fact.source_ref, fact.value)
        if key not in seen:
            seen.add(key)
            unique.append(fact)
    return unique


def _restored_conflicts(packet: dict, details: dict) -> list[dict]:
    """Contradictions that genuinely apply to a restored-V3 packet.

    The v1-only conditions are absent here by contract: the study area is the
    confirmed property block, and the service model is ``details.services``.
    Inventing those refusals would block measurements the engine already
    cleared.
    """
    conflicts: list[dict] = []
    if details.get('exact') is True and not details.get('charges'):
        conflicts.append({
            'code': 'CHARGES_NOT_DECLARED',
            'detail': ('An exact offer was confirmed but no charges term was '
                       'recorded, so "no extra charges" may not be inferred.'),
            'source_refs': [_restored_block_ref(packet)],
            'requires': 'OWNER_DECLARE_CHARGES_OR_ZERO',
            'affected_objective_ids': ['O03'],
            'handling': 'Hold exact-offer price items only. Never assume zero charges.',
        })
    return conflicts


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
    if _is_restored_v3(packet):
        details=(packet.get('restored_v3') or {}).get('details') or {}
        refs={};exact_facts=[]
        def term(key):
            value=details.get(key)
            if details.get('exact') is not True or value in (None,'',[],{}):return None
            # An undecided charge condition is an honest answer, but it is not a
            # charge term: the total price is still open, so it cannot make an
            # exact offer complete. Only "All charges included" declares it.
            if key=='charges' and str(value).strip().casefold() in UNDECIDED_CHARGES:return None
            ref=_restored_detail_ref(packet,key,value) or _restored_block_ref(packet)
            refs[{'fulfil':'service'}.get(key,key)]=ref
            fact=Fact(source_ref=ref,value=str(value));exact_facts.append(fact);return fact
        return Offer(product=term('product'),portion=term('portion'),price=term('price'),
                     service=term('fulfil'),charges=term('charges')),refs,exact_facts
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


#: Form labels for the five exact-offer terms, in the order the engine requires.
#: These are presentation names only -- the engine still decides eligibility.
OFFER_FIELD_LABELS = {
    'product': 'Product name',
    'portion': 'Quantity / portion',
    'price': 'Total price (RM)',
    'service': 'Service format',
    'charges': 'Charge condition',
}


def exact_offer_gaps(packet: dict) -> list[str]:
    """Name the exact-offer fields the confirmed BCB still lacks.

    Reads the same packet the engine and QG V7 read, through the same
    ``offer_from_packet`` parser. It never supplies a value and never changes a
    verdict: an empty list means all five terms are present, a non-empty list is
    the exact set of fields an owner must declare in Stage 2.
    """
    offer, _, _ = offer_from_packet(packet)
    return [OFFER_FIELD_LABELS.get(key, key) for key in offer.missing()]


def exact_offer_hold_reason(packet: dict) -> str:
    """One actionable Stage 2 reason for an incomplete exact offer.

    Empty when the offer is complete. This is presentation text derived from
    the same parser as the readiness verdict; it never grants eligibility and
    never supplies a value.
    """
    gaps = exact_offer_gaps(packet)
    if not gaps:
        return ''
    return ('Exact offer incomplete: ' + ', '.join(gaps)
            + '. Declare these in Stage 2.')


def confirmed_facts(packet: dict, *, offer_refs: dict[str, str]) -> list[Fact]:
    """The confirmed BCB projection as cited facts.

    Only values that carry a resolvable source reference are included. A fact
    with no reference cannot be checked against the packet, and V7 requires every
    claim to name a permitted source.
    """
    if _is_restored_v3(packet):
        return _restored_facts(packet)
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

    CP-S4 development deferral: these factual readiness results remain unchanged
    for generation (particularly exact-offer O03). v7_question_selection retains
    them as advisories rather than confirmation vetoes. Readiness grants neither
    scientific acceptance nor publication authority.

    Mirrors the restored reference engine's ``evaluate`` readiness rules, so the
    integration does not invent a second, disagreeing definition of "ready".

    Restored V3 packets carry that verdict as ``measurement_readiness`` rows
    rather than the v1 ``sections`` layout, so the engine's own rows are used.
    """
    if _is_restored_v3(packet):
        return _restored_readiness(packet, offer)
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
               confirmation_id, confirmation_revision, policy_disposition
          FROM public.m2_bdj_objective_admissions
         WHERE assessment_id = :a
         ORDER BY created_at DESC
    """), {'a': str(assessment_id)}).mappings().all()
    found: dict[str, dict] = {}
    for row in rows:
        raw = row['objective_id']
        key = PERMANENT_ALIAS.get(str(raw), str(raw))
        same_revision = (str(row['confirmation_id']) == str(confirmation_id)
                         and int(row['confirmation_revision']) == int(revision))
        # A later admission for the same objective replaces the earlier record
        # for eligibility, but the earlier one is not deleted or rewritten.
        keys = [key] if key in REQUIREMENTS or key in ADDITIONAL_IDS else []
        for identity in keys:
            if identity in found:
                continue
            found[identity] = {'admission_id': str(row['admission_id']),
                          'proposal_id': str(row['proposal_id']),
                          'same_revision': same_revision,
                          'decision': str(row['decision']),
                          'bound_objective_id': str(raw) if raw else None,
                          'policy_disposition': row['policy_disposition']}
    return found


def _decisions(conn, *, assessment_id, confirmation_id, revision) -> list[dict]:
    rows = conn.execute(text("""
        SELECT p.proposal_id, p.confirmation_id, p.confirmation_revision,
               p.research_objective, p.problem, p.problem_type, p.review_state,
               d.decision_id, d.decision, d.decided_by, d.decided_at,
               d.context_packet_hash as decision_context_hash
          FROM public.m2_bdj_objective_proposals p
          LEFT JOIN LATERAL (
                SELECT decision_id, decision, decided_by, decided_at, context_packet_hash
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
            'decision_context_hash': row['decision_context_hash'],
            'review_state': str(row['review_state'] or 'CANDIDATE'),
            'same_revision': (str(row['confirmation_id']) == str(confirmation_id)
                              and int(row['confirmation_revision'] or 0) == int(revision)),
        })
    return out


#: The immutable owner-decision record the Restored V3 review writes. An
#: approved additional objective is authority for the confirmation, revision and
#: context it was taken against -- not for any later one.
JUSTIFICATION_TABLE = 'public.m2_restored_v3_justification_decisions'


def _current_justification_hashes(packet: dict) -> dict[str, str]:
    """The justification hash each current finding would be decided against.

    Rebuilt from the confirmed packet exactly as the review builds it: the
    finding, its catalogue definition and the engine's own readiness row. An
    approval is applicable to *this* declaration only when its recorded hash
    equals this value, so a changed finding, definition or verdict cannot inherit
    an old approval. Verified against a stored decision at revision 44: the
    reconstruction is byte-identical.
    """
    from sitewise.services.business_context_v1 import source_hash

    catalogue = _restored_catalogue()
    readiness = {str(row.get('id')): row
                 for row in (packet.get('measurement_readiness') or ())
                 if isinstance(row, dict) and row.get('id')}
    out: dict[str, str] = {}
    for finding in packet.get('deterministic_findings') or ():
        if not isinstance(finding, dict) or not finding.get('id'):
            continue
        objective_id = str(finding.get('map') or '')
        definition = catalogue.get(objective_id)
        if definition is None:
            continue
        merged = {**definition, **readiness.get(objective_id, {})}
        card = {**finding, 'objective_definition': merged,
                'reviewable': objective_id in {'AO01', 'AO02', 'AO03'}}
        out[str(finding['id'])] = source_hash(card)
    return out


def _restored_justifications(conn, *, assessment_id, packet) -> dict[str, dict]:
    """Approved additional-objective decisions still applicable to ``packet``.

    The decision is read from the assessment's whole history -- an approval taken
    at an earlier revision is exactly what must survive a re-confirmation -- and
    is then *revalidated* against the current declaration: the rules source, the
    catalogue version and the finding's justification hash must all be unchanged.
    An approval whose finding or evidence changed is not carried forward; the
    owner decides again. Nothing here writes or rewrites a decision row, so the
    original approval and its history are preserved.
    """
    from sitewise.services.restored_v3_review import CATALOGUE_VERSION, SOURCE_SHA

    current = _current_justification_hashes(packet)
    if not current:
        return {}
    rows = conn.execute(text(f"""
        SELECT DISTINCT ON (objective_id) decision_id, assessment_id, objective_id, finding_key,
               decision, assessment_revision, confirmation_id, context_packet_hash,
               objective_catalogue_version, justification_sha256,
               rules_source_sha256, decided_at
          FROM {JUSTIFICATION_TABLE}
         WHERE assessment_id = :a
         ORDER BY objective_id, decided_at DESC
    """), {'a': str(assessment_id)}).mappings().all()
    from sitewise.services.restored_objective_applicability import revalidate_ao03
    return applicable_restored_decisions(rows,packet,
        revalidate=lambda row:revalidate_ao03(conn,row,packet))


def applicable_restored_decisions(rows,packet,revalidate=None):
    from sitewise.services.restored_v3_review import CATALOGUE_VERSION,SOURCE_SHA
    current=_current_justification_hashes(packet)
    out: dict[str, dict] = {}
    for row in rows:
        if str(row['decision']) != 'APPROVED':
            continue
        if str(row['rules_source_sha256']) != str(SOURCE_SHA):
            continue
        if str(row['objective_catalogue_version']) != str(CATALOGUE_VERSION):
            continue
        if current.get(str(row['finding_key'])) != str(row['justification_sha256']):
            association=revalidate(row) if revalidate and row['objective_id']=='AO03' else None
            if not association or not association.get('applicable'):
                continue
        else:
            association={'policy':'UNCHANGED_JUSTIFICATION','applicable':True,
                'original_revision':row.get('assessment_revision'),
                'original_confirmation_id':str(row.get('confirmation_id'))}
        out[str(row['objective_id'])] = {**dict(row),'current_association':association}
    return out


@lru_cache(maxsize=1)
def _restored_catalogue() -> dict[str, dict]:
    """The restored objective catalogue, keyed by id (name/definition/boundary)."""
    path = Path(__file__).resolve().parents[1] / 'modules/decision_engine/domain/restored_v3_objectives.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    return {str(o['id']): o for o in data.get('objectives') or ()}


def _append_restored_additional(objectives: list[Objective], *, packet: dict,
                                justifications: dict[str, dict]
                                ) -> tuple[list[Objective], dict]:
    """Add approved additional objectives from the justification decisions.

    Readiness comes from the confirmed declaration's own engine verdict
    (``measurement_readiness``), never from the approval itself: approving an
    objective records that it is worth researching, not that its stimulus
    exists. A rejected objective never reaches here, and an approved one whose
    engine verdict is not ready stays visible with the engine's own status as
    its blocking reason.
    """
    from sitewise.services.restored_v3_explanation import PLAIN_OBJECTIVES

    readiness = {str(row.get('id')): row
                 for row in (packet.get('measurement_readiness') or ())
                 if isinstance(row, dict) and row.get('id')}
    catalogue = _restored_catalogue()
    present = {o.objective_id for o in objectives}
    added: list[Objective] = []
    hold_details: dict[str, str] = {}
    for objective_id, row in sorted(justifications.items()):
        if objective_id in present or objective_id not in ADDITIONAL_IDS:
            continue
        definition = catalogue.get(objective_id) or {}
        plain = PLAIN_OBJECTIVES.get(objective_id)
        engine = readiness.get(objective_id) or {}
        relevant = engine.get('relevant') is not False
        ready = bool(engine.get('ready'))
        name = str(definition.get('name') or (plain[0] if plain else objective_id))
        construct = str(definition.get('definition') or (plain[1] if plain else None) or name)
        detail = ' — '.join(str(x) for x in (engine.get('status'), engine.get('reason')) if x)
        if not ready or not relevant:
            hold_details[objective_id] = detail or (
                'the confirmed declaration does not make this objective measurable')
        added.append(Objective(
            objective_id=objective_id,
            name=name,
            construct=construct,
            version='restored-v3/' + str(row['decision_id']),
            relevance='RELEVANT' if relevant else 'NOT_RELEVANT',
            justification_decision='APPROVED',
            objective_authorized=True,
            separately_authorized=True,  # This persisted approval names this additional objective.
            applicability_revalidated=True,
            measurement_ready=ready,
            exact_offer_required=False,
            measurement_requirements=['stated_response_to_additional_objective'],
            source_refs=['decision:' + str(row['decision_id']),
                         'registry:' + str(row.get('objective_catalogue_version') or 'restored-v3')],
            bp_findings=[str(row['finding_key'])] if row.get('finding_key') else [],
            decision_ref='decision:' + str(row['decision_id']),
            authorization_provenance=row.get('current_association') or {},
        ))
    from sitewise.project1.additional_measurement_intents import coverage
    for objective in added:
        intents = coverage(objective, packet)
        if intents:
            objective.measurement_ready = any(i['ready'] and i['purpose']=='VALIDATION' for i in intents)
            objective.exploration_ready = any(i['ready'] and i['purpose']=='EXPLORATION' for i in intents)
            objective.exploration_requirements = [i['intent_id'] for i in intents if i['purpose']=='EXPLORATION']
    return objectives + added, hold_details


def objectives_for(*, packet: dict, offer: Offer, admissions: dict[str, dict],
                   decisions: list[dict]) -> tuple[list[Objective], dict]:
    """Registry objectives plus explicitly catalogue-bound approved admissions.

    A proposal remains provenance. No AO identity is inferred from a legacy
    permanent-objective link, free text, or the order proposals were generated.
    """
    from sitewise.services.objective_resolution import _QUESTIONNAIRE_DISPOSITIONS
    ready = _readiness(packet, offer)
    explore = _exploration_readiness(packet, offer)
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
            exploration_ready=bool(explore.get(v7_id, False)),
            exact_offer_required=(v7_id == EXACT_OFFER_OBJECTIVE),
            exploration_requirements=list(EXPLORATION_REQUIREMENTS.get(v7_id, ())),
            measurement_requirements=list(REQUIREMENTS[v7_id]),
            source_refs=['registry:' + registry.REGISTRY_VERSION, 'bcb:concept'],
            bp_findings=[],
            decision_ref='registry:' + registry.REGISTRY_VERSION + ':' + v7_id,
        ))

    unmapped = []
    for row in decisions:
        if row['decision'] != 'APPROVED':
            continue
        # A proposal may be bound twice: once to a permanent objective (the
        # legacy admission form) and once to an additional slot. The additional
        # binding is the one that makes the proposal a *new* objective, so it is
        # preferred; otherwise a permanent admission would shadow it and the
        # approved additional objective would silently disappear.
        candidates = [k for k, v in admissions.items()
                      if v['proposal_id'] == row['proposal_id']]
        target = next((k for k in candidates if k in ADDITIONAL_IDS), None)
        if target is None:
            unmapped.append({'proposal_id': row['proposal_id'],
                             'decision': row['decision'],
                             'reason': 'NO_AUTHORITATIVE_CATALOGUE_MAPPING'})
            continue
        definition=_restored_catalogue()[target]
        out.append(Objective(
            objective_id=target,
            name=str(definition['name']),
            construct=str(definition['definition']),
            version='stage3/' + (row['decision_id'] or 'pending'),
            relevance='RELEVANT',
            justification_decision=row['decision'],
            objective_authorized=(bool(admissions[target]['same_revision'])
                and admissions[target].get('decision') == 'WORTH_RESEARCHING'),
            separately_authorized=(target in {'AO04', 'AO05', 'AO06', 'AO07'}
                                   and bool(admissions[target]['same_revision'])),
            applicability_revalidated=bool(row['same_revision']),
            measurement_ready=(bool(row['objective_text'])
                and admissions[target].get('decision') == 'WORTH_RESEARCHING'
                and bool(admissions[target].get('bound_objective_id'))
                and admissions[target].get('policy_disposition') in
                    _QUESTIONNAIRE_DISPOSITIONS),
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

    Restored V3 packets are evaluated against their own contract: the study
    area is the confirmed property block and the service model is
    ``details.services``, so the v1-only refusals are not fabricated for them.
    """
    if _is_restored_v3(packet):
        return _restored_conflicts(packet, ((packet.get('restored_v3') or {}).get('details') or {}))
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
    if _is_restored_v3(packet):
        # The restored contract stores the declared customer group as the F3
        # answer rather than a segments block.
        group = (packet.get('restored_v3') or {}).get('fixed', {}).get('F3')
        segments = [{'group': group}] if group else []
    else:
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
        # The deterministic contract records additional objectives in its own
        # immutable justification decisions. A BDJ proposal/admission cannot
        # exist for it, so reading only the BDJ tables hid every approved
        # additional objective from Stage 4.
        justifications = ({}
            if not _is_restored_v3(packet) else
            _restored_justifications(conn, assessment_id=context['assessment_id'],
                                     packet=packet))

    objectives, extra = objectives_for(packet=packet, offer=offer,
                                       admissions=admissions, decisions=decisions)
    restored_holds: dict[str, str] = {}
    if _is_restored_v3(packet):
        # A permanent objective can be held too. Name the exact Stage 2 fields
        # here so the canonical objective endpoint gives Stage 4 the same
        # actionable reason the coverage rail derives from the engine verdict.
        o03 = next((o for o in objectives
                    if o.objective_id == EXACT_OFFER_OBJECTIVE), None)
        if o03 is not None and not o03.measurement_ready:
            gap_reason = exact_offer_hold_reason(packet)
            if gap_reason:
                engine_row = next((row for row in
                                   (packet.get('measurement_readiness') or ())
                                   if isinstance(row, dict)
                                   and str(row.get('id')) == EXACT_OFFER_OBJECTIVE), {})
                engine_detail = ' — '.join(
                    str(engine_row[key]) for key in ('status', 'reason')
                    if engine_row.get(key))
                restored_holds.setdefault(
                    EXACT_OFFER_OBJECTIVE,
                    f'{engine_detail}: {gap_reason}' if engine_detail else gap_reason)
    if justifications:
        additional, additional_holds = _append_restored_additional(
            objectives, packet=packet, justifications=justifications)
        objectives = additional
        restored_holds.update(additional_holds)
        extra['restored_justifications'] = len(justifications)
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
        # The server's own words for an approved-but-ineligible objective, so a
        # held additional objective names its gate instead of a generic reason.
        'objective_hold_details': restored_holds,
        # The decision each approved additional objective rests on, so the
        # authority resolver never has to re-derive it.
        'restored_decisions': {oid: str(row['decision_id'])
                               for oid, row in (justifications or {}).items()},
        **extra,
    }
    return source, provenance


__all__ = ['ADDITIONAL_IDS', 'EXACT_OFFER_OBJECTIVE', 'INPUT_VERSION', 'OFFER_TERMS', 'data_conflicts',
           'PERMANENT_ALIAS', 'REQUIREMENTS', 'build_input', 'confirmed_facts',
           'exact_offer_gaps', 'exact_offer_hold_reason',
           'load_confirmed_context', 'objectives_for', 'offer_from_packet',
           'questions_from_bank']
