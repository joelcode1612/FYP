"""Everything one research-objective card needs, projected from stored records.

Why this module exists
----------------------
``bdj-objective-proposal/1`` carries five content fields: the objective text, the
problem, the reason, the source references and the recommendation status. The
Stage 3 card has to show eleven. The other six are not missing data — they are
*stored somewhere else*, and the interface was asking the owner for them a second
time or omitting them:

* the objective identifier and its descriptive label come from the objective
  registry, through the policy binding the admission path already computes;
* the supporting declarations are cited by ``source_refs``, but only as item
  keys — the *declared value* lives in the confirmed business-context packet;
* the owner's recorded research intention is already confirmed in the M2
  instrument (``M2V2-09``, ``-10``, ``-11``, ``-18``). Nothing here asks for it
  again. It is read, and it is labelled as a declaration;
* the preliminary measurement approach, the expected evidence and the
  interpretation limitations are statements *about* the measurement, not
  measurements. They are reported as such.

What this module refuses to do
------------------------------
* It never presents a proposed measurement as an approved specification. The
  ``basis`` field says which one the caller is looking at, and it is computed
  from whether an approved specification exists — not from the caller's wish.
* It never invents a limitation, a population or an expected result. Where a
  record is absent the statement says so.
* It never treats the owner's declared hypothesis as the expected customer
  answer. ``owner_intention`` is returned separately from anything a respondent
  would see, and carries an explicit note saying what it is.
* It never presents assessment-level context as objective-specific evidence.
  Each intention item carries the ``scope`` its citation supports, and the
  card groups by that value rather than by proximity.

Read-only. Nothing here writes.
"""
from __future__ import annotations

from sqlalchemy import text

from sitewise.project1 import objective_registry

#: The declarations that together record what the owner wants to find out and
#: what they already believe. Read, never re-asked.
INTENTION_ITEMS: tuple[str, ...] = ('M2V2-09', 'M2V2-10', 'M2V2-11', 'M2V2-18',
                                    'M2V2-19')

#: Items whose answer is a single code, resolved against another item's options.
_DERIVED_SINGLE = {'M2V2-10': 'M2V2-09'}

PROPOSED = 'PROPOSED_NOT_APPROVED'
APPROVED = 'APPROVED_SPECIFICATION'

#: A specification row exists but has not been approved. ``m2_measurement_specs``
#: admits DRAFT and CANDIDATE_REVIEW alongside APPROVED, so "no approved
#: specification" is not the same as "no specification". Reporting both as
#: "Proposed, not approved" hid a real record: a drafted specification is a
#: thing a reviewer can open, and the card said nothing existed.
SPECIFICATION_AVAILABLE = 'SPECIFICATION_NOT_APPROVED'

#: The objective was refused for customer questionnaire research, so the
#: question "which measurement approach applies" has no subject. Distinct from
#: "not yet proposed", which is a suitable objective waiting for one.
NOT_APPLICABLE = 'NOT_APPLICABLE_CUSTOMER_RESEARCH'

#: No measurement approach has been proposed at all. Distinct from
#: ``PROPOSED`` on purpose: the card used to render both as "Proposed, not
#: approved", so an objective whose own statement said "the measurement
#: approach is still to be proposed" carried a badge claiming a proposal
#: existed. A badge is a claim about a record, so the record has to exist.
NOT_PROPOSED = 'NOT_YET_PROPOSED'

#: Whether one recorded declaration is cited by the proposal on the card.
#: ``OBJECTIVE_SPECIFIC`` means the proposal's own ``source_refs`` names the
#: item, which is a recorded relationship. ``ASSESSMENT_LEVEL`` means the item
#: exists for the assessment but nothing connects it to this objective. There is
#: no third "probably relevant" value on purpose: a relationship that cannot be
#: shown in the record cannot be shown on the page.
SCOPE_OBJECTIVE = 'OBJECTIVE_SPECIFIC'
SCOPE_ASSESSMENT = 'ASSESSMENT_LEVEL'

