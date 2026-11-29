"""Which prior findings may inform objective generation, and in what form.

Why this exists
---------------
Findings and objectives are separate outputs. A finding states an uncertainty;
an objective states a piece of research. Turning every finding into an objective
would manufacture research nobody asked for, and the owner forbade exactly that
("do not automatically transform every BDJ finding into a research objective").
Ignoring findings entirely is the other extreme: a customer-research finding is
the single best evidence that a research objective is warranted, and it was
being thrown away.

So the intake is narrow and one-directional:

* the **server** selects, by disposition. Only ``CUSTOMER_RESEARCH`` is eligible,
  because that is the only disposition whose subject matter *is* a research
  objective. ``ENTREPRENEUR_CLARIFICATION`` is resolved by asking the
  entrepreneur, ``EXTERNAL_EVIDENCE_REQUIRED`` by material outside a
  questionnaire, ``EXISTING_RESEARCH_COVERAGE`` is already done, and
  ``NO_FURTHER_ACTION`` needs nothing. None of them is research.
* the server **projects** a bounded shape. The model sees the attribute, the
  uncertainty, why a decision depends on it, and the finding's label. It does
  not see the justification or the next action, which are the reviewer's prose.
* the material is **candidate**, and labelled as such in band. A finding is
  ``CANDIDATE_ONLY`` by contract; handing it to another model must not upgrade
  it to an established fact. The model may ignore all of it, and a zero-objective
  outcome stays valid.

What this is not
----------------
* It is not a mapping. No finding is converted into an objective, a construct or
  a measurement; the model still authors every proposal and the existing
  validation still decides whether it is admissible.
* It is not inside a governed fingerprint. It is added to the *model-facing*
  packet only, after ``source_fingerprint`` has been computed and carried as a
  value -- the same position ``rule_catalogue`` and ``research_coverage`` hold.
* It does not couple generation to a positive finding. With no eligible finding
  the field carries an empty list and the arm runs exactly as before.
"""
from __future__ import annotations

from sitewise.project1.contracts import WorkflowHeld

FIELD = 'prior_findings'
CONTRACT_VERSION = 'P1-PRIOR-FINDINGS-1.0'

#: The only disposition whose subject matter is a research objective.
ELIGIBLE_DISPOSITIONS = ('CUSTOMER_RESEARCH',)

#: A cap, not a target. More than this in one prompt is repetition, and the
#: packet is paid for on every call.
MAX_FINDINGS = 8

#: Stated in-band so the model reads these as candidate observations.
NOTE = ('Candidate findings from an earlier review of this assessment. Each is a '
        'candidate observation, not an objective and not an established fact. '
        'Propose an objective only where the declarations themselves support it; '
        'proposing none is a valid outcome.')

#: The fields the model may see. Deliberately excludes ``justification``,
#: ``counterargument`` and ``next_action``: those are the reviewer's argument,
#: and an objective authored from another model's argument is not independent.
PROJECTED = ('rule_id', 'business_attribute', 'nature_of_uncertainty',
             'decision_relevance')


def project(finding: dict) -> dict:
    """One bounded entry. Missing fields stay absent rather than becoming ''."""
    row = {}
    for key in PROJECTED:
        value = finding.get(key)
        if value is None:
            continue
        text = ' '.join(str(value).split())
        if text:
            row[key] = text
    if not row.get('rule_id'):
        # Without a label the entry cannot be attributed back to the finding it
        # came from, so it cannot be reviewed or withdrawn.
        raise WorkflowHeld('PRIOR_FINDING_LABEL_REQUIRED')
    return row


def select(findings) -> list[dict]:
    """The eligible findings, in the order given, capped."""
    chosen: list[dict] = []
    for finding in findings or ():
        if not isinstance(finding, dict):
            raise WorkflowHeld('PRIOR_FINDING_INVALID')
        if finding.get('disposition') not in ELIGIBLE_DISPOSITIONS:
            continue
        chosen.append(project(finding))
        if len(chosen) == MAX_FINDINGS:
            break
    return chosen


def build(findings=()) -> dict:
    """The one shape the packet carries, whether or not anything was selected."""
    selected = select(findings)
    return {
        'contract_version': CONTRACT_VERSION,
        'findings': selected,
        'note': NOTE,
    }


__all__ = ['FIELD', 'CONTRACT_VERSION', 'ELIGIBLE_DISPOSITIONS', 'MAX_FINDINGS',
           'NOTE', 'PROJECTED', 'build', 'project', 'select']
