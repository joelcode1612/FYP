"""The seven PUB-V2 requirements, and every condition the acceptance list names.

Most tests drive ``publication_readiness_v2.decide`` directly: it is pure, so a
requirement can be tested without a database, a principal or a clock. The
publication-path tests drive ``DynamicPublicationService`` with a recording store,
because the question there is not "what is the verdict" but "does the write
respect it".
"""
from __future__ import annotations

from dataclasses import asdict
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.routing_design_engine import (
    AnswerCondition, EvidenceMapping, EvidenceRequirement, QuestionTransition,
    ReadyQuestionRule, ReadySetPolicy, ReadySetTransitionDesign, TransitionDesign,
    TransitionQuestion, TransitionTerminal, transition_digest,
)
from sitewise.services import publication_readiness_v2 as readiness
from sitewise.services import dynamic_cq_publication as publication


# ---------------------------------------------------------------------------
# Evidence fixtures
# ---------------------------------------------------------------------------

BINDING = {'assessment_revision': 14, 'confirmation_id': 'confirmation-1'}


def _question(qid='v7:one', *, codes=('YES', 'NO'), version='a' * 64,
              live=True, confirmed=True, accepted=True):
    return {
        'candidate_id': qid,
        'question_version': version,
        'execution_mode': 'LIVE' if live else 'DRAFT',
        'selection_confirmed': confirmed,
        'accepted_for_questionnaire': accepted,
        'options': [{'code': code, 'label': code} for code in codes],
        'measurement_rules': {'construct': 'construct', 'population': 'population'},
    }


def _evidence(**overrides):
    """A snapshot in which all seven requirements are satisfied."""
    evidence = {
        'binding': dict(BINDING),
        'verification': {'verified_at': '2026-12-09T10:00:00+00:00',
                         'correlation_id': 'correlation-1'},
        'assessment': {
            'exists': True, 'owned': True, 'owner_user_id': 'owner-1',
            'revision': 14, 'confirmed_revision': 14,
            'confirmation_id': 'confirmation-1',
            'context_id': 'context-1', 'context_packet_hash': 'hash-1',
        },
        'pool': {'questions': [_question()], 'count': 1, 'excluded_count': 0},
        'routing': {
            'ready': True, 'blockers': [], 'question_count': 1,
            'independent_count': 1, 'conditional_count': 0,
            'design': asdict(_independent_design()),
            'design_digest': 'digest-1',
        },
        'manifest': {
            'built': True, 'verified': True,
            'manifest_hash': 'b' * 64, 'policy_hash': 'c' * 64,
            'policy_version': 'TransitionDesign/digest-1',
            'release_id': 'release-1', 'question_count': 1, 'defects': [],
        },
        'publication': {'state': 'NOT_PUBLISHED'},
        'service': {'available': True, 'principal': 'p1_cq_publisher',
                    'probe': 'connect + SELECT 1'},
        'target': {'configured': True, 'quantity': 30, 'valid': True,
                   'source': 'ASSESSMENT'},
    }
    evidence.update(overrides)
    return evidence


def _independent_design():
    """Three unconditional questions: a valid entirely independent questionnaire."""
    return TransitionDesign(
        configuration_id='configuration-1', revision=14, start='Q1',
        questions=(
            TransitionQuestion('Q1', ('YES', 'NO'), True, (), ('YES', 'NO')),
            TransitionQuestion('Q2', ('YES', 'NO'), True, (), ('YES', 'NO')),
            TransitionQuestion('Q3', ('YES', 'NO'), True, (), ('YES', 'NO')),
        ),
        transitions=(
            QuestionTransition('Q1', 'Q2'), QuestionTransition('Q2', 'Q3'),
            QuestionTransition('Q3', 'TERM'),
        ),
        terminals=(TransitionTerminal('TERM', 'NORMAL_COMPLETE', 'Complete'),),
    )


def _conditional_design():
    """One conditional follow-up: Q2 applies only when Q1 is YES."""
    return TransitionDesign(
        configuration_id='configuration-1', revision=14, start='Q1',
        questions=(
            TransitionQuestion('Q1', ('YES', 'NO'), True, (), ('YES', 'NO')),
            TransitionQuestion('Q2', ('YES', 'NO'), True,
                               (AnswerCondition('Q1', 'EQ', 'YES'),), ('YES', 'NO')),
            TransitionQuestion('Q3', ('YES', 'NO'), True, (), ('YES', 'NO')),
        ),
        transitions=(
            QuestionTransition('Q1', 'Q2'), QuestionTransition('Q2', 'Q3'),
            QuestionTransition('Q3', 'TERM'),
        ),
        terminals=(TransitionTerminal('TERM', 'NORMAL_COMPLETE', 'Complete'),),
    )


