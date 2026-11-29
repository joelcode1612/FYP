"""Scope of the owner's research intention on an objective card.

The five intention items are answered once per assessment, so none of them is
objective-specific by construction. What the records *can* say is whether a
proposal leans on one: ``source_refs`` names the declarations the objective was
derived from.

The live record that motivated this: the foot-traffic objective
(``3bb74170``) has an empty ``source_refs`` and the card still printed the
owner's coffee-price expectation directly beneath it. The expectation was real;
the relationship was supplied by adjacency. These tests pin the distinction to
the citation rather than to proximity.

Pure unit tests: no database, no session, no network.
"""
from __future__ import annotations

from sitewise.project1 import objective_review as review

#: The option catalogue for the items under test. ``M2V2-10`` is absent on
#: purpose: it has no catalogue of its own and derives its codes from
#: ``M2V2-09`` (``review._DERIVED_SINGLE``).
LABELS = {
    'M2V2-09': {
        'PRICE_ACCEPTABILITY': 'Acceptability of a specific product price',
        'SEGMENT_INTEREST': 'Interest among my intended customer group',
    },
    'M2V2-11': {
        'PREFERRED_CHOICE_OPEN': 'I have a preferred choice but want customer feedback',
    },
    'M2V2-19': {
        'CONCEPT_TESTING': 'Concept testing',
    },
}


def _packet(*, with_hypothesis: bool = True) -> dict:
    answers = [
        {'item_key': 'M2V2-09', 'answer_state': 'ANSWERED',
         'value': ['PRICE_ACCEPTABILITY', 'SEGMENT_INTEREST']},
        {'item_key': 'M2V2-10', 'answer_state': 'ANSWERED',
         'value': 'PRICE_ACCEPTABILITY'},
        {'item_key': 'M2V2-11', 'answer_state': 'ANSWERED',
         'value': 'PREFERRED_CHOICE_OPEN'},
        {'item_key': 'M2V2-19', 'answer_state': 'ANSWERED',
         'value': {'stage': 'CONCEPT_TESTING'}},
    ]
    if with_hypothesis:
        answers.append({
            'item_key': 'M2V2-18',
            'answer_state': 'ANSWERED',
            'value': {
                'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                'hypothesis_text': 'Office workers will pay RM9.50 for 12 oz.',
            },
        })
    return {'m2_answers': answers}


def _scopes(out: dict) -> dict[str, str]:
    return {row['item_key']: row['scope'] for row in out['rows']}


class TestNoCitation:
    """A proposal that cites nothing must not borrow the assessment's context."""

    def test_every_line_is_assessment_level(self):
        out = review.owner_intention(_packet(), LABELS, [])

        assert out['scope'] == 'ASSESSMENT_LEVEL_ONLY'
        assert out['cited_items'] == []
        assert out['rows'], 'the record is still shown'
        assert {row['scope'] for row in out['rows']} == {review.SCOPE_ASSESSMENT}

    def test_the_caption_says_the_objective_cites_none_of_it(self):
        out = review.owner_intention(_packet(), LABELS, [])
        assert 'cites none of them' in out['note']
        assert 'background rather than evidence' in out['note']

    def test_a_reference_to_a_non_intention_item_is_not_a_citation_of_intention(self):
        # ``M2V2-01`` is the business-description item. An objective built on it
        # does not thereby cite the owner's research intention.
        out = review.owner_intention(_packet(), LABELS, ['M2V2-01'])
        assert out['scope'] == 'ASSESSMENT_LEVEL_ONLY'
        assert out['cited_items'] == []


