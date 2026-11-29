"""Reconstruct the M2 V2 provider packet for the BDJ arms.

Why this file exists
--------------------
``m2v2_projection.build_packet`` needs database rows: an instrument row with a
``schema_digest``, item rows with database ids, and answer rows with real
revision counters. None of those exist offline, so the supplied package could
not produce a provider packet at all.

This module re-implements the *serialization*, not the business rules. Every
field it emits is copied from ``build_packet``'s output shape (see the
``declarations.append({...})`` literal and the ``packet = {...}`` literal in
``m2v2_projection.py``), and the two value-derived fields -- ``answer_display``
and ``response_meanings`` -- are produced by calling the production functions
themselves. The instrument's question text, option codes, labels and value
schemas come from the registered definition file, not from this module.

What is synthetic: the entrepreneur's answers, the assessment id, the item
version ids and the instrument digest. What is authoritative: the item set, the
question wording, the option vocabulary, the meaning resolution and the
fingerprint algorithm.

The packet therefore claims ``SYNTHETIC_EQUIVALENT`` in its provenance block and
``facts_independently_verified: False``, exactly as a real packet does. It must
never be described as an application-generated packet.
"""
from __future__ import annotations

import json
import pathlib
from uuid import UUID

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFINITION = (ROOT / 'backend' / 'src' / 'sitewise' / 'instruments'
              / 'm2v2_20261122' / 'definition.json')

SCHEMA_VERSION = 'project1-m2v2-projection/1-candidate'
INSTRUMENT_VERSION = 'M2V2-20261122-1'
NOT_ANSWERED = 'NOT_ANSWERED'

#: Every packet this module builds carries this marker, so no reader can mistake
#: it for a projection of a real assessment.
PROVENANCE = 'SYNTHETIC_EQUIVALENT'


def _definition() -> dict:
    return json.loads(DEFINITION.read_text(encoding='utf-8'))


def items() -> list[dict]:
    """The nineteen registered item definitions, in registered order."""
    payload = _definition()
    rows = payload['items']
    for index, row in enumerate(rows):
        row = dict(row)
        row['sort_order'] = index
        row['lifecycle'] = 'ACTIVE'
        rows[index] = row
    return rows


def items_by_key() -> dict[str, dict]:
    return {row['item_key']: row for row in items()}


def _uuid(seed: str) -> str:
    """Deterministic uuid-shaped identifier, so a packet is reproducible."""
    import hashlib
    h = hashlib.sha256(seed.encode()).hexdigest()
    return f'{h[0:8]}-{h[8:12]}-4{h[13:16]}-8{h[17:20]}-{h[20:32]}'


def build(*, answers: dict, seed: str = 'role-eval', revision: int = 7,
          confirmed: bool = True) -> dict:
    """Build the packet ``build_packet`` would emit for these answers.

    ``answers`` maps ``item_key`` to a stored value. A key mapped to ``None`` is
    emitted as ``NOT_ANSWERED``, which is how the projection represents an item
    the entrepreneur left blank -- and, per ``verify_m2v2_projection``, an
    unanswered row may carry no value at all.
    """
    from sitewise.modules.decision_engine.domain.m2_rules import validate_m2_answer
    from sitewise.project1.contracts import digest
    from sitewise.project1.m2v2_projection import _display, response_meanings

    from sitewise.modules.decision_engine.domain.geo_catalogue import (
        m2_geography_catalogue)

    by_key = items_by_key()
    rows = list(by_key.values())
    # ``resolve_m2_items`` attaches the served catalogue to a GEO item at read
    # time; without it ``validate_m2_answer`` refuses any area reference, which
    # is correct -- an area must come from a verified catalogue, never a guess.
    geography = m2_geography_catalogue()
    for item in rows:
        if item['answer_kind'] == 'GEO':
            item['effective_geography'] = geography
    # ``resolve_m2_items`` also derives ``effective_options``: a conditional item
    # (M2V2-05, M2V2-10) registers no options of its own and inherits them from
    # its source item. Without this the validator rejects a legitimate answer
    # because it has no vocabulary to compare against.
    for item in sorted(rows, key=lambda i: (i['sort_order'], i['item_key'])):
        if item.get('effective_options'):
            continue
        block = item.get('option_values') or {}
        registered = [str(o['code']) for o in (block.get('options') or [])
                      if isinstance(o, dict) and o.get('code')]
        if registered:
            item['effective_options'] = registered
            continue
        rules = block.get('rules') or {}
        source = by_key.get(str(rules.get('source_item')))
        if source is None:
            continue
        excluded = {str(code) for code in (rules.get('exclude') or [])}
        inherited = [code for code in (source.get('effective_options') or [])
                     if code not in excluded]
        if rules.get('allow_undecided') and 'UNDECIDED' not in inherited:
            inherited.append('UNDECIDED')
        item['effective_options'] = inherited
    declarations = []
    for item in sorted(rows, key=lambda i: (i['sort_order'], i['item_key'])):
        key = item['item_key']
        if key not in answers:
            raise KeyError(f'no answer supplied for {key}; the packet must be complete')
        value = answers[key]
        meanings = response_meanings(item, by_key)
        if value is None:
            state, value = NOT_ANSWERED, None
            answer_revision_id = None
            answer_revision = None
        else:
            state = 'ANSWERED'
            answer_revision_id = _uuid(f'{key}:rev:{seed}')
            answer_revision = revision
            validate_m2_answer(item, state, value)
        declarations.append({
            'item_key': key,
            'question': item['question_text'],
            'item_version_id': _uuid(f'{key}:ver:{seed}'),
            'definition_digest': digest({k: str(v) for k, v in item.items()}),
            'answer_revision_id': answer_revision_id,
            'answer_revision': answer_revision,
            'answer_state': state,
            'value': value,
            'answer_display': _display(item, state, value, meanings),
            'answer_kind': item['answer_kind'],
            'requiredness': item['requiredness'],
            'response_meanings': meanings,
            'trust_class': 'ENTREPRENEUR_DECLARED',
        })

    answered = sum(1 for d in declarations if d['answer_state'] != NOT_ANSWERED)
    packet = {
        'schema_version': SCHEMA_VERSION,
        'assessment_id': str(UUID(_uuid(f'assessment:{seed}'))),
        'assessment_revision': revision,
        'instrument_id': str(UUID(_uuid('instrument:m2v2'))),
        'instrument_version': INSTRUMENT_VERSION,
        'instrument_digest': digest(_definition()),
        'instrument_authorization': {
            'state': 'SYNTHETIC_SCOPE',
            'usable': True,
            'basis': 'SYNTHETIC_SCOPE',
        },
        'declarations': declarations,
        'declaration_count': len(declarations),
        'answered_count': answered,
        'unanswered_count': len(declarations) - answered,
        'governance_items': [],
        'excluded_items': {},
        'confirmed': confirmed,
        'facts_independently_verified': False,
        'evidence_boundary': (
            'Entrepreneur declarations only. No demand, willingness to pay, '
            'profitability, market size or viability is established by this '
            'source.'),
        # Not part of the production envelope. It is added so the provenance of
        # this packet travels with it rather than only in the report.
        'harness_provenance': PROVENANCE,
    }
    return {**packet, 'source_fingerprint': digest(packet)}


def verify(packet: dict) -> None:
    """Run the production verifier against this packet.

    Raises the same ``ConflictError`` production would raise, so a malformed
    fixture cannot reach the provider wearing a valid-looking fingerprint.
    """
    from sitewise.project1.m2v2_projection import verify_m2v2_projection
    verify_m2v2_projection(packet)