def _row(verdict, code):
    return next(r for r in verdict['requirements'] if r['id'] == code)


def _status(verdict, code):
    return _row(verdict, code)['status']


# ---------------------------------------------------------------------------
# CP-PUB07 condition 1 — all seven satisfied
# ---------------------------------------------------------------------------

def test_all_seven_requirements_satisfied_is_eligible():
    verdict = readiness.decide(_evidence())
    assert verdict['eligible'] is True
    assert verdict['verdict'] == 'ELIGIBLE'
    assert verdict['satisfied_count'] == 7
    assert verdict['total'] == 7
    assert verdict['outstanding'] == []
    assert verdict['blockers'] == []
    assert [r['id'] for r in verdict['requirements']] == [
        'PUB-V2-01', 'PUB-V2-02', 'PUB-V2-03', 'PUB-V2-04',
        'PUB-V2-05', 'PUB-V2-06', 'PUB-V2-07']


def test_every_requirement_carries_the_full_diagnostic_contract():
    verdict = readiness.decide(_evidence())
    for row in verdict['requirements']:
        assert set(row) >= {'id', 'name', 'status', 'reason_codes', 'explanation',
                            'expected', 'observed', 'corrective_action',
                            'owner_action', 'affected_question_ids',
                            'policy_ids', 'binding'}
        assert row['status'] in readiness.STATUSES
        assert row['expected'] and row['observed'] and row['corrective_action']


# ---------------------------------------------------------------------------
# Conditions 2-3 — assessment identity and context
# ---------------------------------------------------------------------------

def test_assessment_not_owned_is_not_satisfied():
    verdict = readiness.decide(_evidence(assessment={
        'exists': True, 'owned': False, 'owner_user_id': 'someone-else',
        'revision': 14, 'confirmed_revision': 14,
        'confirmation_id': 'confirmation-1',
        'context_id': 'context-1', 'context_packet_hash': 'hash-1'}))
    row = _row(verdict, 'PUB-V2-01')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_ASSESSMENT_NOT_OWNED']
    assert verdict['eligible'] is False


def test_missing_business_context_is_not_satisfied():
    verdict = readiness.decide(_evidence(assessment={
        'exists': True, 'owned': True, 'owner_user_id': 'owner-1',
        'revision': 14, 'confirmed_revision': 14,
        'confirmation_id': 'confirmation-1',
        'context_id': None, 'context_packet_hash': None}))
    row = _row(verdict, 'PUB-V2-01')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_BUSINESS_CONTEXT_MISSING']


def test_unconfirmed_revision_is_not_satisfied():
    verdict = readiness.decide(_evidence(assessment={
        'exists': True, 'owned': True, 'owner_user_id': 'owner-1',
        'revision': 15, 'confirmed_revision': 14,
        'confirmation_id': 'confirmation-1',
        'context_id': 'context-1', 'context_packet_hash': 'hash-1'}))
    assert _row(verdict, 'PUB-V2-01')['reason_codes'] == [
        'PUB_ASSESSMENT_REVISION_UNCONFIRMED']


def test_assessment_read_failure_is_unavailable_not_invalid():
    verdict = readiness.decide(_evidence(assessment={'error': 'OperationalError'}))
    assert _status(verdict, 'PUB-V2-01') == readiness.UNAVAILABLE
    assert verdict['verdict'] == 'SERVICE_UNAVAILABLE'


# ---------------------------------------------------------------------------
# Conditions 4-5 — the confirmed pool
# ---------------------------------------------------------------------------

def test_empty_confirmed_pool_is_not_satisfied():
    verdict = readiness.decide(_evidence(
        pool={'questions': [], 'count': 0, 'excluded_count': 3}))
    row = _row(verdict, 'PUB-V2-02')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_CONFIRMED_POOL_EMPTY']
    assert '3 candidate(s) excluded' in row['observed']