#: The limitation that holds for every closed-ended stated-preference question
#: this project can produce. It is not a guess: it is the distinction the
#: explanation prompt is required to preserve, stated once for the card.
_STATED_NOT_OBSERVED = (
    'Answers record what a respondent says at one point in time. They are not '
    'observed purchase behaviour and do not establish demand on their own.')


def _option_labels(conn, item_keys) -> dict[str, dict[str, str]]:
    """``{item_key: {code: label}}`` for the registered items asked about.

    Only used to render a stored code as the words the owner actually saw. A
    code with no registered label is returned as-is rather than dropped.
    """
    if not item_keys:
        return {}
    rows = conn.execute(text("""
        SELECT item_key, option_values
          FROM public.m2_item_versions
         WHERE item_key = ANY(:keys)
    """), {'keys': list(item_keys)}).mappings().all()
    labels: dict[str, dict[str, str]] = {}
    for row in rows:
        raw = row['option_values']
        options = raw.get('options') if isinstance(raw, dict) else None
        if not isinstance(options, list):
            continue
        mapping = {
            str(option['code']): str(option['label'])
            for option in options
            if isinstance(option, dict) and option.get('code') and option.get('label')
        }
        if mapping:
            labels[str(row['item_key'])] = mapping
    return labels


def _answers_by_key(packet: dict | None) -> dict[str, dict]:
    if not isinstance(packet, dict):
        return {}
    answers = packet.get('m2_answers')
    if not isinstance(answers, list):
        return {}
    return {
        row['item_key']: row
        for row in answers
        if isinstance(row, dict) and isinstance(row.get('item_key'), str)
    }


def _key_list(keys) -> str:
    """Item keys as a readable list: ``M2V2-18`` / ``M2V2-09 and M2V2-18``."""
    keys = list(keys)
    if not keys:
        return ''
    if len(keys) == 1:
        return keys[0]
    return ', '.join(keys[:-1]) + ' and ' + keys[-1]


def _code_entry(code, labels: dict[str, dict[str, str]], item_key: str):
    """One ``{code, label}`` pair, or ``None`` when no code was recorded."""
    if not isinstance(code, str) or not code.strip():
        return None
    catalogue = labels.get(item_key) or {}
    return {'code': code, 'label': catalogue.get(code, code.replace('_', ' ').title())}


_ENUM_TOKEN = __import__('re').compile(
    r'\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b'      # HYPOTHESIS_IDENTIFIED
    r'|\b[A-Z][A-Z0-9]{3,}\b')                 # PRICED, VISITORS

#: Tokens that are already the right thing to read and must not be title-cased.
#: Currency and unit abbreviations are the ones that would visibly corrupt a
#: price if they were lowercased, so they are listed rather than inferred.
_PROTECTED_TOKENS = frozenset({
    'RM', 'MYR', 'USD', 'SGD', 'EUR', 'GBP', 'IDR', 'THB',
    'GST', 'SST', 'VAT', 'POS', 'SKU', 'MOQ', 'HALAL', 'QR',
})


def _humanise_tokens(text: str) -> str:
    """``HYPOTHESIS_IDENTIFIED`` → ``Hypothesis identified``; ``PRICED`` → ``Priced``.

    Declarations store codes, and a code is the right thing to store. It is not
    the right thing to read, and printing one beside a plain-English value made
    the card look half-translated. The composite items carry a ``value_schema``
    whose ENUM fields have codes but no labels, so the code itself is the only
    record of what the owner chose — it still has to be rendered as words.

    Only all-caps tokens are touched, and currency and unit abbreviations are
    excluded, so ``RM 9.50``, ``12 oz`` and a product name are never altered.
    """
    def render(match) -> str:
        token = match.group(0)
        if token in _PROTECTED_TOKENS:
            return token
        words = token.lower().replace('_', ' ').strip()
        return words[:1].upper() + words[1:]

    return _ENUM_TOKEN.sub(render, text)