class TestCitation:
    def test_citing_one_item_scopes_only_that_item(self):
        out = review.owner_intention(_packet(), LABELS, ['M2V2-18'])

        assert out['scope'] == 'OBJECTIVE_SPECIFIC'
        assert out['cited_items'] == ['M2V2-18']
        assert _scopes(out)['M2V2-18'] == review.SCOPE_OBJECTIVE
        # Everything else stays background even though the objective now cites
        # something.
        assert _scopes(out)['M2V2-09'] == review.SCOPE_ASSESSMENT
        assert _scopes(out)['M2V2-11'] == review.SCOPE_ASSESSMENT

    def test_the_single_primary_topic_is_scoped_by_its_own_citation(self):
        """``M2V2-10`` draws its label from ``M2V2-09`` but is a separate record.

        Citing the topic *list* must not promote the single "most important"
        answer, and citing the single answer must not promote the list.
        """
        cited_list = review.owner_intention(_packet(), LABELS, ['M2V2-09'])
        assert _scopes(cited_list)['M2V2-09'] == review.SCOPE_OBJECTIVE
        assert _scopes(cited_list)['M2V2-10'] == review.SCOPE_ASSESSMENT

        cited_single = review.owner_intention(_packet(), LABELS, ['M2V2-10'])
        assert _scopes(cited_single)['M2V2-10'] == review.SCOPE_OBJECTIVE
        assert _scopes(cited_single)['M2V2-09'] == review.SCOPE_ASSESSMENT

    def test_the_derived_label_comes_from_the_topic_catalogue(self):
        # Not "Price Acceptability" from the code: the words the owner saw.
        out = review.owner_intention(_packet(), LABELS, ['M2V2-10'])
        assert out['primary_topic']['label'] == (
            'Acceptability of a specific product price')


class TestUnrecorded:
    def test_an_empty_packet_reports_nothing_rather_than_defaults(self):
        out = review.owner_intention({'m2_answers': []}, LABELS, [])

        assert out['scope'] == 'NOT_RECORDED'
        assert out['recorded'] is False
        assert out['rows'] == []
        assert out['note'] == ''

    def test_an_unanswered_item_is_not_reported_as_answered(self):
        packet = _packet()
        for row in packet['m2_answers']:
            if row['item_key'] == 'M2V2-18':
                row['answer_state'] = 'UNKNOWN'

        out = review.owner_intention(packet, LABELS, ['M2V2-18'])
        assert 'M2V2-18' not in _scopes(out)
        assert out['hypothesis'] is None

    def test_a_citation_with_no_value_does_not_create_an_empty_group(self):
        """The scope is a claim about what is *on the page*, not about the proposal.

        An earlier version credited the objective with `OBJECTIVE_SPECIFIC` as
        soon as the cited item appeared in the packet, even when it was recorded
        and left unanswered and therefore produced no row. The card then printed
        the "Cited by this objective" heading above an empty group, and its
        caption said the citations were marked when none were.
        """
        packet = _packet()
        for row in packet['m2_answers']:
            if row['item_key'] == 'M2V2-18':
                row['answer_state'] = 'UNKNOWN'

        out = review.owner_intention(packet, LABELS, ['M2V2-18'])

        assert out['scope'] == 'ASSESSMENT_LEVEL_ONLY'
        assert out['cited_items'] == []
        # The citation is still acknowledged — it is a fact about the proposal —
        # but it is reported as having no value rather than silently dropped.
        assert out['cited_without_value'] == ['M2V2-18']
        assert 'M2V2-18' in out['note']
        assert 'no value is recorded' in out['note']

    def test_an_unanswered_citation_never_reads_as_citing_nothing(self):
        """The caption must not deny a citation the proposal actually carries."""
        packet = _packet()
        for row in packet['m2_answers']:
            if row['item_key'] == 'M2V2-18':
                row['answer_state'] = 'UNKNOWN'

        out = review.owner_intention(packet, LABELS, ['M2V2-18'])
        assert 'cites none of them' not in out['note']