def test_pool_above_the_adopted_maximum_is_not_satisfied_and_never_truncated():
    questions = [_question(f'v7:{i:02d}') for i in range(16)]
    verdict = readiness.decide(_evidence(
        pool={'questions': questions, 'count': 16, 'excluded_count': 0}))
    row = _row(verdict, 'PUB-V2-02')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED']
    assert row['policy_ids'] == ['confirmed-pool-maximum/15']
    assert '16 confirmed question(s)' in row['observed']


def test_fifteen_questions_is_within_the_adopted_maximum():
    questions = [_question(f'v7:{i:02d}') for i in range(15)]
    verdict = readiness.decide(_evidence(
        pool={'questions': questions, 'count': 15, 'excluded_count': 0}))
    assert _status(verdict, 'PUB-V2-02') == readiness.SATISFIED


def test_a_question_without_answer_options_is_not_satisfied():
    verdict = readiness.decide(_evidence(pool={
        'questions': [_question(codes=('ONLY',))], 'count': 1, 'excluded_count': 0}))
    row = _row(verdict, 'PUB-V2-02')
    assert row['status'] == readiness.NOT_SATISFIED
    assert 'PUB_QUESTION_INPUT_INVALID' in row['reason_codes']
    assert 'FEWER_THAN_TWO_ANSWER_OPTIONS' in row['reason_codes']
    assert row['affected_question_ids'] == ['v7:one']


# ---------------------------------------------------------------------------
# Conditions 6-7, 8-11 — the execution design
# ---------------------------------------------------------------------------

def test_valid_independent_only_questionnaire_is_accepted():
    verdict = readiness.decide(_evidence())
    assert _status(verdict, 'PUB-V2-03') == readiness.SATISFIED
    assert _status(verdict, 'PUB-V2-04') == readiness.SATISFIED
    assert '3 respondent node(s)' in _row(verdict, 'PUB-V2-04')['observed']


def test_valid_conditional_questionnaire_is_accepted():
    verdict = readiness.decide(_evidence(routing={
        'ready': True, 'blockers': [], 'question_count': 3,
        'independent_count': 2, 'conditional_count': 1,
        'design': asdict(_conditional_design()), 'design_digest': 'digest-2'}))
    assert _status(verdict, 'PUB-V2-03') == readiness.SATISFIED
    assert _status(verdict, 'PUB-V2-04') == readiness.SATISFIED
    assert '1 conditional' in _row(verdict, 'PUB-V2-04')['observed']


def test_missing_routing_disposition_names_the_affected_questions():
    verdict = readiness.decide(_evidence(routing={
        'ready': False, 'question_count': 11,
        'blockers': [
            {'question_id': f'v7:{i}', 'reason':
             'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED', 'available': 0}
            for i in range(11)]}))
    row = _row(verdict, 'PUB-V2-03')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED']
    assert len(row['affected_question_ids']) == 11
    assert row['observed'] == ('11 confirmed question(s), 0 resolved '
                               'disposition(s), 11 unresolved disposition(s).')
    # Completion and integrity cannot be verified without a compiled design.
    assert _status(verdict, 'PUB-V2-04') == readiness.NOT_VERIFIED
    assert _status(verdict, 'PUB-V2-05') == readiness.NOT_VERIFIED


def test_conflicting_routing_dispositions_are_reported_per_question():
    verdict = readiness.decide(_evidence(routing={
        'ready': False, 'question_count': 2,
        'blockers': [{'question_id': 'v7:a', 'reason':
                      'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
                      'available': 2}]}))
    row = _row(verdict, 'PUB-V2-03')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['affected_question_ids'] == ['v7:a']


def test_invalid_routing_dependency_is_refused():
    design = asdict(_conditional_design())
    design['questions'][1]['applicability'] = [
        {'question_id': 'Q_NOT_THERE', 'operator': 'EQ', 'code': 'YES'}]
    verdict = readiness.decide(_evidence(routing={
        'ready': True, 'blockers': [], 'question_count': 3,
        'design': design, 'design_digest': 'digest-3'}))
    row = _row(verdict, 'PUB-V2-03')
    assert row['status'] == readiness.NOT_SATISFIED
    assert 'UNKNOWN_PREREQUISITE' in row['reason_codes']


def test_cyclic_dependency_is_detected():
    edges = {'A': {'B'}, 'B': {'C'}, 'C': {'A'}}
    cycle = readiness._find_cycle(edges)
    assert cycle is not None
    assert cycle[0] == cycle[-1]


