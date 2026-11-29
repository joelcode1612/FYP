"""One authoritative answer to "whose data is this?", shared by every gate.

Why this module exists
----------------------
Both objective-route gates used to carry ``DATA_CLASS = 'SYNTHETIC_NONHUMAN'``
as a class constant. That was not a safe default: it was a positive claim that
the declarations belong to a synthetic instrument, and it was made for every
assessment, including production ones. A gate that always declares the
safest-sounding class is not a classification -- it is a constant that hides the
real one, and it let genuine entrepreneur declarations be recorded as synthetic.

The class is derived here from the two facts that already own it:

* the instrument's ``approval_state`` -- ``AUTHORIZED`` is the production
  instrument; ``PROPOSED_NOT_AUTHORIZED`` is a candidate usable only inside an
  explicit synthetic scope;
* ``instrument_authorization.synthetic_scope_active()`` -- true only when an
  operator has named a scope *and* the configured target is a disposable
  database on a non-default port. That function is reused rather than
  re-implemented, so there is one definition of "synthetic scope" in the
  codebase.

The genuine class is **not** a new spelling invented here. It is
``real_data_authorization.REAL_DATA_CLASS`` (``ENTREPRENEUR_DECLARED``), the
constant the findings path already treats as authoritative (DD-136) and the one
``m2v2_projection`` already stamps on every declaration as ``trust_class``. One
vocabulary, two callers, so a genuine packet cannot be described two ways
depending on which route sent it.

What this module deliberately does not do
-----------------------------------------
It does not invent a third state and it does not guess. An absent instrument, an
unrecognised ``approval_state``, or a candidate instrument whose synthetic scope
is not active all yield **no classification**, and the caller fails closed with
``DATA_CLASSIFICATION_UNESTABLISHED``. "We could not tell" must never be
recorded as "we decided it was synthetic": that substitution is exactly the
defect this module replaces.

It does not reclassify history. Rows already written keep the class they were
written with; nothing here rewrites them.
"""
from __future__ import annotations

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.real_data_authorization import REAL_DATA_CLASS

#: Declarations belonging to a synthetic instrument used inside an explicit,
#: operator-named synthetic scope on a disposable target.
SYNTHETIC = 'SYNTHETIC_NONHUMAN'

#: Declarations made by the entrepreneur about their own real business, under a
#: production-authorised instrument. Disclosing these externally needs the
#: real-data authorization, exactly as the findings route already requires.
#: Aliased, never re-spelled: see the module docstring.
GENUINE = REAL_DATA_CLASS

#: The only two classes a dispatch may carry.
CLASSES = (SYNTHETIC, GENUINE)

UNESTABLISHED = 'DATA_CLASSIFICATION_UNESTABLISHED'


def _classify(approval_state) -> str:
    """The class an instrument in this state must be recorded under."""
    from sitewise.services.instrument_authorization import (
        AUTHORIZED, SYNTHETIC_STATES, synthetic_scope_active)

    if approval_state == AUTHORIZED:
        return GENUINE
    if approval_state in SYNTHETIC_STATES:
        if synthetic_scope_active():
            return SYNTHETIC
        # A candidate instrument outside an active synthetic scope is not usable
        # at all, so it has no class to record.
        raise WorkflowHeld(UNESTABLISHED)
    raise WorkflowHeld(UNESTABLISHED)


def for_instrument(instrument: dict | None) -> str:
    """Class for an instrument **row** (``approval_state``).

    Raises rather than defaults. A caller that cannot establish the class has no
    business dispatching entrepreneur declarations anywhere.
    """
    if not isinstance(instrument, dict):
        raise WorkflowHeld(UNESTABLISHED)
    return _classify(instrument.get('approval_state'))


def for_packet(packet: dict | None) -> str:
    """Class for a built packet, read from its own ``instrument_authorization``.

    The projection states the instrument's state in-band as ``state`` (see
    ``m2v2_projection``), so a dispatch can be classified from the exact packet
    it is about to send instead of re-reading the instrument. A packet without a
    state is unestablished, never synthetic.
    """
    if not isinstance(packet, dict):
        raise WorkflowHeld(UNESTABLISHED)
    block = packet.get('instrument_authorization')
    if not isinstance(block, dict):
        raise WorkflowHeld(UNESTABLISHED)
    return _classify(block.get('state'))


def for_source(packet: dict | None) -> str:
    """Class for a built source packet of either M2 family.

    The two families state their authority differently, so this is the one place
    that knows both:

    * the M2 V2 projection carries ``instrument_authorization.state`` in band;
    * the M2 V1 projection carries no such block, but it refuses to build a
      packet at all unless the instrument is ``AUTHORIZED``
      (``projection.py``), so a packet that exists is genuine by construction.

    A packet from neither family is unestablished. This is a derivation, not a
    default: nothing here answers SYNTHETIC for a source it does not recognise,
    which is the substitution this module exists to remove.
    """
    from sitewise.project1.m2v2_projection import M2V1_SCHEMA_VERSION, SCHEMA_VERSION

    if not isinstance(packet, dict):
        raise WorkflowHeld(UNESTABLISHED)
    schema = packet.get('schema_version')
    if schema == SCHEMA_VERSION:
        return for_packet(packet)
    if schema == M2V1_SCHEMA_VERSION:
        return GENUINE
    raise WorkflowHeld(UNESTABLISHED)


def require_declared(data_class) -> str:
    """Validate a class that a caller supplies instead of deriving one.

    Used where the class has already been derived upstream and only needs to be
    re-checked, so the vocabulary is enforced in one place.
    """
    if data_class not in CLASSES:
        raise WorkflowHeld(UNESTABLISHED)
    return data_class


__all__ = ['CLASSES', 'GENUINE', 'SYNTHETIC', 'UNESTABLISHED',
           'for_instrument', 'for_packet', 'for_source', 'require_declared']