class TestMeasurementStates:
    """The badge is a claim about a record, so each state names its record.

    ``m2_measurement_specs`` admits DRAFT and CANDIDATE_REVIEW alongside
    APPROVED. A lookup that only asked for APPROVED could not tell "nobody has
    proposed a measurement" apart from "somebody drafted one", and both were
    rendered as "Proposed, not approved".
    """

    class _Registry:
        construct = 'Price acceptability'

    def test_no_row_and_no_construct_is_not_yet_proposed(self):
        out = review._measurement(None, None)
        assert out['basis'] == review.NOT_PROPOSED
        assert out['construct'] is None
        assert out['specification_id'] is None

    def test_registry_construct_without_a_row_is_proposed(self):
        out = review._measurement(self._Registry(), None)
        assert out['basis'] == review.PROPOSED
        assert out['construct'] == 'Price acceptability'
        # No row, so no identifier to report — the badge must not imply one.
        assert out['specification_id'] is None

    def test_a_draft_specification_is_reported_as_existing_but_unapproved(self):
        out = review._measurement(self._Registry(), {
            'status': 'DRAFT', 'construct': 'Price acceptability',
            'measurement_id': 'm-1', 'response_format': 'SINGLE_CHOICE'})
        assert out['basis'] == review.SPECIFICATION_AVAILABLE
        assert out['approved_specification'] is False
        assert out['specification_id'] == 'm-1'
        assert out['specification_status'] == 'DRAFT'
        assert 'draft' in out['statement']
        # The raw enum is kept for the audit trail, not shown as the statement.
        assert 'DRAFT' not in out['statement']

    def test_a_candidate_review_specification_is_not_called_a_draft(self):
        out = review._measurement(self._Registry(), {
            'status': 'CANDIDATE_REVIEW', 'construct': 'x', 'measurement_id': 'm-2'})
        assert out['basis'] == review.SPECIFICATION_AVAILABLE
        assert 'under review' in out['statement']

    def test_an_approved_specification_is_the_only_success_state(self):
        out = review._measurement(self._Registry(), {
            'status': 'APPROVED', 'construct': 'x', 'measurement_id': 'm-3'})
        assert out['basis'] == review.APPROVED
        assert out['approved_specification'] is True

    def test_a_retired_specification_does_not_read_as_approved(self):
        out = review._measurement(self._Registry(), {
            'status': 'RETIRED', 'construct': 'x', 'measurement_id': 'm-4'})
        assert out['basis'] == review.SPECIFICATION_AVAILABLE
        assert out['approved_specification'] is False

    def test_a_refused_objective_has_no_applicable_approach(self):
        out = review._measurement(self._Registry(), None, not_applicable=True)
        assert out['basis'] == review.NOT_APPLICABLE
        # "Not applicable" is a different statement from "not stated yet".
        assert 'no measurement approach applies' in out['statement']
        assert 'not a missing specification' in out['statement']

    def test_expected_evidence_distinguishes_refusal_from_absence(self):
        refused = review._expected_evidence(None, not_applicable=True)
        absent = review._expected_evidence(None)
        assert refused['available'] is False and absent['available'] is False
        assert refused['statement'] != absent['statement']
        assert 'No customer-questionnaire evidence is expected' in refused['statement']


class TestRefusalConsequence:
    """A refusal must say what actually refused it.

    The disposition path and the text-resolution path do not mean the same
    thing. Emitting "a customer survey is not the instrument that can answer it"
    for both was the over-claim DD-151 removed from the card badge and left in
    the server sentence: it is true of a planning decision, and false of an
    objective that merely fails to name the business.
    """

    def test_a_planning_disposition_says_a_survey_is_the_wrong_instrument(self):
        from sitewise.project1 import objective_admission as oa

        text = oa._refusal_consequence({
            'disposition': 'BUSINESS_DECISION_REQUIRED',
            'text_resolution': {'reason': 'NO_VERIFIED_BUSINESS_ANCHOR'},
        })
        # The disposition wins: a coded rule fired, so it is the stronger basis.
        assert 'not the instrument' in text

    def test_an_anchor_miss_is_not_called_a_survey_limitation(self):
        from sitewise.project1 import objective_admission as oa

        text = oa._refusal_consequence({
            'disposition': None,
            'resolution': 'NOT_CUSTOMER_RESEARCH_SUITABLE',
            'text_resolution': {'reason': 'NO_VERIFIED_BUSINESS_ANCHOR'},
        })
        assert 'not the instrument' not in text
        assert 'not linked to anything you have recorded' in text
        # The card says the same thing in its own words; the two must agree.
        assert 'not a finding that customers could not answer it' in text

    def test_an_unrelated_domain_says_so(self):
        from sitewise.project1 import objective_admission as oa

        text = oa._refusal_consequence({
            'disposition': None,
            'text_resolution': {'reason': 'UNRELATED_BUSINESS_DOMAIN'},
        })
        assert 'different business domain' in text
        assert 'not the instrument' not in text

    def test_an_unknown_code_does_not_claim_a_survey_cannot_answer(self):
        from sitewise.project1 import objective_admission as oa

        text = oa._refusal_consequence({'disposition': None, 'resolution': 'SOMETHING_NEW'})
        assert 'not the instrument' not in text
        assert 'did not admit it for customer questionnaire research' in text