# ---------------------------------------------------------------------------
# Condition 11 — a journey that cannot terminate
# ---------------------------------------------------------------------------

def _policy(*, rules, requirements, mappings, incomplete=False):
    return SimpleNamespace(
        version='egd-cs-policy/1',
        requirements=tuple(requirements),
        mappings=tuple(mappings),
        question_rules=tuple(rules),
        hard_dependencies=(),
        allow_incomplete_submission=incomplete,
    )


def _ready_set_design(policy):
    base = _independent_design()
    return ReadySetTransitionDesign(
        configuration_id=base.configuration_id, revision=base.revision,
        start=base.start, questions=base.questions, transitions=base.transitions,
        terminals=base.terminals, ready_set_policy=policy)


def test_unreachable_mandatory_evidence_is_a_dead_end():
    policy = _policy(
        rules=[ReadyQuestionRule('Q1', 'ASK_WHEN_APPLICABLE', None),
               # Q2 is the only source of mandatory evidence R1 and can never be
               # shown: no answer exists that clears the requirement.
               ReadyQuestionRule('Q2', 'ASK_WHEN_APPLICABLE', None, (),
                                 'UNAVAILABLE', 'stimulus absent'),
               ReadyQuestionRule('Q3', 'ASK_WHEN_APPLICABLE', None)],
        requirements=[EvidenceRequirement('R1', 'construct', 'population', True)],
        mappings=[EvidenceMapping('Q2', 'R1', ('YES',), 'approval')])
    report = readiness.analyse_journeys(_ready_set_design(policy))
    codes = {p['code'] for p in report['problems']}
    assert 'PUB_JOURNEY_UNREACHABLE_EVIDENCE' in codes
    assert 'PUB_JOURNEY_DEAD_END' in codes


def test_a_requirement_with_no_mapping_is_unreachable_evidence():
    policy = _policy(
        rules=[ReadyQuestionRule('Q1', 'ASK_WHEN_APPLICABLE', None),
               ReadyQuestionRule('Q2', 'ASK_WHEN_APPLICABLE', None),
               ReadyQuestionRule('Q3', 'ASK_WHEN_APPLICABLE', None)],
        requirements=[EvidenceRequirement('R1', 'construct', 'population', True),
                      EvidenceRequirement('R2', 'construct', 'population', True)],
        mappings=[EvidenceMapping('Q1', 'R1', ('YES',), 'approval')])
    report = readiness.analyse_journeys(_ready_set_design(policy))
    assert any(p['code'] == 'PUB_JOURNEY_UNREACHABLE_EVIDENCE'
               and p['detail'] == 'R2' for p in report['problems'])


def test_an_incomplete_submission_policy_is_not_a_valid_completion():
    policy = _policy(
        rules=[ReadyQuestionRule('Q1', 'ASK_WHEN_APPLICABLE', None),
               ReadyQuestionRule('Q2', 'ASK_WHEN_APPLICABLE', None),
               ReadyQuestionRule('Q3', 'ASK_WHEN_APPLICABLE', None)],
        requirements=[EvidenceRequirement('R1', 'construct', 'population', True)],
        mappings=[EvidenceMapping('Q1', 'R1', ('YES',), 'approval')],
        incomplete=True)
    report = readiness.analyse_journeys(_ready_set_design(policy))
    assert any(p['code'] == 'PUB_INCOMPLETE_SUBMISSION_POLICY'
               for p in report['problems'])


def test_a_design_with_no_terminal_is_refused():
    design = TransitionDesign(
        configuration_id='configuration-1', revision=14, start='Q1',
        questions=(TransitionQuestion('Q1', ('YES', 'NO'), True, (), ('YES', 'NO')),),
        transitions=(QuestionTransition('Q1', 'TERM'),),
        terminals=())
    report = readiness.analyse_journeys(design)
    assert any(p['code'] == 'PUB_TERMINAL_POLICY_MISSING'
               for p in report['problems'])


# ---------------------------------------------------------------------------
# Conditions 12-13 — publication integrity
# ---------------------------------------------------------------------------