def _field_name(key) -> str:
    """``amount_myr`` → ``amount (MYR)``; ``size_quantity`` → ``size quantity``.

    Composite records name their currency in the field rather than in the value,
    and ``amount myr: 9.50`` reads as a typo. Only a trailing unit suffix is
    rewritten; every other field is just its words.
    """
    name = str(key).strip()
    for unit in ('myr', 'usd', 'sgd', 'eur', 'gbp'):
        if name.lower().endswith('_' + unit):
            return f'{name[:-len(unit) - 1].replace("_", " ")} ({unit.upper()})'
    return name.replace('_', ' ')


def _text_value(value) -> str:
    """A declaration's value as one readable line, without inventing structure.

    Lists of records are the common shape for the composite items (a product
    list, a segment list). Rendering those with ``str()`` printed Python dict
    syntax at the owner, so each record is flattened into its own ``key: value``
    run instead.
    """
    if isinstance(value, str):
        return _humanise_tokens(value.strip())
    if isinstance(value, list):
        rendered = []
        for item in value:
            if isinstance(item, dict):
                inner = ' · '.join(
                    f'{_field_name(k)}: {v}'
                    for k, v in item.items() if v not in (None, '', [], {}))
                if inner:
                    rendered.append(inner)
            elif str(item).strip():
                rendered.append(str(item))
        return _humanise_tokens('; '.join(rendered))
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            if item in (None, '', [], {}):
                continue
            if isinstance(item, list):
                rendered = '; '.join(
                    ' · '.join(f'{_field_name(k)}: {v}'
                               for k, v in entry.items() if v not in (None, '', [], {}))
                    if isinstance(entry, dict) else str(entry)
                    for entry in item)
            elif isinstance(item, dict):
                rendered = ', '.join(
                    f'{k}: {v}' for k, v in item.items() if v not in (None, '', [], {}))
            else:
                rendered = str(item)
            if rendered:
                parts.append(f'{_field_name(key)}: {rendered}')
        return _humanise_tokens(' · '.join(parts))
    return '' if value is None else _humanise_tokens(str(value))


