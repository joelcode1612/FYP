"""The EE-01 authority ladder is derived, never asserted.

Before this, three constants described the same snapshot: ``authority`` in the
snapshot metadata, ``scientific_acceptance`` and ``report_authorization`` in the
metadata projection. All three were fixed strings, so a correctly authorized
production measurement and an empty synthetic replay were described identically.

These tests pin the ladder: a weaker state may never be promoted, and a stronger
state is reachable only when every one of its conditions holds.
"""
from sitewise.services.ee01_measurement_metadata import (
    AUTHORITY_MEASUREMENT_AUTHORIZED,
    AUTHORITY_SYNTHETIC_TEST_ONLY,
    AUTHORITY_UNVERIFIED,
    AUTHORITY_VERIFIED,
    DESIGN_GAPS,
    derive_authority,
)

PRODUCTION = 'PRODUCTION'
PREVIEW = 'ISOLATED_TEST'


def _production(counts=(60, 60, 58, 55), **overrides):
    kwargs = dict(scope=PRODUCTION, origin=None, measurement_authority='AUTHORIZED',
                  counts=counts)
    kwargs.update(overrides)
    return derive_authority(**kwargs)


def test_integrity_failure_is_never_promoted():
    out = _production(integrity_ok=False)
    assert out['authority'] == AUTHORITY_UNVERIFIED
    assert out['gaps'] == ['SNAPSHOT_INTEGRITY_INVALID']
    assert out['reportable'] is False


def test_synthetic_origin_is_test_only_even_with_answers():
    out = _production(origin='SYNTHETIC_TEST')
    assert out['authority'] == AUTHORITY_SYNTHETIC_TEST_ONLY
    assert out['reportable'] is False
    assert out['gaps'] == ['SYNTHETIC_DATA_NOT_REPORTABLE']


def test_preview_scope_is_test_only():
    out = derive_authority(scope=PREVIEW, origin=None,
                           measurement_authority='AUTHORIZED', counts=(60, 60, 60, 60))
    assert out['authority'] == AUTHORITY_SYNTHETIC_TEST_ONLY


def test_contradictory_production_synthetic_origin_is_not_promoted():
    # A PRODUCTION scope claiming a synthetic origin is resolved downward.
    out = _production(origin='SYNTHETIC_TEST')
    assert out['authority'] == AUTHORITY_SYNTHETIC_TEST_ONLY


def test_production_without_a_measurement_event_stays_unverified():
    out = _production(measurement_authority=None)
    assert out['authority'] == AUTHORITY_UNVERIFIED
    assert out['gaps'] == ['MEASUREMENT_AUTHORITY_MISSING']
    assert out['reportable'] is False


def test_authorized_measurement_with_no_valid_response_is_not_verified():
    out = _production(counts=(60, 60, 12, 0))
    assert out['authority'] == AUTHORITY_MEASUREMENT_AUTHORIZED
    assert out['reportable'] is False
    assert 'NO_VALID_SUBSTANTIVE_RESPONSES' in out['gaps']


def test_authorized_measurement_with_responses_is_verified():
    out = _production(counts=(60, 60, 58, 55))
    assert out['authority'] == AUTHORITY_VERIFIED
    assert out['reportable'] is True
    # The design gaps never disappear: they are properties of the instrument.
    assert out['gaps'] == list(DESIGN_GAPS)


def test_status_stands_in_for_counts_when_they_are_not_selected():
    unshown = derive_authority(scope=PRODUCTION, origin=None,
                               measurement_authority='AUTHORIZED',
                               measurement_status='NOT_SHOWN')
    assert unshown['authority'] == AUTHORITY_MEASUREMENT_AUTHORIZED
    assert unshown['counts'] == {'q': None, 's': None, 'a': None, 'v': None}

    withheld = derive_authority(scope=PRODUCTION, origin=None,
                                measurement_authority='AUTHORIZED',
                                measurement_status='WITHHELD_NOT_AUTHORIZED')
    assert withheld['authority'] == AUTHORITY_VERIFIED
    assert withheld['reportable'] is True


def test_no_state_is_reachable_without_its_own_evidence():
    """Every promotion requires its condition; none is granted by default."""
    cases = [
        (_production(integrity_ok=False), AUTHORITY_UNVERIFIED),
        (_production(measurement_authority=None), AUTHORITY_UNVERIFIED),
        (_production(counts=(0, 0, 0, 0)), AUTHORITY_MEASUREMENT_AUTHORIZED),
        (_production(), AUTHORITY_VERIFIED),
    ]
    for out, expected in cases:
        assert out['authority'] == expected