class TestProjectionWiring:
    """The API call site must pass the policy verdict and the specification.

    ``project()`` can be correct in isolation and still be given nothing. Two
    lines at the call site carry the whole distinction — ``not_applicable`` from
    the policy, and the row from ``measurement_specification()`` — and reverting
    either leaves every other test in this file green. So these tests exercise
    ``_attach_review_projection`` itself, with the database replaced and the
    three collaborators recorded rather than performed.
    """

    class _Conn:
        rolled_back = False

        def rollback(self):
            self.rolled_back = True

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class _Engine:
        def __init__(self):
            self.conn = TestProjectionWiring._Conn()

        def connect(self):
            return self.conn

    def _attach(self, monkeypatch, policy, *, spec=None, binding_error=None):
        from sitewise.api.v1 import project1_objective_proposals as api
        from sitewise.project1 import objective_admission as oa
        from sitewise.repositories import m2_context_bindings

        monkeypatch.setattr(m2_context_bindings, 'bind_restricted_principal',
                            lambda conn, actor: None, raising=True)

        def _policy(conn, row, **kwargs):
            if binding_error is not None:
                raise binding_error
            return policy

        monkeypatch.setattr(oa, 'policy_binding', _policy, raising=True)

        seen = {}

        def _spec(conn, objective_id, owner_id):
            seen['spec_lookup'] = (objective_id, owner_id)
            return spec

        monkeypatch.setattr(review, 'measurement_specification', _spec, raising=True)

        def _project(conn, row, packet, **kwargs):
            seen['project'] = kwargs
            return {'projected': True}

        monkeypatch.setattr(review, 'project', _project, raising=True)

        entry = {'proposal_id': '11111111-1111-4111-8111-111111111111'}
        row = {'proposal_id': entry['proposal_id'], 'source_refs': []}
        api._attach_review_projection(
            self._Engine(), 'aaaaaaaa-0000-4000-8000-000000000000',
            [row], [entry], {'m2_answers': []})
        return entry, seen

    def test_a_refusal_is_passed_in_as_not_applicable(self, monkeypatch):
        entry, seen = self._attach(monkeypatch, {
            'admissible': False,
            'reason': 'ADMISSION_NOT_RESEARCH_SUITABLE_NO_VERIFIED_BUSINESS_ANCHOR',
            'objective_id': None,
        })

        assert seen['project']['not_applicable'] is True
        assert seen['project']['registry_objective_id'] is None
        assert seen['project']['specification'] is None
        assert entry['review'] == {'projected': True}

    def test_a_bound_objective_passes_its_specification_through(self, monkeypatch):
        spec = {'measurement_id': 'P1-MEAS-O1-SIMQG', 'status': 'APPROVED',
                'construct': 'Stated likelihood of a first-visit'}
        entry, seen = self._attach(
            monkeypatch,
            {'admissible': True, 'reason': 'ADMISSION_POLICY_SUITABLE',
             'objective_id': 'O1', 'qg_eligible': True},
            spec=spec)

        assert seen['project']['not_applicable'] is False
        assert seen['project']['registry_objective_id'] == 'O1'
        assert seen['project']['specification'] == spec
        # The lookup is made for the bound objective, under the acting owner.
        assert seen['spec_lookup'] == ('O1', 'aaaaaaaa-0000-4000-8000-000000000000')

    def test_a_failed_policy_read_is_not_rendered_as_a_verdict(self, monkeypatch):
        """A read failure must not become a confident "Not yet proposed" badge.

        ``policy_binding`` *returns* refusals; it does not raise them. Catching
        an exception here and continuing with an empty policy would claim, from
        no evidence, that the objective binds to nothing.
        """
        entry, seen = self._attach(monkeypatch, {}, binding_error=RuntimeError('boom'))

        assert entry['review'] == {'unavailable': True}
        assert 'project' not in seen