def owner_intention(packet: dict | None,
                    labels: dict[str, dict[str, str]],
                    cited_item_keys=()) -> dict:
    """The owner's recorded research intention, read from the declarations.

    The brief's instruction is explicit: retrieve the existing records rather
    than asking again. These five items are the existing records. Every one of
    them is returned with the words the owner selected, and the hypothesis is
    kept as a *declared expectation* — it is never offered to the question
    generator as the answer it should expect.

    Scope is a property of the record, not of the reader's judgement
    ---------------------------------------------------------------
    All five items are answered once per assessment, so none of them is
    objective-specific by construction. What *can* be stated from the records is
    whether a given objective leans on one: ``source_refs`` on the proposal
    names the declarations it was derived from. An item named there is
    ``OBJECTIVE_SPECIFIC`` for that proposal; every other item is
    ``ASSESSMENT_LEVEL`` — recorded for the whole assessment and cited by
    nothing here.

    That distinction matters because a card that shows the assessment-level
    block without it reads as evidence. The foot-traffic objective in the live
    data cites no declaration at all (``source_refs`` is empty), yet the card
    printed the owner's coffee-price expectation directly beneath it. The
    expectation was real; its relationship to that objective was not.

    Only the citation is used. Nothing here guesses that a topic code "looks
    related" to an objective — a guess is not a source relationship, and it
    would be unfalsifiable on the page.
    """
    by_key = _answers_by_key(packet)
    present = [key for key in INTENTION_ITEMS if key in by_key]
    cited = frozenset(key for key in (cited_item_keys or ())
                      if key in INTENTION_ITEMS)

    def scope_of(key: str) -> str:
        return SCOPE_OBJECTIVE if key in cited else SCOPE_ASSESSMENT

    def answered(key: str):
        row = by_key.get(key)
        if not row or row.get('answer_state') != 'ANSWERED':
            return None
        return row.get('value')

    def entry_for(code, item_key: str, catalogue_key: str | None = None):
        entry = _code_entry(code, labels, catalogue_key or item_key)
        if entry is not None:
            entry['item_key'] = item_key
            entry['scope'] = scope_of(item_key)
        return entry

    topics_value = answered('M2V2-09')
    topics = []
    if isinstance(topics_value, list):
        for code in topics_value:
            entry = entry_for(code, 'M2V2-09')
            if entry is not None:
                topics.append(entry)

    focus_raw = answered('M2V2-10')
    # M2V2-10 is its own record that happens to draw its label from the
    # M2V2-09 catalogue (``_DERIVED_SINGLE``), so the two keys differ: the
    # label is resolved against M2V2-09, while the scope comes from whether
    # *M2V2-10 itself* was cited. Citing M2V2-10 does not make the whole topic
    # list objective-specific, and citing M2V2-09 does not make the single
    # primary topic objective-specific.
    focus = (entry_for(focus_raw, 'M2V2-10', _DERIVED_SINGLE['M2V2-10'])
             if isinstance(focus_raw, str) else None)

    position_raw = answered('M2V2-11')
    position = (entry_for(position_raw, 'M2V2-11')
                if isinstance(position_raw, str) else None)

    hypothesis_value = answered('M2V2-18')
    hypothesis = None
    hypothesis_status = None
    if isinstance(hypothesis_value, dict):
        hypothesis_status = hypothesis_value.get('hypothesis_status')
        if hypothesis_status == 'HYPOTHESIS_IDENTIFIED':
            raw = hypothesis_value.get('hypothesis_text')
            if isinstance(raw, str) and raw.strip():
                hypothesis = raw.strip()

    stage_value = answered('M2V2-19')
    stage = None
    if isinstance(stage_value, dict) and isinstance(stage_value.get('stage'), str):
        stage = entry_for(stage_value['stage'], 'M2V2-19')

    # The card renders these in order and groups by ``scope``. Building the rows
    # here keeps one answer to "what is this item" instead of a second copy of
    # the same judgement in the client.
    rows: list[dict] = []
    if focus is not None:
        rows.append({'label': 'Most important to investigate',
                     'value': focus['label'], 'scope': focus['scope'],
                     'item_key': 'M2V2-10', 'emphasis': False})
    if position is not None:
        rows.append({'label': 'Your position', 'value': position['label'],
                     'scope': position['scope'], 'item_key': 'M2V2-11',
                     'emphasis': False})
    if topics:
        rows.append({'label': 'Topics you want to investigate',
                     'value': ' · '.join(topic['label'] for topic in topics),
                     'scope': scope_of('M2V2-09'), 'item_key': 'M2V2-09',
                     'emphasis': False})
    if stage is not None:
        rows.append({'label': 'Business stage', 'value': stage['label'],
                     'scope': stage['scope'], 'item_key': 'M2V2-19',
                     'emphasis': False})
    if hypothesis is not None:
        rows.append({'label': 'Your recorded expectation', 'value': hypothesis,
                     'scope': scope_of('M2V2-18'), 'item_key': 'M2V2-18',
                     'emphasis': True})

    # A citation only counts as objective-specific *on the page* when it
    # produced a row. `present` includes items that were recorded and left
    # unanswered, and those render nothing: counting them set the scope to
    # OBJECTIVE_SPECIFIC while every row was assessment-level, so the card
    # printed the "Cited by this objective" heading over an empty group and told
    # the owner their citations were marked when none were.
    rendered = {row['item_key'] for row in rows}
    cited_present = [key for key in INTENTION_ITEMS
                     if key in cited and key in rendered]
    cited_unavailable = [key for key in INTENTION_ITEMS
                         if key in cited and key in present and key not in rendered]

    if not present:
        scope = 'NOT_RECORDED'
    elif cited_present:
        scope = 'OBJECTIVE_SPECIFIC'
    else:
        scope = 'ASSESSMENT_LEVEL_ONLY'

    if scope == 'OBJECTIVE_SPECIFIC':
        note = ('These are your own recorded declarations. The items this '
                'objective cites are marked as such; everything else was '
                'recorded once for the whole assessment and is background, not '
                'evidence for this objective. Your expectation is not a '
                'customer answer, and the question is not written to confirm it.')
    elif scope == 'ASSESSMENT_LEVEL_ONLY' and cited_unavailable:
        # The objective cites an intention item, but that item carries no value
        # to show (it was recorded and left unanswered). Saying "this objective
        # cites none of them" here would contradict the proposal's own
        # `source_refs`, so the citation is acknowledged and its emptiness
        # named instead.
        note = ('These are your own recorded declarations, recorded once for '
                'the whole assessment. This objective cites '
                f'{_key_list(cited_unavailable)}, but no value is recorded for '
                'it, so there is nothing to show. Everything listed here is '
                'background rather than evidence for this objective. Your '
                'expectation is not a customer answer, and the question is not '
                'written to confirm it.')
    elif scope == 'ASSESSMENT_LEVEL_ONLY':
        note = ('These are your own recorded declarations, recorded once for '
                'the whole assessment. This objective cites none of them, so '
                'they are background rather than evidence for it. Your '
                'expectation is not a customer answer, and the question is not '
                'written to confirm it.')
    else:
        note = ''

    return {
        'recorded': bool(present),
        'declaration_count': len(present),
        'scope': scope,
        'cited_items': cited_present,
        'cited_without_value': cited_unavailable,
        'assessment_level_items': [key for key in present if key not in cited],
        'investigation_topics': topics,
        'primary_topic': focus,
        'position': position,
        'hypothesis': hypothesis,
        'hypothesis_status': hypothesis_status,
        'hypothesis_scope': (scope_of('M2V2-18') if hypothesis is not None else None),
        'business_stage': stage,
        'rows': rows,
        # Rendered as a standing caption by the card. It is the sentence that
        # keeps a declared expectation from being read as the expected answer,
        # and the one that says whether the objective cites any of it.
        'note': note,
    }


