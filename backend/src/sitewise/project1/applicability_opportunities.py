"""Derive applicability opportunities from the confirmed context.

The Automated Measurement Planner projects roles and applicability; by itself it
cannot *identify* that a measurement is only meaningful for part of the sample.
Without such identification every measurement defaults to
``INDEPENDENT``/``ALL_ELIGIBLE_RESPONDENTS``, and a conditional design can only
appear when a human writes the relationship down. That is the deficiency this
module removes.

What it does
------------
It reads the confirmed business context (declared service formats, occasion,
customer segments, products and features) and the planned measurement intents,
and emits the applicability opportunities that the context itself justifies:

* a *partition* dimension is one whose declared values divide respondents
  (the format a respondent would use, the occasion, the segment);
* an *attribute* measurement is one whose construct names a declared product or
  feature;
* when a partition dimension has two or more declared values, an attribute
  measurement about those attributes is only interpretable within a value of
  that dimension, so it is a conditional follow-up opportunity.

What it does not do
-------------------
It never decides. It emits a *candidate* with its rationale, which the existing
chain then handles unchanged: the QG contract asks for the measurement, the AR
contract proposes the concrete relationship against the actual confirmed pool,
the deterministic validators verify it, and the owner adopts it. No question id,
objective id, feature name or answer code is fixed here: every value comes from
the context packet and every code comes from the real option list later.

Generality is structural, not textual: nothing in this module names O04, O05,
``DINE_IN``, ``TAKEAWAY`` or "comfortable seating".
"""
from __future__ import annotations

import re

from sitewise.project1.contracts import digest

CONTRACT = 'sitewise-applicability-opportunities/1'

#: Dimensions whose declared values partition respondents. ``context_keys`` are
#: read from ``semantic_attributes``; ``concept_terms`` only recognise that an
#: intent is about the dimension, never what its values are.
PARTITION_DIMENSIONS = (
    ('SERVICE_FORMAT',
     ('service_fulfilment_formats',),
     ('service format', 'fulfilment format', 'service mode', 'format'),
     'A feature or product matters differently to a respondent who would use one '
     'format than to one who would use another, so its importance is only '
     'interpretable within the format the respondent would use.'),
    ('OCCASION',
     ('customer_occasion',),
     ('occasion', 'situation', 'visit purpose'),
     'Attribute importance depends on the occasion the respondent has in mind, so '
     'it is only interpretable within that occasion.'),
    ('SEGMENT',
     ('customer_segments',),
     ('customer group', 'segment', 'household'),
     'Attribute importance differs between customer groups, so a group-specific '
     'reading requires the group the respondent belongs to.'),
)

#: Dimensions that supply the attributes a measurement can be about.
ATTRIBUTE_DIMENSIONS = (
    ('FEATURE', ('customer_facing_features',)),
    ('PRODUCT', ('product_categories',)),
)

#: Words that identify a measurement as being *about* an attribute rather than
#: about the partition itself. They describe a measurement family, not any
#: assessment's content: no feature, product, objective or answer code appears.
ATTRIBUTE_CONCEPT_TERMS = ('feature', 'amenity')

_WORD = re.compile(r'[a-z0-9]+')


def _tokens(text) -> set[str]:
    return set(_WORD.findall(str(text or '').casefold()))


def _values(payload: dict, keys: tuple[str, ...]) -> list[str]:
    semantic = payload.get('semantic_attributes') or {}
    out: list[str] = []
    for key in keys:
        raw = semantic.get(key)
        if isinstance(raw, (list, tuple)):
            out.extend(str(v) for v in raw if str(v or '').strip())
        elif isinstance(raw, str) and raw.strip():
            out.append(raw)
    return list(dict.fromkeys(out))


def dimensions(payload: dict) -> dict[str, dict]:
    """Declared partition and attribute dimensions for one context packet."""
    declared: dict[str, dict] = {}
    for name, keys, terms, rationale in PARTITION_DIMENSIONS:
        values = _values(payload, keys)
        if values:
            declared[name] = {'kind': 'PARTITION', 'values': values,
                              'terms': terms, 'rationale': rationale}
    for name, keys in ATTRIBUTE_DIMENSIONS:
        values = _values(payload, keys)
        if values:
            declared[name] = {'kind': 'ATTRIBUTE', 'values': values}
    return declared


def _mentions(text: str, values) -> list[str]:
    tokens = _tokens(text)
    return [value for value in values if _tokens(value) and _tokens(value) <= tokens]


def _concept(text: str, terms) -> bool:
    folded = str(text or '').casefold()
    return any(term in folded for term in terms)