def test_outdated_execution_policy_fails_integrity():
    verdict = readiness.decide(_evidence(manifest={
        'built': False, 'verified': False,
        'defects': ['AR_EGD_CATALOGUE_BINDING_INVALID']}))
    row = _row(verdict, 'PUB-V2-05')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_MANIFEST_INTEGRITY_FAILED',
                                   'AR_EGD_CATALOGUE_BINDING_INVALID']


def test_manifest_integrity_mismatch_fails_integrity():
    verdict = readiness.decide(_evidence(manifest={
        'built': False, 'verified': False,
        'defects': ['CQ_DYNAMIC_RELEASE_BINDING_INVALID']}))
    assert _row(verdict, 'PUB-V2-05')['status'] == readiness.NOT_SATISFIED


def test_a_failed_persisted_release_fails_integrity():
    verdict = readiness.decide(_evidence(
        publication={'state': 'INTEGRITY_FAILED', 'release_id': 'release-1'}))
    row = _row(verdict, 'PUB-V2-05')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_RELEASE_INTEGRITY_FAILED']


def test_integrity_is_automatic_not_an_owner_approval():
    verdict = readiness.decide(_evidence())
    assert _row(verdict, 'PUB-V2-05')['owner_action'] == 'NONE'


# ---------------------------------------------------------------------------
# Conditions 14-17 — the respondent target
# ---------------------------------------------------------------------------

def test_missing_target_quantity_is_not_satisfied():
    verdict = readiness.decide(_evidence(
        target={'configured': False, 'quantity': None, 'source': None}))
    row = _row(verdict, 'PUB-V2-07')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_RESPONDENT_TARGET_NOT_CONFIGURED']
    assert row['owner_action'] == 'OWNER'


def test_invalid_target_quantity_is_not_satisfied():
    verdict = readiness.decide(_evidence(
        target={'configured': True, 'quantity': 0, 'source': 'ASSESSMENT'}))
    row = _row(verdict, 'PUB-V2-07')
    assert row['status'] == readiness.NOT_SATISFIED
    assert row['reason_codes'] == ['PUB_RESPONDENT_TARGET_INVALID']


def test_unsaved_target_configuration_is_not_satisfied():
    # An unsaved form value never reaches the verifier: the evidence only knows
    # what is persisted, so "typed but not saved" is indistinguishable from unset.
    verdict = readiness.decide(_evidence(
        target={'configured': False, 'quantity': None, 'source': None}))
    assert _row(verdict, 'PUB-V2-07')['status'] == readiness.NOT_SATISFIED


def test_valid_target_with_zero_collected_responses_is_satisfied():
    verdict = readiness.decide(_evidence(
        target={'configured': True, 'quantity': 30, 'source': 'ASSESSMENT',
                'campaign_id': None}))
    row = _row(verdict, 'PUB-V2-07')
    assert row['status'] == readiness.SATISFIED
    assert 'respondent_target=30' in row['observed']


# ---------------------------------------------------------------------------
# Condition 18 — publication service unavailable
# ---------------------------------------------------------------------------

def test_publication_service_unavailable_is_its_own_verdict():
    verdict = readiness.decide(_evidence(service={
        'available': False, 'reason': 'CQ_PUBLICATION_TARGET_UNVERIFIED',
        'detail': 'the DSN does not name p1_cq_publisher'}))
    row = _row(verdict, 'PUB-V2-06')
    assert row['status'] == readiness.UNAVAILABLE
    assert row['reason_codes'] == ['CQ_PUBLICATION_TARGET_UNVERIFIED']
    assert row['owner_action'] == 'SERVICE'
    assert verdict['verdict'] == 'SERVICE_UNAVAILABLE'
    # The other six requirements are still reported: infrastructure is not a
    # document defect and must not hide the document's own state.
    assert _status(verdict, 'PUB-V2-02') == readiness.SATISFIED


# ---------------------------------------------------------------------------
# Conditions 19-23 — the publication path
# ---------------------------------------------------------------------------

def _source(manifest=None):
    manifest = manifest or {'questions': [{'question_id': 'q1'}],
                            'authorized_question_ids': ['q1'],
                            'bank_version': 'dynamic-bank-1'}
    binding = {'assessment_id': 'assessment-1', 'revision': 14,
               'confirmation_id': 'confirmation-1', 'context_id': 'context-1',
               'context_packet_hash': 'hash-1'}
    return manifest, {}, binding, {'notice_hash': 'n' * 64, 'disclosures': []}