def declarations(packet: dict | None, source_refs, labels,
                 questions: dict[str, str]) -> list[dict]:
    """The cited declarations, each with the value the owner actually gave."""
    by_key = _answers_by_key(packet)
    out: list[dict] = []
    seen: set[str] = set()
    for ref in source_refs or []:
        if not isinstance(ref, dict):
            continue
        item_key = ref.get('item_key')
        if not isinstance(item_key, str) or item_key in seen:
            continue
        seen.add(item_key)
        row = by_key.get(item_key) or {}
        out.append({
            'item_key': item_key,
            'question': questions.get(item_key, ''),
            'answer_state': row.get('answer_state'),
            'value_text': _text_value(row.get('value')) if row else '',
        })
    return out


def _questions(conn, item_keys) -> dict[str, str]:
    if not item_keys:
        return {}
    rows = conn.execute(text("""
        SELECT item_key, question_text
          FROM public.m2_item_versions
         WHERE item_key = ANY(:keys)
    """), {'keys': list(item_keys)}).mappings().all()
    return {str(row['item_key']): str(row['question_text'] or '') for row in rows}


#: Statuses on ``m2_measurement_specs`` that mean the specification was adopted
#: rather than merely drafted. Anything else is reported as not approved, which
#: is the conservative reading and the one the card is required to make.
_APPROVED_STATUSES = ('APPROVED', 'APPROVED_SPECIFICATION')

#: Human wording for the two non-approved states. The raw code stays in
#: ``specification_status`` for the audit trail; these are what a reader sees.
_SPECIFICATION_STATUS_TEXT = {
    'DRAFT': 'still a draft',
    'CANDIDATE_REVIEW': 'under review',
}


