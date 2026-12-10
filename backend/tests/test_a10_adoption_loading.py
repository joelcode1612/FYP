"""The A10 adoption loader: absent, invalid and adopted must stay distinguishable.

Each test pins one boundary. The theme is the same throughout: the loader may
report that an adoption exists, or that it does not, or that an attempt to use
one failed — and it may never turn the third into the first, or the first into
the second.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sitewise.project1 import a10_registers as R
from sitewise.project1.a10_claims import PROPOSED_BY_ID, PROPOSED_CLAIMS

PROPOSED = PROPOSED_CLAIMS[0]
PROPOSED_2 = PROPOSED_CLAIMS[1]
HEX = 'a' * 64


def _write(tmp_path: Path, document: dict) -> tuple[str, str]:
    path = tmp_path / 'record.json'
    raw = json.dumps(document).encode('utf-8')
    path.write_bytes(raw)
    import hashlib

    return str(path), hashlib.sha256(raw).hexdigest()


def _claim_record(*entries: dict, **overrides) -> dict:
    document = {
        'contract_version': R.CLAIM_RECORD_VERSION,
        'decision_id': 'D-01',
        'adopted_by': 'Owner and scientific panel',
        'adopted_at': '2026-12-10T09:00:00Z',
        'authority_basis': 'Owner minute 2026-12-10 item 3',
        'evidence_hash': HEX,
        'claims': list(entries) or [
            {'claim_id': PROPOSED.claim_id,
             'authority_basis': 'Panel sign-off annex A',
             'evidence_hash': HEX},
        ],
    }
    document.update(overrides)
    return document


def _policy_record(**overrides) -> dict:
    document = {
        'contract_version': R.POLICY_RECORD_VERSION,
        'decision_id': 'D-02',
        'policy_version': 'a10-policy/2026-12-10',
        'floor_value': 5,
        'adopted_by': 'Owner and DPO',
        'adopted_at': '2026-12-10T09:00:00Z',
        'authority_basis': 'DPO memorandum 2026-12-10',
        'evidence_hash': HEX,
    }
    document.update(overrides)
    return document


def _sections_record(*entries: dict, **overrides) -> dict:
    document = {
        'contract_version': R.REPORTABLE_SECTIONS_RECORD_VERSION,
        'decision_id': 'D-03',
        'adopted_by': 'Owner',
        'adopted_at': '2026-12-10T09:00:00Z',
        'authority_basis': 'Owner minute 2026-12-10 item 4',
        'evidence_hash': HEX,
        'sections': list(entries) or [
            {'section_id': 'R03',
             'render_status': 'REPORTABLE_WITH_VALID_EVIDENCE',
             'authority_basis': 'Owner decision D-03',
             'evidence_hash': HEX},
        ],
    }
    document.update(overrides)
    return document


# -- absence -----------------------------------------------------------------

def test_no_declared_source_is_not_configured_and_not_a_defect():
    outcome = R.load_adopted_claim_register('')
    assert outcome.status == R.NOT_CONFIGURED
    assert outcome.absent is True
    assert outcome.is_defect is False
    assert outcome.payload is None
    assert outcome.reason.endswith('D-01')


def test_declared_but_missing_record_is_no_record_not_a_defect(tmp_path):
    outcome = R.load_adopted_claim_register(str(tmp_path / 'absent.json'))
    assert outcome.status == R.NO_RECORD
    assert outcome.absent is True
    assert outcome.is_defect is False


def test_pinned_digest_mismatch_is_refused(tmp_path):
    path, _ = _write(tmp_path, _claim_record())
    outcome = R.load_adopted_claim_register(path, expected_sha256='b' * 64)
    assert outcome.status == R.HASH_MISMATCH
    assert outcome.is_defect is True
    assert outcome.payload is None


def test_unreadable_source_is_a_defect_not_an_absence(tmp_path, monkeypatch):
    path, _ = _write(tmp_path, _claim_record())

    def boom(self):
        raise OSError('denied')

    monkeypatch.setattr(Path, 'read_bytes', boom)
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.SOURCE_UNREADABLE
    assert outcome.is_defect is True
    assert outcome.absent is False


# -- the claim register ------------------------------------------------------

def test_valid_record_adopts_the_proposal_verbatim(tmp_path):
    path, sha = _write(tmp_path, _claim_record())
    outcome = R.load_adopted_claim_register(path, expected_sha256=sha)
    assert outcome.status == R.ADOPTED
    assert outcome.item_count == 1
    claim = outcome.payload.get(PROPOSED.claim_id)
    assert claim.approved is True
    # The record supplied no text, so the text is the proposal's, unchanged.
    assert claim.permitted_claim == PROPOSED.permitted_claim
    assert claim.section_id == PROPOSED.section_id
    assert claim.question_id == PROPOSED.question_id
    assert claim.authority_basis == 'Panel sign-off annex A'


def test_record_cannot_introduce_a_claim(tmp_path):
    path, _ = _write(tmp_path, _claim_record(
        {'claim_id': 'CLM-INVENTED-R03', 'authority_basis': 'x' * 10,
         'evidence_hash': HEX}))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'CLAIM_NOT_IN_PROPOSAL:CLM-INVENTED-R03'
    # Refused whole: a partial adoption would look fuller than it is.
    assert outcome.payload is None


def test_record_cannot_move_a_claim_to_another_section(tmp_path):
    # The record has no section field at all, so the attempt is not expressible.
    path, _ = _write(tmp_path, _claim_record(
        {'claim_id': PROPOSED.claim_id, 'section_id': 'R11',
         'authority_basis': 'x' * 10, 'evidence_hash': HEX}))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.ADOPTED
    assert outcome.payload.get(PROPOSED.claim_id).section_id == PROPOSED.section_id


def test_empty_claim_register_is_refused(tmp_path):
    path, _ = _write(tmp_path, _claim_record(claims=[]))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'CLAIM_REGISTER_EMPTY'


def test_act_must_be_attributed_dated_and_evidenced(tmp_path):
    for field, reason in (
        ('adopted_by', 'ADOPTION_ACT_NOT_ATTRIBUTED'),
        ('adopted_at', 'ADOPTION_ACT_NOT_DATED'),
        ('authority_basis', 'ADOPTION_ACT_WITHOUT_AUTHORITY_BASIS'),
        ('evidence_hash', 'ADOPTION_ACT_WITHOUT_EVIDENCE_HASH'),
    ):
        path, _ = _write(tmp_path, _claim_record(**{field: None}))
        outcome = R.load_adopted_claim_register(path)
        assert outcome.status == R.RECORD_INVALID, field
        assert outcome.reason == reason, field


def test_claim_entry_without_its_own_evidence_is_refused(tmp_path):
    path, _ = _write(tmp_path, _claim_record(
        {'claim_id': PROPOSED.claim_id, 'authority_basis': 'Panel annex A'}))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason.startswith('CLAIM_ENTRY_WITHOUT_EVIDENCE_HASH:')


def test_duplicate_claim_entries_are_refused(tmp_path):
    entry = {'claim_id': PROPOSED.claim_id, 'authority_basis': 'Panel annex A',
             'evidence_hash': HEX}
    path, _ = _write(tmp_path, _claim_record(entry, dict(entry)))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason.startswith('CLAIM_ENTRY_DUPLICATED:')


def test_record_for_another_decision_is_refused(tmp_path):
    path, _ = _write(tmp_path, _claim_record(decision_id='D-03'))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'CLAIM_REGISTER_DECISION_MISMATCH'


def test_record_version_must_be_the_one_this_loader_reads(tmp_path):
    path, _ = _write(tmp_path, _claim_record(contract_version='a10-claim/0'))
    outcome = R.load_adopted_claim_register(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'CLAIM_REGISTER_VERSION_UNRECOGNISED'


# -- the suppression policy --------------------------------------------------

def test_valid_policy_record_adopts_and_is_not_synthetic(tmp_path):
    path, sha = _write(tmp_path, _policy_record())
    outcome = R.load_admission_policy(path, expected_sha256=sha)
    assert outcome.status == R.ADOPTED
    policy = outcome.payload
    assert policy.floor_value == 5
    assert policy.test_only is False
    assert policy.policy_version == 'a10-policy/2026-12-10'
    # The default structural controls travel with a record that names none.
    assert 'COMPLEMENTARY_SUPPRESSION' in policy.structural_controls


def test_policy_record_without_a_floor_is_not_adopted(tmp_path):
    path, _ = _write(tmp_path, _policy_record(floor_value=None))
    outcome = R.load_admission_policy(path)
    assert outcome.status == R.NOT_ADOPTED
    assert outcome.reason == 'SUPPRESSION_FLOOR_NOT_SET_IN_RECORD'
    assert outcome.payload is None
    assert outcome.is_defect is False


def test_policy_floor_below_the_protective_minimum_is_invalid(tmp_path):
    path, _ = _write(tmp_path, _policy_record(floor_value=1))
    outcome = R.load_admission_policy(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'SUPPRESSION_FLOOR_BELOW_MINIMUM'


def test_policy_floor_must_be_an_integer_not_a_string(tmp_path):
    path, _ = _write(tmp_path, _policy_record(floor_value='5'))
    outcome = R.load_admission_policy(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'SUPPRESSION_FLOOR_NOT_AN_INTEGER'


def test_policy_record_for_another_decision_is_refused(tmp_path):
    path, _ = _write(tmp_path, _policy_record(decision_id='D-01'))
    outcome = R.load_admission_policy(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'SUPPRESSION_POLICY_DECISION_MISMATCH'


# -- readiness ---------------------------------------------------------------

def test_readiness_names_both_outstanding_decisions(tmp_path):
    readiness = R.admission_readiness(
        claim_path=str(tmp_path / 'absent.json'),
        policy_path=str(tmp_path / 'absent.json'))
    assert readiness['can_admit'] is False
    assert 'D-01' in readiness['blocking_decisions']
    assert 'D-02' in readiness['blocking_decisions']
    assert readiness['defects'] == []


def test_readiness_reports_a_defect_separately_from_an_absence(tmp_path):
    path, _ = _write(tmp_path, _claim_record(claims=[]))
    readiness = R.admission_readiness(
        claim_path=path, policy_path=str(tmp_path / 'absent.json'))
    assert len(readiness['defects']) == 1
    assert readiness['defects'][0]['kind'] == 'CLAIM_REGISTER'
    assert readiness['claim_register']['status'] == R.RECORD_INVALID


def test_readiness_never_reports_can_admit_on_adoptions_alone(tmp_path):
    # Both records valid, and it still refuses: no section is reportable and no
    # gate is closed, so an admitted measurement would have nowhere to go.
    claim_path, claim_sha = _write(tmp_path, _claim_record())
    policy_path = tmp_path / 'policy.json'
    raw = json.dumps(_policy_record()).encode('utf-8')
    policy_path.write_bytes(raw)
    import hashlib

    readiness = R.admission_readiness(
        claim_path=claim_path, claim_sha256=claim_sha,
        policy_path=str(policy_path),
        policy_sha256=hashlib.sha256(raw).hexdigest())
    assert readiness['claim_register']['status'] == R.ADOPTED
    assert readiness['suppression_policy']['status'] == R.ADOPTED
    assert readiness['can_admit'] is False
    assert 'D-03' in readiness['blocking_decisions']


def test_production_evaluator_is_withheld_without_records(tmp_path):
    evaluator, readiness = R.production_evaluator(
        claim_path=str(tmp_path / 'absent.json'),
        policy_path=str(tmp_path / 'absent.json'))
    assert evaluator is None
    assert readiness['can_admit'] is False


def test_production_evaluator_uses_the_loaded_records(tmp_path):
    import hashlib

    claim_path, claim_sha = _write(tmp_path, _claim_record())
    policy_path = tmp_path / 'policy.json'
    policy_raw = json.dumps(_policy_record()).encode('utf-8')
    policy_path.write_bytes(policy_raw)
    sections_path = tmp_path / 'sections.json'
    sections_raw = json.dumps(_sections_record()).encode('utf-8')
    sections_path.write_bytes(sections_raw)

    evaluator, readiness = R.production_evaluator(
        claim_path=claim_path, claim_sha256=claim_sha,
        policy_path=str(policy_path),
        policy_sha256=hashlib.sha256(policy_raw).hexdigest(),
        sections_path=str(sections_path),
        sections_sha256=hashlib.sha256(sections_raw).hexdigest())
    assert evaluator is not None
    assert evaluator.environment == 'PRODUCTION'
    assert evaluator.policy.floor_value == 5
    assert len(evaluator.claims) == 1
    assert readiness['can_admit'] is False  # adoptions alone are not enough


def test_production_evaluator_is_withheld_when_the_sections_record_is_absent(tmp_path):
    # D-03 is a prerequisite, not an optional extra: without it no section can
    # reach REPORTABLE_WITH_VALID_EVIDENCE, so no evaluator may be handed out.
    import hashlib

    claim_path, claim_sha = _write(tmp_path, _claim_record())
    policy_path = tmp_path / 'policy.json'
    policy_raw = json.dumps(_policy_record()).encode('utf-8')
    policy_path.write_bytes(policy_raw)

    evaluator, readiness = R.production_evaluator(
        claim_path=claim_path, claim_sha256=claim_sha,
        policy_path=str(policy_path),
        policy_sha256=hashlib.sha256(policy_raw).hexdigest(),
        sections_path=str(tmp_path / 'absent.json'))
    assert evaluator is None
    assert 'D-03' in readiness['blocking_decisions']


def test_loader_cannot_produce_a_claim_the_proposal_does_not_carry():
    # The guard lives in the register, not only in the loader: a hand-built
    # Claim that skips the act is still refused.
    from dataclasses import replace

    from sitewise.project1.a10_claims import AdoptedClaimRegister

    bare = replace(PROPOSED_2, approved=True, authority_basis='', evidence_hash='')
    with pytest.raises(ValueError):
        AdoptedClaimRegister.from_adoption([bare])
    assert PROPOSED_BY_ID[PROPOSED_2.claim_id].approved is False


# -- D-03 reportable sections ------------------------------------------------

def test_reportable_sections_absent_is_not_configured(tmp_path):
    outcome = R.load_adopted_reportable_sections('')
    assert outcome.status == R.NOT_CONFIGURED
    assert outcome.absent is True
    assert outcome.is_defect is False
    assert outcome.decision_id == 'D-03'


def test_reportable_sections_adopted_maps_section_to_render_status(tmp_path):
    path, _ = _write(tmp_path, _sections_record())
    outcome = R.load_adopted_reportable_sections(path)
    assert outcome.status == R.ADOPTED
    assert outcome.payload == {'R03': 'REPORTABLE_WITH_VALID_EVIDENCE'}


def test_reportable_sections_refuses_a_non_canonical_section(tmp_path):
    # An adoption approves the contract's own ids; it cannot introduce "R99".
    path, _ = _write(tmp_path, _sections_record(
        {'section_id': 'R99', 'render_status': 'REPORTABLE_WITH_VALID_EVIDENCE',
         'authority_basis': 'Owner decision', 'evidence_hash': HEX}))
    outcome = R.load_adopted_reportable_sections(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason.startswith('SECTION_NOT_CANONICAL')


def test_reportable_sections_refuses_an_unknown_render_status(tmp_path):
    path, _ = _write(tmp_path, _sections_record(
        {'section_id': 'R03', 'render_status': 'DEFINITELY_REPORTABLE',
         'authority_basis': 'Owner decision', 'evidence_hash': HEX}))
    outcome = R.load_adopted_reportable_sections(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason.startswith('RENDER_STATUS_UNRECOGNISED')


def test_reportable_sections_empty_record_is_invalid(tmp_path):
    path, _ = _write(tmp_path, _sections_record(sections=[]))
    outcome = R.load_adopted_reportable_sections(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'REPORTABLE_SECTIONS_EMPTY'


def test_reportable_sections_without_an_act_is_invalid(tmp_path):
    document = _sections_record()
    document.pop('adopted_by')
    path, _ = _write(tmp_path, document)
    outcome = R.load_adopted_reportable_sections(path)
    assert outcome.status == R.RECORD_INVALID
    assert outcome.reason == 'ADOPTION_ACT_NOT_ATTRIBUTED'