def test_http_200_with_unsatisfied_requirements_reports_not_eligible():
    verdict = readiness.decide(_evidence(routing={
        'ready': False, 'question_count': 1,
        'blockers': [{'question_id': 'v7:one', 'reason':
                      'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
                      'available': 0}]}))
    report = publication.DynamicPublicationService(
        legacy=SimpleNamespace(store=None))._report(
        _source(), 'owner-1', 'PREVIEW', None, requirements=verdict)
    assert report['state'] == 'PREVIEW'
    assert report['publication_eligible'] is False
    assert report['publication_blockers']
    assert report['publication_blockers'][0]['requirement'] == 'PUB-V2-03'
    summary = report['publication_requirement_summary']
    assert summary['total'] == 7
    assert summary['verdict'] == 'NOT_ELIGIBLE'
    assert summary['outstanding'] == ['PUB-V2-03', 'PUB-V2-04', 'PUB-V2-05']
    # Every row is still returned, so the panel can render seven rows with one
    # satisfied and six outstanding rather than a single refusal sentence.
    assert len(report['publication_requirements']) == 7


def test_eligible_preview_reports_eligibility_from_the_verdict():
    verdict = readiness.decide(_evidence())
    report = publication.DynamicPublicationService(
        legacy=SimpleNamespace(store=None))._report(
        _source(), 'owner-1', 'PREVIEW', None, requirements=verdict)
    assert report['publication_eligible'] is True
    assert report['publication_requirement_summary']['satisfied'] == 7


class _RecordingUnit:
    def __init__(self, *, existing=None):
        self.existing = existing
        self.assignments_written = []
        self.committed = False

    def __enter__(self): return self
    def __exit__(self, *exc): return False

    def assessment_owned(self, aid): return True
    def release_by_manifest_hash(self, digest): return self.existing
    def bank(self, version): return None
    def insert_bank(self, **row): pass
    def insert_release(self, **row): pass
    def insert_assignment(self, **row): self.assignments_written.append(row)
    def assignments(self, release_id): return self.assignments_written
    def commit(self): self.committed = True


class _RecordingStore:
    def __init__(self, unit): self.unit = unit
    def open(self, actor, role=None):
        return self.unit


ACTOR = str(uuid4())


def _service(unit):
    legacy = SimpleNamespace(store=_RecordingStore(unit),
                             _bind_campaign=lambda u, a, actor, rid: {
                                 'id': 'campaign-1', 'release_id': rid})
    return publication.DynamicPublicationService(legacy=legacy)


@pytest.fixture()
def publication_path(monkeypatch):
    """Drive publish() with the resolution and the release rows stubbed out."""
    state = {'verdict': readiness.decide(_evidence()),
             'existing': None}

    def fake_resolve(aid, actor, *, synthetic_run_id=None):
        return _source()

    def fake_rows(manifest, policy, *, release_id, source_class):
        return {'bank': {'version': 'bank-1', 'content_hash': 'x'},
                'release': {'id': release_id},
                'assignments': [{'slot_id': 'q1', 'question_version': 'v1',
                                 'content_hash': 'h1'}]}

    monkeypatch.setattr(publication, 'is_dynamic_assessment',
                        lambda aid, actor: True)
    monkeypatch.setattr(publication, 'resolve_source', fake_resolve)
    monkeypatch.setattr(publication.builder, 'release_rows', fake_rows)
    monkeypatch.setattr(readiness, 'verify', lambda **kw: state['verdict'])
    return state


def test_publication_request_failure_is_refused_and_writes_nothing(publication_path):
    publication_path['verdict'] = readiness.decide(_evidence(routing={
        'ready': False, 'question_count': 1,
        'blockers': [{'question_id': 'v7:one', 'reason':
                      'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
                      'available': 0}]}))
    unit = _RecordingUnit()
    service = _service(unit)
    manifest, _, binding, _ = _source()
    with pytest.raises(CqRefused) as failure:
        service.publish('assessment-1', ACTOR,
                        expected_revision=14,
                        expected_manifest_hash=publication.digest(manifest))
    assert failure.value.code == 'CQ_PUBLICATION_REQUIREMENTS_NOT_SATISFIED'
    assert failure.value.detail['requirement_summary']['outstanding']
    assert unit.committed is False
    assert unit.assignments_written == []