def measurement_specification(conn, objective_id: str, owner_id) -> dict | None:
    """The latest measurement specification for one objective, whatever its status.

    Read-only and owner-scoped by the connection's bound principal. Returns
    ``None`` when no row exists — the state of five of the six fixed objectives
    in the current database, and the one the card must state plainly rather
    than fill in. (``O1`` does have one row, ``P1-MEAS-O1-SIMQG``, status
    ``APPROVED``; it is simply bound to no current proposal.)

    Deliberately *not* filtered to approved rows. ``m2_measurement_specs``
    admits DRAFT and CANDIDATE_REVIEW, and a lookup that only looked for
    APPROVED could not tell "nobody has proposed a measurement" apart from
    "somebody has drafted one and it is not approved yet". Those are different
    answers to the owner's question, so one query returns the row and the
    caller reads its status.

    Note the schema's own limit: ``m2_measurement_specs_objective_id_check``
    constrains ``objective_id`` to ``O1``–``O6``, so a specification can only
    ever be registered against a fixed objective. An additional objective
    cannot acquire one without a schema change, which is why the card says its
    approach stays proposed rather than implying a row might appear.
    """
    if not objective_id:
        return None
    row = conn.execute(text("""
        SELECT measurement_id, measurement_version, construct, population,
               response_format, status
          FROM public.m2_measurement_specs
         WHERE objective_id = :o AND owner_user_id = :owner
         ORDER BY created_at DESC
         LIMIT 1
    """), {'o': objective_id, 'owner': str(owner_id)}).mappings().one_or_none()
    return dict(row) if row else None


def _measurement(registry_objective, specification: dict | None,
                 *, not_applicable: bool = False) -> dict:
    """The measurement *approach*, in one of five distinguishable states.

    The badge is a claim about a record, so each state names the record it
    rests on:

    * ``NOT_APPLICABLE`` — the policy refused the objective for customer
      research, so there is no approach to describe;
    * ``APPROVED`` — a specification row with an adopting status exists;
    * ``SPECIFICATION_AVAILABLE`` — a row exists and is not approved;
    * ``PROPOSED`` — no row, but the construct is fixed by the registry;
    * ``NOT_PROPOSED`` — no row and no construct.
    """
    if not_applicable:
        return {
            'basis': NOT_APPLICABLE,
            'approved_specification': False,
            'construct': None,
            'response_format': None,
            'specification_id': None,
            'specification_status': None,
            'statement': (
                'Research policy did not admit this objective for a customer '
                'questionnaire, so no measurement approach applies to it. This '
                'is not a missing specification.'),
        }

    if specification is not None:
        status = str(specification.get('status') or '')
        if status in _APPROVED_STATUSES:
            return {
                'basis': APPROVED,
                'approved_specification': True,
                'construct': specification.get('construct'),
                'response_format': specification.get('response_format'),
                'specification_id': specification.get('measurement_id'),
                'specification_status': status,
                'statement': (
                    'An approved measurement specification exists for this '
                    'objective, so the question is written against it.'),
            }
        return {
            'basis': SPECIFICATION_AVAILABLE,
            'approved_specification': False,
            'construct': specification.get('construct'),
            'response_format': specification.get('response_format'),
            'specification_id': specification.get('measurement_id'),
            'specification_status': status,
            'statement': (
                'A measurement specification exists for this objective but is '
                f'{_SPECIFICATION_STATUS_TEXT.get(status, "not approved")}. A '
                'question written now would rest on an unapproved specification '
                'and would be reviewed as one.'),
        }

    if registry_objective is not None:
        return {
            'basis': PROPOSED,
            'approved_specification': False,
            'construct': registry_objective.construct,
            'response_format': None,
            'specification_id': None,
            'specification_status': None,
            'statement': (
                'The construct this objective measures is fixed by the research '
                'registry. No measurement specification has been approved for '
                'it yet, so a question written now would rest on a proposed '
                'measurement and would be reviewed as one.'),
        }

    return {
        'basis': NOT_PROPOSED,
        'approved_specification': False,
        'construct': None,
        'response_format': None,
        'specification_id': None,
        'specification_status': None,
        'statement': (
            'This objective is not bound to a fixed research construct. '
            'Measurement specifications are registered against the six fixed '
            'objectives, so none applies here and the measurement approach is '
            'still to be proposed.'),
    }


