"""The one interim testing policy for Stage 3-5 enforcement (CP-TEMP-01..07).

Why a module instead of scattered bypasses
------------------------------------------
The owner asked for the Stage 3-5 completion rules to be *suspended* for
controlled Customer Questionnaire testing while their implementations, contracts
and history stay intact. The dangerous way to do that is a handful of
`if testing: pass` edits in each gate: they are invisible to a reviewer, they
drift apart, and nobody can tell an interim test release from a production one.

This module is the single place that answers "is enforcement on?" and "may a
TEST ONLY instrument be published?". Every gate that defers calls it, so the
answer cannot differ between them, and the registry below is the audit record of
exactly what is deferred and what would bring it back.

Two independent switches
------------------------
``deferred``           enforcement of the listed completion rules is not applied.
``test_publication``   a release may be created and labelled TEST ONLY.

They are separate on purpose. Deferring completion must not by itself authorize
a release; authorizing a test release must not silently complete a stage.

Fail-closed and non-production
------------------------------
The policy is inactive unless the deployment opts in explicitly
(``PROJECT1_INTERIM_TESTING=1``). It refuses to activate when the environment
looks like production, so an interim test policy cannot become the production
publication policy by being left switched on. Nothing here marks an assessment
complete, and no function in this module writes to the database.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

#: Bumped when the deferred set or its semantics change. Recorded in every
#: payload that reports a deferred verdict, so a reader can tell which policy
#: produced the answer.
POLICY_VERSION = 'project1-interim-testing/1'

#: The explicit opt-in. Absent or not "1" means the policy is inert and every
#: gate behaves exactly as it did before this module existed.
ENABLE_ENV = 'PROJECT1_INTERIM_TESTING'

#: Environments in which the policy must never activate, whatever the flag says.
PRODUCTION_MARKERS = ('production', 'prod', 'live')

#: Marker carried by a test release so it can never be mistaken for a fielded
#: instrument. Also written into the release title/version by the publisher.
TEST_RELEASE_MARKER = 'TEST ONLY'

#: Status words a deferred requirement may report. Neither means "satisfied".
DEFERRED = 'DEFERRED'
NOT_ENFORCED = 'NOT_ENFORCED'


@dataclass(frozen=True)
class DeferredRequirement:
    """One suspended rule, with what it would take to bring it back.

    The fields are the owner's CP-TEMP-07 list, in the same order, so the record
    can be checked against the instruction without a mapping table.
    """

    identifier: str
    contract: str
    status: str
    reason: str
    affected: tuple[str, ...]
    reactivation: str
    regression_tests: tuple[str, ...]


#: CP-TEMP-01. Every entry names a rule that still exists in the codebase and is
#: still evaluated; only its *enforcement* as a stage gate is suspended.
DEFERRED_REQUIREMENTS: tuple[DeferredRequirement, ...] = (
    DeferredRequirement(
        identifier='CP-TEMP-01/T3',
        contract='sitewise-stage3-completion/3',
        status=DEFERRED,
        reason='Stage 3 completion is not finalised; its predicates would block '
               'the Customer Questionnaire test workflow.',
        affected=('services/stage3_completion.py',
                  'services/assessment_progress.py',
                  'services/assessment_workflow_readiness.py'),
        reactivation='Owner finalises T3-04/T3-05/T3-06 wording; set '
                     f'{ENABLE_ENV}=0 and confirm stage 3 reports COMPLETE only '
                     'from stored evidence.',
        regression_tests=('tests/project1/test_stage3_completion.py',),
    ),
    DeferredRequirement(
        identifier='CP-TEMP-01/S4',
        contract='STAGE_4_RULE',
        status=DEFERRED,
        reason='Stage 4 completion (per-objective coverage and composition '
               'validity) is not finalised.',
        affected=('services/assessment_progress.py',
                  'services/questionnaire_composition.py'),
        reactivation='Owner finalises the coverage rule; re-enable and confirm '
                     'a partially covered stage reports BLOCKED, not COMPLETE.',
        regression_tests=('tests/project1/test_stage_progress_rules.py',),
    ),
    DeferredRequirement(
        identifier='CP-TEMP-01/CVG',
        contract='sitewise-question-coverage/2',
        status=DEFERRED,
        reason='Coverage is used only as a stage-completion restriction here; '
               'its readback stays available as evidence.',
        affected=('services/assessment_progress.py',),
        reactivation='Reactivate together with STAGE_4_RULE.',
        regression_tests=('tests/project1/test_stage_progress_rules.py',),
    ),
    DeferredRequirement(
        identifier='CP-TEMP-01/S5',
        contract='sitewise-stage5-completion/1',
        status=DEFERRED,
        reason='Stage 5 completion predicates depend on the deferred Stage 3/4 '
               'verdicts.',
        affected=('services/stage5_completion.py',
                  'services/assessment_progress.py'),
        reactivation='Reactivate after Stage 3/4 are finalised and adopted.',
        regression_tests=('tests/project1/test_stage5_completion.py',),
    ),
    DeferredRequirement(
        identifier='CP-TEMP-01/SCI',
        contract='scientific admission completion requirement',
        status=NOT_ENFORCED,
        reason='Scientific admission is not a finalised completion requirement '
               'and is not used to gate testing.',
        affected=('project1/questionnaire_readiness.py',),
        reactivation='Owner records the scientific admission decision; the '
                     'requirement is then enforced from the record, never a '
                     'constant.',
        regression_tests=('tests/project1/test_questionnaire_readiness.py',),
    ),
    DeferredRequirement(
        identifier='CP-TEMP-01/PUB',
        contract='publication-readiness indicator',
        status=NOT_ENFORCED,
        reason='Publication readiness is reported as an indicator only; it does '
               'not gate a TEST ONLY release.',
        affected=('api/v1/project1_stage5_composed.py',
                  'services/cq_publication_service.py'),
        reactivation='Owner finalises release authorization; readiness must then '
                     'read that record instead of the interim policy.',
        regression_tests=('tests/project1/test_cq_publication.py',),
    ),
)


def _flag(name: str) -> bool:
    return (os.environ.get(name) or '').strip() == '1'


def _looks_like_production() -> bool:
    environment = (os.environ.get('PROJECT1_ENVIRONMENT')
                   or os.environ.get('ENVIRONMENT') or '').strip().lower()
    return environment in PRODUCTION_MARKERS


def active() -> bool:
    """True only when explicitly opted in and not in a production environment."""
    return _flag(ENABLE_ENV) and not _looks_like_production()


def completion_enforced() -> bool:
    """Whether the Stage 3-5 completion predicates gate navigation/publication."""
    return not active()


def test_publication_allowed() -> bool:
    """Whether a TEST ONLY release may be created.

    Requires the policy *and* its own explicit switch, so deferring completion
    alone can never authorize a release.
    """
    return active() and _flag('PROJECT1_INTERIM_TEST_PUBLICATION')


def deferral_report() -> dict:
    """The machine-readable registry, for the payload and for the owner's review."""
    return {
        'policy_version': POLICY_VERSION,
        'active': active(),
        'completion_enforced': completion_enforced(),
        'test_publication_allowed': test_publication_allowed(),
        'test_release_marker': TEST_RELEASE_MARKER,
        'deferred': [
            {
                'identifier': item.identifier,
                'contract': item.contract,
                'status': item.status,
                'reason': item.reason,
                'affected': list(item.affected),
                'reactivation': item.reactivation,
                'regression_tests': list(item.regression_tests),
            }
            for item in DEFERRED_REQUIREMENTS
        ],
    }


def reason_for(code: str) -> str:
    """The status word a deferred predicate reports instead of satisfied."""
    return DEFERRED if completion_enforced() is False else code