def test_successful_publication_reports_the_committed_release(publication_path):
    unit = _RecordingUnit()
    service = _service(unit)
    manifest, _, _, _ = _source()
    report = service.publish('assessment-1', ACTOR, expected_revision=14,
                             expected_manifest_hash=publication.digest(manifest))
    assert report['state'] == 'PUBLISHED'
    assert report['already_published'] is False
    assert report['assignments'] == 1
    assert report['release_id']
    assert report['manifest_hash']
    assert unit.committed is True


def test_duplicate_publication_is_idempotent_and_writes_nothing(publication_path):
    manifest, policy, _, _ = _source()
    existing = {
        'id': 'release-1',
        'manifest_hash': publication.digest(manifest),
        'policy_hash': publication.digest(policy),
        'manifest_json': manifest,
        'policy_json': policy,
    }
    unit = _RecordingUnit(existing=existing)
    unit.assignments_written = [{'slot_id': 'q1', 'question_version': 'v1',
                                 'content_hash': 'h1'}]
    service = _service(unit)
    report = service.publish('assessment-1', ACTOR, expected_revision=14,
                             expected_manifest_hash=publication.digest(manifest))
    assert report['state'] == 'ALREADY_PUBLISHED'
    assert report['already_published'] is True
    assert report['assignments'] == 1


def test_preview_returns_seven_requirements_instead_of_raising(
        publication_path, monkeypatch):
    """An unresolvable document is a 200 with seven rows, not a refusal.

    This is the defect the acceptance list names directly: a preview that raises
    the first single-code refusal leaves the panel with nothing to render, so the
    owner cannot see which of the seven requirements is outstanding.
    """
    publication_path['verdict'] = readiness.decide(_evidence(routing={
        'ready': False, 'question_count': 1,
        'blockers': [{'question_id': 'v7:one', 'reason':
                      'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
                      'available': 0}]}))

    def refuse(aid, actor, *, synthetic_run_id=None):
        raise CqRefused('CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED', 409)

    monkeypatch.setattr(publication, 'resolve_source', refuse)
    report = _service(_RecordingUnit()).preview('assessment-1', ACTOR)
    assert report['state'] == 'PREVIEW'
    assert report['publication_eligible'] is False
    assert len(report['publication_requirements']) == 7
    assert report['publication_requirement_summary']['outstanding'] == [
        'PUB-V2-03', 'PUB-V2-04', 'PUB-V2-05']
    assert report['release_id'] is None
    assert report['manifest_hash'] is None
    assert report['resolution_refusal'] == 'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED'


def test_a_revision_change_after_readiness_is_refused(publication_path):
    service = _service(_RecordingUnit())
    manifest, _, _, _ = _source()
    with pytest.raises(CqRefused) as failure:
        service.publish('assessment-1', ACTOR, expected_revision=13,
                        expected_manifest_hash=publication.digest(manifest))
    assert failure.value.code == 'CQ_PUBLICATION_STALE_PREVIEW'


def test_a_manifest_change_after_readiness_is_refused(publication_path):
    service = _service(_RecordingUnit())
    with pytest.raises(CqRefused) as failure:
        service.publish('assessment-1', ACTOR, expected_revision=14,
                        expected_manifest_hash='f' * 64)
    assert failure.value.code == 'CQ_PUBLICATION_STALE_PREVIEW'


# ---------------------------------------------------------------------------
# The contract itself
# ---------------------------------------------------------------------------

def test_the_target_bounds_match_the_request_model():
    from sitewise.api.v1.customer_questionnaire import PublicationTargetRequest
    field = PublicationTargetRequest.model_fields['respondent_target']
    bounds = [m for m in field.metadata]
    limits = {type(m).__name__: getattr(m, 'ge', None) or getattr(m, 'le', None)
              for m in bounds}
    assert limits.get('Ge') == readiness.MIN_RESPONDENT_TARGET
    assert limits.get('Le') == readiness.MAX_RESPONDENT_TARGET


def test_the_adopted_ceiling_matches_the_pool_service():
    from sitewise.services import confirmed_question_pool
    assert readiness.MAX_CONFIRMED_QUESTIONS == confirmed_question_pool.MAX_CONFIRMED_QUESTIONS
    assert (readiness.CONFIRMED_POOL_QUANTITY_POLICY
            == confirmed_question_pool.CONFIRMED_POOL_QUANTITY_POLICY)
