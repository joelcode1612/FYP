"""The two reads ``qg_policy_resolver`` needs, and nothing else.

``qg_policy_resolver`` is deliberately pure: it decides, it does not read. This
module supplies the reads, so the policy logic stays testable with fixtures and
the I/O stays in one place that can be reviewed on its own.

Why a bridge is needed at all
-----------------------------
``m2_bdj_objective_admissions.decision`` stores the owner's verdict, which is
``WORTH_RESEARCHING``. ``build_policy`` compares against ``ADMITTED``, which is
the *state* ``objective_admission.admission_state`` derives from that verdict
plus the record's contents. Two vocabularies, one row.

The bridge below does not upgrade a verdict. It applies the rule the codebase
already applies for exactly this question — ``objective_admission.py``:

    qg_eligible = (record['objective_id'] is not None
                   and record['policy_disposition'] not in CLARIFICATION_PENDING)

So ``WORTH_RESEARCHING`` on its own authorises nothing: a row that binds no fixed
objective, or whose disposition is still pending clarification, is reported as
not admitted and ``build_policy`` refuses it. This module cannot widen the gate;
it can only report the row as the existing rule reads it.

What is still refused after this is wired
-----------------------------------------
``build_policy`` requires ``measurement.scientifically_approved is True``. The
only approved measurement in the authoritative database is
``P1-MEAS-O1-SIMQG`` at ``SYNTHETIC_TEST`` scope, and ``measurement_library``
reports that as ``REUSE_SYNTHETIC`` with ``scientifically_approved: False``. A
real generation therefore still fails, with ``QG_MEASUREMENT_NOT_APPROVED``.
That is the correct answer: a lab-scoped approval must not authorise a question
an entrepreneur will field. Turning a synthetic approval into a production one
is a scientific-review decision, not a wiring defect.
"""
from __future__ import annotations

from sqlalchemy import text

from sitewise.project1 import measurement_library as ml
from sitewise.project1.objective_admission import CLARIFICATION_PENDING
from sitewise.project1.objective_registry import OBJECTIVE_IDS

#: The verdict the column stores. Named rather than inlined so the two
#: vocabularies stay visibly distinct.
OWNER_VERDICT = 'WORTH_RESEARCHING'

#: The state ``build_policy`` expects, composed from the verdict plus the row.
ADMITTED_STATE = 'ADMITTED'


def postgres_admission_loader(engine):
    """A ``load_admission(assessment_id, user_id, objective_id)`` over one engine.

    Reads the newest admission for the triple. Newest, because a re-admission
    after a context rebuild is appended rather than substituted — the same
    reasoning as ``qg_binding.operative_admission``.
    """

    def load(assessment_id, user_id, objective_id):
        if objective_id is None:
            return None
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT admission_id, assessment_id, confirmation_id,
                       confirmation_revision, context_packet_hash, objective_id,
                       actor_user_id, decision, policy_disposition,
                       policy_resolution
                  FROM public.m2_bdj_objective_admissions
                 WHERE assessment_id = :aid
                   AND actor_user_id = :actor
                   AND objective_id  = :oid
                 ORDER BY created_at DESC
                 LIMIT 1
            """), {'aid': str(assessment_id), 'actor': str(user_id),
                   'oid': str(objective_id)}).mappings().one_or_none()
        if row is None:
            return None

        record = dict(row)
        # The same derivation objective_admission performs, applied to the row
        # rather than to a proposal. ``decision`` is renamed to the state the
        # resolver compares against only when the row is eligible under that
        # existing rule; otherwise the stored verdict is passed through and
        # build_policy refuses it with ADMISSION_NOT_ADMITTED.
        binds_fixed_objective = record.get('objective_id') in OBJECTIVE_IDS
        eligible = (binds_fixed_objective
                    and record.get('policy_disposition') not in CLARIFICATION_PENDING)
        return {
            'admission_id': record['admission_id'],
            'assessment_id': record['assessment_id'],
            'confirmation_revision': record['confirmation_revision'],
            'context_packet_hash': record['context_packet_hash'],
            'objective_id': record['objective_id'],
            'actor_user_id': record['actor_user_id'],
            'decision': ADMITTED_STATE if eligible else record['decision'],
            'owner_verdict': record['decision'],
            'policy_disposition': record.get('policy_disposition'),
            # No column records an uncertainty version on this table, so it is
            # reported as empty rather than guessed. research.py compares it
            # against the packet's resolved version and fails closed on a
            # mismatch, which is the behaviour we want for a missing value.
            'objective_version': '',
        }

    return load


def postgres_measurement_resolver(engine, *, stimulus=None):
    """A ``measurement_resolver(assessment_id, objective, packet, actor=...)``.

    Delegates to ``measurement_library.resolve``, which is the only component
    that may say a measurement is approved. Nothing here sets
    ``scientifically_approved``; it is copied from the library's verdict so a
    synthetic-test approval stays ``False`` all the way into the refusal.
    """
    from sitewise.project1.qg_binding import DEFAULT_STIMULUS

    def resolve(assessment_id, objective, packet, *, actor=None):
        objective_id = (objective or {}).get('objective_id')
        if objective_id is None:
            return {}
        store = ml.PostgresMeasurementStore(engine, getattr(actor, 'user_id', None))
        return ml.resolve(
            store, str(objective_id),
            stimulus=dict(stimulus or DEFAULT_STIMULUS),
            supported_formats=ml.CANDIDATE_FORMATS,
            allow_synthetic_test_approval=True)

    return resolve


__all__ = ['ADMITTED_STATE', 'OWNER_VERDICT', 'postgres_admission_loader',
           'postgres_measurement_resolver']