def derive(payload: dict, intents, *, objective_id: str,
           objective_definition: str = '', purpose: str = '') -> tuple[dict, ...]:
    """Applicability opportunities the confirmed context justifies.

    ``intents`` are the planned measurement intentions for this objective, each
    a mapping with at least ``intent_id``, ``construct`` and
    ``target_population``. An opportunity is emitted only when the context
    declares the dimension *and* the measurement is about a declared attribute;
    otherwise nothing is emitted, which keeps an undeclared design independent.

    The rule is deliberately narrow, because a forced dependency is as wrong as a
    missing one: only a *validation* measurement of a confirmed **feature** is
    scoped by a partition dimension. A product preference is not made
    conditional, because the product set does not change with the format a
    respondent uses, and an exploratory item is not scoped, because it
    deliberately offers hypothetical attributes to the whole sample.
    """
    if str(purpose or '').upper() != 'VALIDATION':
        return ()
    declared = dimensions(payload)
    partitions = {name: row for name, row in declared.items()
                  if row['kind'] == 'PARTITION' and len(row['values']) >= 2}
    features = declared.get('FEATURE')
    if not partitions or not features:
        return ()
    opportunities = []
    for intent in intents or ():
        if not isinstance(intent, dict):
            continue
        intent_id = str(intent.get('intent_id') or '').strip()
        construct = str(intent.get('construct') or '')
        population = str(intent.get('target_population') or '')
        if not intent_id or not construct:
            continue
        named = _mentions(construct, features['values'])
        about_feature = bool(named) or any(
            term in (construct + ' ' + objective_definition).casefold()
            for term in ATTRIBUTE_CONCEPT_TERMS)
        if not about_feature:
            # Not about a declared feature: no applicability question arises.
            continue
        for dimension, row in partitions.items():
            if _mentions(population, row['values']) or _concept(population, row['terms']):
                # Already scoped by the caller; do not invent a second scope.
                continue
            if _concept(construct, row['terms']):
                # This measurement *is* the partition measurement, so it cannot
                # be conditional on itself.
                continue
            attributes_named = sorted(named)
            opportunity = {
                'contract': CONTRACT,
                'follow_up_intent_id': intent_id,
                'objective_id': objective_id,
                'prerequisite_dimension': dimension,
                'trigger_values': list(row['values']),
                'intended_applicability': 'RESPONDENTS_CHOOSING_' + dimension,
                'intended_target_population': (
                    'Respondents who report any of the declared ' + dimension.casefold()
                    .replace('_', ' ') + ' values: ' + ', '.join(row['values']) + '.'),
                'relationship': ('ATTRIBUTE_IMPORTANCE_AFTER_' + dimension),
                'attributes_measured': attributes_named,
                'rationale': row['rationale'],
                'requires_owner_adoption': True,
                'source': 'AUTOMATED_MEASUREMENT_PLANNER',
            }
            opportunity['derived_fact_id'] = ('DERIVED_' + dimension + '_'
                                              + digest({'intent': intent_id,
                                                        'dimension': dimension})[:12].upper())
            opportunity['approval_ref'] = ('DERIVED_APPLICABILITY_OPPORTUNITY/'
                                           + digest(opportunity)[:24].upper())
            opportunities.append(opportunity)
    return tuple(opportunities)


def prerequisite_definitions(opportunities) -> list[dict]:
    """Project opportunities into the planner's prerequisite-definition shape.

    A dimension-scoped definition carries no question id: the concrete primary is
    resolved against the actual confirmed pool by the adaptive routing contract,
    never guessed here.
    """
    return [{
        'follow_up_intent_id': row['follow_up_intent_id'],
        'prerequisite_dimension': row['prerequisite_dimension'],
        'trigger_values': list(row['trigger_values']),
        'relationship': row['relationship'],
        'derived_fact_id': row['derived_fact_id'],
        'approval_ref': row['approval_ref'],
        'intended_applicability': row['intended_applicability'],
        'intended_target_population': row['intended_target_population'],
        'trigger_selector': 'TARGET_POPULATION_OPTION_MATCH',
        'nonresponse_rule': 'MISSING_REFUSAL_OR_CANNOT_JUDGE_IS_UNRESOLVED',
        'requires_owner_adoption': True,
        'source': row['source'],
    } for row in opportunities]


__all__ = ['ATTRIBUTE_DIMENSIONS', 'CONTRACT', 'PARTITION_DIMENSIONS', 'derive',
           'dimensions', 'prerequisite_definitions']