def _expected_evidence(registry_objective, *, not_applicable: bool = False) -> dict:
    """What the proposed evidence would consist of, tied to the construct.

    A construct, a population, a collection method and a response format all
    have to exist before expected evidence can be described. Where the
    construct is absent the card says so rather than describing a plausible
    dataset — and where the policy refused the objective, no evidence is
    expected at all, which is a different statement from "not stated yet".
    """
    if not_applicable:
        return {
            'available': False,
            'statement': (
                'No customer-questionnaire evidence is expected for this '
                'objective, because the policy did not admit it for one.'),
        }
    if registry_objective is None:
        return {
            'available': False,
            'statement': (
                'No expected evidence can be stated until a measurement approach '
                'is proposed for this objective.'),
        }
    return {
        'available': True,
        'statement': (
            'One closed-ended answer per respondent about '
            f'{registry_objective.construct.lower()}, reported as a distribution '
            'across the predefined options.'),
    }


def _limitations(evidence_limitation, justification) -> dict:
    """The recorded interpretation limitation, flagged when it is not distinct.

    ``evidence_limitation`` and ``reason`` answer two different questions: what
    the proposed evidence can and cannot establish, versus why the research is
    worth conducting. The BDJ output for an exploratory objective can emit the
    same sentence for both, and nothing in the proposal contract forbids it.
    Repeating that sentence under both headings reads as two independent
    findings, so the duplication is detected here and reported as a fact rather
    than silently repaired — the recorded text is never rewritten or dropped.
    """
    recorded = None
    if isinstance(evidence_limitation, str) and evidence_limitation.strip():
        recorded = evidence_limitation.strip()

    def _norm(text):
        return ' '.join((text or '').split()).casefold().rstrip('.')

    duplicate = (recorded is not None and bool(justification)
                 and _norm(recorded) == _norm(justification))
    return {
        'recorded': recorded,
        'statement': recorded or _STATED_NOT_OBSERVED,
        'is_recorded': recorded is not None,
        'duplicates_justification': duplicate,
    }


def project(conn, row: dict, packet: dict | None,
            *, registry_objective_id: str | None,
            specification: dict | None = None,
            not_applicable: bool = False) -> dict:
    """The card projection for one proposal.

    ``registry_objective_id`` is supplied by the caller because it is a policy
    conclusion the admission path already reached; recomputing it here would
    create a second, competing answer to the same question.

    ``not_applicable`` likewise reports a conclusion the caller already has:
    the policy refused this objective for customer questionnaire research. It
    is passed in rather than re-derived, so the card cannot disagree with the
    admission decision about the same objective.
    """
    from sitewise.project1.qg_generation_eligibility import objective_identity

    identity, kind = objective_identity(row['proposal_id'], registry_objective_id)
    registry_objective = (objective_registry.get(registry_objective_id)
                          if registry_objective_id else None)

    source_refs = row.get('source_refs') or []
    cited = [ref.get('item_key') for ref in source_refs
             if isinstance(ref, dict) and isinstance(ref.get('item_key'), str)]
    item_keys = sorted(set(cited) | set(INTENTION_ITEMS))
    labels = _option_labels(conn, item_keys)
    questions = _questions(conn, item_keys)

    return {
        'objective': {
            'objective_id': identity,
            'objective_kind': kind,
            'descriptive_label': (registry_objective.name
                                  if registry_objective else None),
            'mandatory': registry_objective is not None,
        },
        'mandatory_objective': ({
            'objective_id': registry_objective.objective_id,
            'name': registry_objective.name,
            'construct': registry_objective.construct,
            'report_section': registry_objective.report_section,
            'registry_version': objective_registry.REGISTRY_VERSION,
        } if registry_objective else None),
        'declarations': declarations(packet, source_refs, labels, questions),
        'owner_intention': owner_intention(packet, labels, cited),
        'measurement': _measurement(registry_objective, specification,
                                    not_applicable=not_applicable),
        'expected_evidence': _expected_evidence(registry_objective,
                                                not_applicable=not_applicable),
        'limitations': _limitations(row.get('evidence_limitation'),
                                    row.get('reason')),
    }


__all__ = ['APPROVED', 'INTENTION_ITEMS', 'NOT_APPLICABLE', 'NOT_PROPOSED',
           'PROPOSED', 'SCOPE_ASSESSMENT', 'SCOPE_OBJECTIVE',
           'SPECIFICATION_AVAILABLE', 'declarations', 'measurement_specification',
           'owner_intention', 'project']
