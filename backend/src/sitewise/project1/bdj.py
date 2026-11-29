"""Five bounded checkpoints. No rule adoption, factual acceptance or M2 writes."""
from importlib import import_module
from pathlib import Path
import hashlib

from pydantic import ValidationError

from sitewise.project1.contracts import (BDJOutput, DISPOSITIONS, POLICY_RULES_V1,
                                        WorkflowHeld, digest, no_authority)
from sitewise.project1 import research_coverage
from sitewise.project1 import validation_diagnostics
from sitewise.project1.projection import verify_projection
from sitewise.core.exceptions import ConflictError, NotFoundError


def verify_source(packet: dict):
    """Verify a projection under its own contract and return that contract.

    The two M2 source families have different membership rules — eleven M2 V1
    items with four exclusions versus nineteen M2 V2 items with none — so a
    single verifier would either reject a valid V2 packet or accept a V2 packet
    that is missing items. The schema string is the discriminator, and an
    unknown one is refused rather than guessed.
    """
    from sitewise.project1.m2v2_projection import (
        M2V2_CONTRACT, resolve_source_contract, verify_m2v2_projection)

    contract = resolve_source_contract(packet.get('schema_version'))
    if contract == M2V2_CONTRACT:
        verify_m2v2_projection(packet)
    else:
        verify_projection(packet)
    return contract

RULE_MODULES = {
    'BDJ-EXPLICIT-FORMAT-0.1-CANDIDATE': 'sitewise.domain.bdj_rules',
    'BDJ-RULESET-0.2-CAND': 'sitewise.domain.bdj_candidate_rules',
    # ADOPTED 2026-11-21 on explicit owner direction ("update step 4 to my code
    # and verify"). NOT byte-identical to the CP13 proposal artefact: this module
    # is that artefact plus a declared SUPPORTED_INSTRUMENT_VERSIONS tuple, so
    # the two carry different SHA-256 values by design and are pinned separately
    # (.env PROJECT1_RULES_SHA256 here; SYNTHETIC_M2V1_RULESET_SHA256 below for
    # the trial gate). Verified 2026-11-21: with CRLF normalised the only
    # difference is those six appended lines. Do not "fix" one hash to the other.
    # This entry is what load_rules() treats as adoption — removing it reverts
    # immediately. NOTE: supersedes the S1/A1/P1 "synthetic trial only" scoping.
    'BDJ-M2V1-IG-0.1-PROP': 'sitewise.project1.rules.bdj_m2v1_ig_proposal',
    # 'BDJ-RULESET-0.3-M2V1-CAND' was authored and RETIRED on 2026-11-17. It
    # re-keyed the 0.2 catalogue onto M2V1 item keys, but its one executable
    # rule (SERVICE_FORMAT_EXPLICIT_CONFLICT over M2V1-02 + M2V1-07) restates the
    # M2V1_DELIVERY_WITH_ON_PREMISE_OCCASION objection that D02 rejected and the
    # Owner re-affirmed the same day. Retirement is not bypassable: load_rules()
    # refuses this version even with a correct hash and a valid receipt.
    # See src/sitewise/domain/bdj_candidate_rules_m2v1.py.
    # 'BDJ-M2V1-0.1-CAND' was RETIRED on 2026-11-17 (D02 decision). On review,
    # none of its four rules is a contradiction: they are planning uncertainty or
    # a research-clarification requirement, and every genuine M2V1 cross-item
    # contradiction is already prevented at write time by validate_m2_answer.
    # The module is kept for evidence but is no longer loadable, so no adoption
    # receipt can activate a ruleset that cannot legitimately emit SOURCE_CONFLICT.
    # See docs/cp00_integration/PROJECT1_D02_RULESET_RETIREMENT_DECISION_20261117.md
    # ADOPTED 2026-11-27 on explicit owner direction: replace Approach B with an
    # expanded deterministic Approach A. This is a NEW mechanism, not a
    # reactivation of the seven literal information-gap rules in
    # bdj_m2v2_ig_proposal.py: those fire on the tokens UNDECIDED/UNKNOWN/
    # NOT_DECIDED/PRICE_NOT_DECIDED/UNSURE and are blind to what an option code
    # means, while this catalogue derives findings from the instrument's own
    # option semantics (e.g. that M2V2-16 OTHER means no specific feature was
    # named, or that M2V2-18 NOT_ESTABLISHED is an unestablished hypothesis).
    # Registration here is still not adoption: load_rules() requires the pinned
    # SHA-256 and an adoption receipt before the module can run.
    'BDJ-M2V2-A-2.0': 'sitewise.project1.rules.bdj_m2v2_expanded_a',
}

# The Owner's conditional decision applies only to this exact historical
# artifact in the separately guarded synthetic trial, never to load_rules().
SYNTHETIC_M2V1_RULESET = 'BDJ-M2V1-IG-0.1-PROP'
SYNTHETIC_M2V1_RULESET_SHA256 = 'bd8d345965eae37e7861e0199ca0516c41bcbcef0a64b34d2bdf8bc9681b14e8'


def load_rules(version: str, expected_sha256: str, adoption_receipt: str):
    if version not in RULE_MODULES or not adoption_receipt:
        raise WorkflowHeld('BDJ_RULE_ADOPTION_REQUIRED')
    module = import_module(RULE_MODULES[version])
    # CRLF-normalised, for the same reason as ``ruleset_resolver.resolve_ruleset``:
    # the digest must identify the ruleset's content, not the checkout's
    # line-ending policy.
    source = Path(module.__file__).read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(source).hexdigest() != expected_sha256:
        raise WorkflowHeld('BDJ_RULE_FINGERPRINT_MISMATCH')
    return module


def _declared_strings(values):
    """Every string leaf a quote may legitimately be copied from.

    Scalars pass through; a dict contributes its values (not its keys); a list
    contributes its elements. Structured numbers and booleans are deliberately
    not stringified, so a quote cannot be manufactured from a rendered form that
    was never declared.

    The walk is recursive because a composite answer can nest a list of records:
    M2V2-17 is ``{'segments': [{'group': 'VISITORS'}]}`` and M2V2-13 is
    ``{'categories': [...], 'products': [{'name': ..., 'category': ...}]}``. A
    one-level walk could not reach those leaves, so every finding that quoted a
    segment or a product was refused as ``BDJ_SOURCE_QUOTE_INVALID`` even though
    the value was plainly declared -- the same defect class as DD-011, one level
    deeper. Recursing only admits leaves that were actually declared; it cannot
    admit a key, a label, or a rendered number.
    """
    stack = list(values)
    while stack:
        value = stack.pop(0)
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, (list, tuple)):
            stack.extend(value)


def _instrument_key_prefix(instrument_version) -> str:
    """The item-key prefix this instrument's references must carry.

    The previous check was ``startswith("M2V1-") != (instrument == M2V1)``,
    which only separated M2V1 from "everything else": an M2V2 packet could cite
    a key with no recognised prefix and pass the prefix test. Requiring the
    instrument's own prefix makes the check per-instrument.

    A packet whose label is neither registered version keeps the original
    ``M2-`` namespace. Historical packets carry legacy labels and must still be
    re-readable; refusing them here would rewrite history rather than validate
    it, and an unregistered instrument is already refused earlier by
    ``require_supported_instrument`` and ``expected_projection_schema``.
    """
    family = str(instrument_version or '').split('-')[0]
    if family == 'M2V1':
        return 'M2V1-'
    if family == 'M2V2':
        return 'M2V2-'
    return 'M2-'


def validate_candidates(raw, packet: dict, allowed_rules: set[str],
                        policy: str = POLICY_RULES_V1, *,
                        coverage_ids: frozenset[str] = frozenset()) -> BDJOutput:
    """Exact references and quoted source spans; existence is not semantic proof.

    Two policies, one structural floor. Every finding, under either policy, must
    cite an existing ANSWERED declaration of this revision with an exact quoted
    span -- that is the source-grounding control and it does not relax.

    What differs is the vocabulary test:

    * ``RULES_V1``: the finding's ``rule_id`` must be one the deterministic
      detector fired, so the model cannot invent an identifier.
    * ``APPROACH_B``: there is no catalogue to copy from. Instead the finding
      must declare one of the five supported categories, a disposition, and the
      four grounding statements. A model label is expected here and is not a
      defect; the grounding and the category are what keep it honest.
    * ``EXPANDED_A``: both of the above. The catalogue is the findings source and
      is pinned by digest, so the identifier test still applies; the five
      categories, the disposition and the four grounding statements still apply
      too, because a deterministic finding is not thereby a self-justifying one.

    ``coverage_ids`` is the set of coverage entries the model was actually
    shown. It is the only part of an Approach B judgement the server can check
    without re-judging the business question, and it is checked for exactly one
    disposition: ``EXISTING_RESEARCH_COVERAGE`` dismisses a finding by asserting
    the work is already done, so the finding must name the entry it relies on
    and that entry must be one the model was given. The other four dispositions
    ask for work rather than dismissing it, and no server-side list can confirm
    or refute them.
    """
    from sitewise.project1 import bdj_policy

    result = BDJOutput.model_validate(raw)
    sources = {d['item_key']: d for d in packet['declarations']}
    expected_prefix = _instrument_key_prefix(packet.get('instrument_version'))
    approach_b = bdj_policy.is_approach_b(policy)
    # ``EXPANDED_A`` is the one policy that needs *both* tests. Its findings must
    # come from the pinned deterministic catalogue -- so the vocabulary test is
    # real and an invented rule id still dies on BDJ_RULE_NOT_REGISTERED -- and
    # they must still carry a category, a disposition and the four grounding
    # statements. Approach B has no catalogue to check against; RULES_V1 has no
    # dispositions to check. Neither is relaxed by adding this third case.
    expanded_a = bdj_policy.is_expanded_a(policy)
    seen = set()
    labels = set()
    for issue in result.issues:
        if approach_b:
            _require_approach_b_grounding(issue, labels, coverage_ids)
        else:
            if issue.rule_id not in allowed_rules:
                raise WorkflowHeld('BDJ_RULE_NOT_REGISTERED')
            if expanded_a:
                _require_approach_b_grounding(issue, labels, coverage_ids)
        for ref in issue.source_refs:
            if not ref.item_key.startswith(expected_prefix):
                raise WorkflowHeld("BDJ_INSTRUMENT_REFERENCE_MISMATCH")
            source = sources.get(ref.item_key)
            if (not source or source['answer_state'] != 'ANSWERED' or
                    source['answer_revision_id'] != ref.answer_revision_id or
                    source['item_version_id'] != ref.item_version_id):
                raise WorkflowHeld('BDJ_SOURCE_REFERENCE_INVALID')
            values = source['value'] if isinstance(source['value'], list) else [source['value']]
            # A COMPOSITE answer is a dict (e.g. {'decision': 'PRICE_NOT_DECIDED'}).
            # Testing `quote in dict` compares against the KEYS, so no composite
            # quote could ever match and every M2V2-12..19 finding was refused
            # (DD-011). A quote must still be an exact substring of a declared
            # string leaf - never of the question, never of a rendered label.
            if not any(ref.quote in declared for declared in _declared_strings(values)):
                raise WorkflowHeld('BDJ_SOURCE_QUOTE_INVALID')
        if issue.kind == 'SOURCE_CONFLICT' and len({r.item_key for r in issue.source_refs}) < 2:
            raise WorkflowHeld('BDJ_CONFLICT_REQUIRES_TWO_SOURCES')
        if issue.kind == 'POTENTIAL_INCONSISTENCY' and \
                len({r.item_key for r in issue.source_refs}) < 2:
            # An inconsistency needs two statements to be inconsistent with each
            # other. One declaration contradicting itself is a different, rarer
            # case and must be reported as ambiguity, not as a cross-source
            # conflict, or the two categories stop meaning different things.
            raise WorkflowHeld('BDJ_CONFLICT_REQUIRES_TWO_SOURCES')
        signature = digest(issue.model_dump())
        if signature in seen:
            raise WorkflowHeld('BDJ_DUPLICATE_CANDIDATE')
        seen.add(signature)
    return result


def _require_approach_b_grounding(issue, labels: set,
                                  coverage_ids: frozenset[str]) -> None:
    """The Approach B terms, checked one at a time so the refusal is specific."""
    from sitewise.project1.contracts import FINDING_KINDS_APPROACH_B
    if issue.kind not in FINDING_KINDS_APPROACH_B:
        raise WorkflowHeld('BDJ_FINDING_CATEGORY_UNSUPPORTED')
    if issue.disposition is None:
        raise WorkflowHeld('BDJ_FINDING_DISPOSITION_REQUIRED')
    for field in ('business_attribute', 'nature_of_uncertainty',
                  'evidence_limitations', 'decision_relevance'):
        if not getattr(issue, field):
            # A finding without these is an assertion, not an evidenced
            # uncertainty: it cannot say what it is about, what is unknown, what
            # the evidence cannot show, or why a decision depends on it.
            raise WorkflowHeld('BDJ_FINDING_GROUNDING_INCOMPLETE')
    if issue.disposition == 'EXISTING_RESEARCH_COVERAGE':
        # A dismissal, so it carries the burden of proof. An entry the server
        # never supplied is refused for the same reason an invented rule id is
        # under RULES_V1: it would let the model close a finding by pointing at
        # material that does not exist.
        if not issue.covered_by:
            raise WorkflowHeld('BDJ_COVERAGE_REFERENCE_REQUIRED')
        if issue.covered_by not in coverage_ids:
            raise WorkflowHeld('BDJ_COVERAGE_REFERENCE_INVALID')
    if issue.rule_id in labels:
        raise WorkflowHeld('BDJ_DUPLICATE_CANDIDATE')
    labels.add(issue.rule_id)


def _refused_objectives(raw, limit: int = 3) -> list[dict]:
    """The objectives a refused response proposed, bounded and sanitised.

    A validation refusal used to discard the model's output entirely: the
    exception names a code, ``bdj_raw_responses`` is not written on this path,
    and the route recorded only that code. The owner was therefore told
    "validation refused" with no way to learn *what* was refused or why (DD-212).

    This keeps the sentence and the cited item keys -- never a value, never a
    provider body -- so a refusal can be explained and, where the contract
    permits, not repeated. Bounded so a hostile or runaway response cannot turn
    a diagnostic into a payload.
    """
    if not isinstance(raw, dict):
        return []
    recommendations = raw.get('recommendations')
    if not isinstance(recommendations, list):
        return []
    out = []
    for rec in recommendations[:limit]:
        if not isinstance(rec, dict):
            continue
        text = rec.get('research_objective')
        if not isinstance(text, str) or not text.strip():
            continue
        refs = rec.get('source_refs')
        keys = []
        if isinstance(refs, list):
            for ref in refs[:8]:
                key = ref.get('item_key') if isinstance(ref, dict) else None
                if isinstance(key, str) and key.strip():
                    keys.append(key.strip())
        out.append({
            'research_objective': text.strip()[:500],
            'recommendation_status': rec.get('recommendation_status'),
            'source_item_keys': keys,
        })
    return out


class BDJEngine:
    def __init__(self, rules=None, model_runner=None):
        self.rules, self.model_runner = rules, model_runner

    def prepare_discovery_trial(self, packet, *, item_definitions, recheck_current, inventory_envelope=None,
                                registered_disclosure=None):
        """Build an isolated trial input; no provider call or approval is implied."""
        from sitewise.project1.bdj_discovery_candidate import validate_information_gap_trial_v101
        version = getattr(self.rules, 'RULE_VERSION', None)
        classified = packet.get('data_class') == 'SYNTHETIC_NONHUMAN'
        if registered_disclosure is not None:
            from sitewise.project1.disclosure import RegisteredSyntheticBdjDisclosure
            from sitewise.project1.synthetic_trial_registry import PrivateSyntheticTrialRegistry
            from sitewise.project1.provider import ENDPOINT, MODEL
            if (not isinstance(registered_disclosure, RegisteredSyntheticBdjDisclosure) or
                    not isinstance(registered_disclosure.registry, PrivateSyntheticTrialRegistry)):
                raise WorkflowHeld('BDJ_TRIAL_AUTHORITY_COMPOSITION_REQUIRED')
            registered_disclosure.require_current('BDJ', packet, ENDPOINT, MODEL)
            classified = True
        if (self.rules is None or version not in
                {'BDJ-M2V1-IG-TEST-1.0.1', SYNTHETIC_M2V1_RULESET} or
                not classified):
            raise WorkflowHeld('BDJ_TRIAL_SCOPE_REQUIRED')
        if version == SYNTHETIC_M2V1_RULESET:
            try:
                actual_hash = hashlib.sha256(Path(self.rules.__file__).read_bytes()).hexdigest()
            except (AttributeError, OSError):
                raise WorkflowHeld('BDJ_TRIAL_RULE_ARTIFACT_UNAVAILABLE') from None
            if actual_hash != SYNTHETIC_M2V1_RULESET_SHA256:
                raise WorkflowHeld('BDJ_TRIAL_RULE_ARTIFACT_MISMATCH')
        fingerprint = recheck_current()
        empty = {'contract_version':'bdj-discovery-output/1-candidate',
                 'issues':[], 'overall_note':'Source preflight only.'}
        validate_information_gap_trial_v101(empty, packet, item_definitions,
                                             current_source_fingerprint=fingerprint)
        answers = {d['item_key']: {'id': d['answer_revision_id'],
                   'answer_state': d['answer_state'], 'value_json': d['value']}
                   for d in packet['declarations']}
        proposals = self.rules.evaluate_candidate_issues(answers)
        triggered = {row['rule_id'] for row in proposals}
        catalogue = [row for row in self.rules.RULE_CATALOGUE if row['rule_id'] in triggered]
        model_packet = {**packet, 'rule_catalogue': catalogue}
        if inventory_envelope is not None:
            from sitewise.project1.projection import verify_bdj_inventory
            verify_bdj_inventory(inventory_envelope, item_definitions=item_definitions)
            if inventory_envelope['projection'] != packet:
                raise WorkflowHeld('BDJ_TRIAL_INVENTORY_SOURCE_MISMATCH')
            # The source fingerprint retains its historical meaning. The
            # separately hashed inventory is also covered by the exact provider
            # body digest in RegisteredSyntheticBdjDisclosure.require_request.
            model_packet['item_inventory'] = inventory_envelope['item_inventory']
        return model_packet, triggered

    def review_discovery_trial(self, packet, *, item_definitions, recheck_current, inventory_envelope=None):
        """Isolated candidate path; caller owns authorization and source binding.

        Never selected by the production route. A configured runner still must
        enforce the existing disclosure and attempt ledger before dispatch.
        """
        from sitewise.project1.bdj_discovery_candidate import (
            DiscoveryOutputCandidate, validate_information_gap_trial_v101)
        if self.model_runner is None:
            raise WorkflowHeld('BDJ_TRIAL_SCOPE_REQUIRED')
        model_packet, triggered = self.prepare_discovery_trial(
            packet, item_definitions=item_definitions, recheck_current=recheck_current,
            inventory_envelope=inventory_envelope,
            registered_disclosure=(self.model_runner.disclosure if
                type(getattr(self.model_runner, 'disclosure', None)).__name__ == 'RegisteredSyntheticBdjDisclosure'
                else None))
        raw = self.model_runner('BDJ', model_packet, DiscoveryOutputCandidate)
        verified = validate_information_gap_trial_v101(raw, packet, item_definitions,
            current_source_fingerprint=recheck_current())
        if any(issue.rule_id not in triggered for issue in verified.issues):
            raise WorkflowHeld('BDJ_TRIAL_RULE_NOT_TRIGGERED')
        # A shared rule identifier can cover several item codes. The selected
        # artifact may intentionally exclude some of them; accepting only the
        # identifier would let a model cite an excluded answer whenever that
        # rule fired for a different item. Bind each finding to the actual
        # detector's rule AND exact answer-revision set.
        answers = {d['item_key']: {'id': d['answer_revision_id'],
                   'answer_state': d['answer_state'], 'value_json': d['value']}
                   for d in packet['declarations']}
        permitted = {(p['rule_id'], frozenset(map(str, p['source_answer_ids'])))
                     for p in self.rules.evaluate_candidate_issues(answers)}
        for issue in verified.issues:
            identity = (issue.rule_id, frozenset(str(ref.answer_revision_id) for ref in issue.source_refs))
            if identity not in permitted:
                raise WorkflowHeld('BDJ_TRIAL_RULE_SOURCE_NOT_TRIGGERED')
        return self._result(packet, [{'checkpoint': 1, 'name': 'Synthetic trial source',
                            'outcome': 'verified'}, {'checkpoint': 2,
                            'name': 'Candidate validation', 'outcome': 'checked'}],
                            [issue.model_dump() for issue in verified.issues], 'reviewed',
                            policy=POLICY_RULES_V1)

    def propose_objectives(self, packet: dict, *, recheck_current, context_packet: dict,
                           context_id: str, model_runner=None,
                           prompt_key: str | None = None,
                           optional_coverage=(), prior_findings=(),
                           objective_request: dict | None = None,
                           existing_objectives=(), prior_objectives=(),
                           pre_dispatch=None, attempt_slot: int = 1) -> dict:
        """Objective-proposal path: model-authored, candidate-only, no findings.

        The deterministic detector does not invent proposals. It supplies the
        allowed rule vocabulary so the model cannot fabricate an identifier, and
        it stays the authority on which answers carry an uncertainty literal.

        Every proposal is bound to the business context before it can leave this
        method, so a caller cannot persist an unbound one.

        ``optional_coverage`` is the optional-objective coverage that already
        exists for this assessment, as ``{'id', 'construct'}`` entries. It is
        added to the model-facing packet together with the six permanent
        objectives (read from ``objective_registry``) under one shared field, so
        the model can judge duplication against what the assessment already
        covers. Neither is part of the source fingerprint: they are policy, like
        ``rule_catalogue``, and are added after ``verify_source`` has checked the
        packet.

        ``prior_findings`` are findings already recorded for this assessment.
        ``finding_intake`` selects the eligible ones server-side and projects a
        bounded shape; no finding is converted into an objective here, and an
        empty selection leaves this arm exactly as it was. The field is always
        present so the packet shape does not depend on whether a review has run.

        ``objective_request`` is how many additional objectives this pass should
        propose and how many may ever be approved (see ``objective_cardinality``).
        It travels with the packet under ``MODEL_FIELD`` for the same reason the
        coverage does: it is policy computed from persisted approvals, not source,
        so it is added after ``verify_source`` and is not part of the source
        fingerprint. ``None`` leaves the field out entirely, which is what an
        offline caller that has no approval history should send -- an absent
        request must not be replaced by a guessed one.
        """
        from sitewise.project1.objective_proposal import (
            ObjectiveProposal, bind_to_business_context, validate_objective_proposal)

        events = []
        contract = verify_source(packet)
        events.append({'checkpoint': 1, 'name': 'Source integrity', 'outcome': 'verified'})
        runner = model_runner if model_runner is not None else self.model_runner
        if runner is None:
            return self._objective_result(packet, events + [
                {'checkpoint': i, 'outcome': 'held',
                 'reason': 'BDJ_OBJECTIVE_MODEL_REQUIRED'} for i in range(2, 6)], [], 'held')

        answers = {d['item_key']: {'id': d['answer_revision_id'],
                                   'answer_state': d['answer_state'], 'value_json': d['value']}
                   for d in packet['declarations']}
        allowed = sorted({p['rule_id'] for p in self.rules.evaluate_candidate_issues(answers)}) \
            if self.rules is not None else []
        events.append({'checkpoint': 2, 'name': 'Uncertainty candidates',
                       'outcome': 'checked', 'rule_catalogue': allowed})

        model_packet = {**packet, 'rule_catalogue': allowed}
        # Research coverage travels with the packet but outside its fingerprint.
        # ``source_fingerprint`` is a value computed from the source projection
        # and carried in ``packet``; this copy is what the model sees, and
        # ``verify_source`` has already run against the unmodified packet. The
        # field name and shape are shared with the QG arm by construction.
        model_packet[research_coverage.COVERAGE_FIELD] = \
            research_coverage.for_objective_arm(optional_coverage)
        # Candidate material, never a proposal. Present even when empty so the
        # arm's input shape is the same on every run.
        from sitewise.project1 import finding_intake
        model_packet[finding_intake.FIELD] = finding_intake.build(prior_findings)
        # Cardinality is policy, so it travels outside the fingerprint for the
        # same reason coverage does. Omitted rather than defaulted when the caller
        # did not compute it: a default here would be a number the server invented
        # about the owner's approvals.
        if objective_request is not None:
            from sitewise.project1.objective_cardinality import MODEL_FIELD
            model_packet[MODEL_FIELD] = dict(objective_request)
        # The objectives this assessment already holds, so the model can avoid
        # re-proposing one. Always present, even when empty, for the same reason
        # ``finding_intake`` is: the arm's input shape must not depend on whether
        # a prior pass happened to run.
        #
        # This is *material*, not enforcement. A model can ignore it, and the
        # server does not rely on it: ``objective_duplicates.find`` refuses to
        # store a repeat whatever the model was told. The field exists to make the
        # honest case the easy one, not to make the check unnecessary.
        from sitewise.project1 import objective_duplicates as duplicates_module
        # E7: the brief now carries the objectives approved under *earlier*
        # confirmations as well, tagged with the revision they came from and
        # ``in_force: false``. The adopted prompt already says "never propose an
        # objective that restates one already approved"; before this, the only
        # "already approved" the model could see was the current confirmation, so
        # a new confirmation started blind and re-derived the same objective.
        #
        # This is comparison material only. It is not scope: capacity, approval
        # counting and the duplicate guard's blocking set all stay
        # confirmation-scoped, so nothing is carried forward as an approval.
        model_packet[duplicates_module.MODEL_FIELD] = (
            duplicates_module.brief(existing_objectives) +
            duplicates_module.brief_history(prior_objectives))
        # The persisted attempt ledger registers governed *stages* (BDJ/QJ/QG),
        # not prompt names. A governed runner therefore keeps the BDJ stage and
        # selects the objective prompt through `prompt_key` — the same mechanism
        # already used for QG_PROPOSE. Simple test runners that only accept the
        # original three-argument call keep working unchanged.
        #
        # ``prompt_key`` is an override, resolved and validated by
        # ``prompts.resolve_objective_arm`` before it reaches this method. It is
        # NOT re-resolved here: the route has already decided which arm runs, and
        # a second resolution from ``packet['schema_version']`` would silently
        # discard the caller's choice. ``None`` preserves the adopted prompt.
        selected_prompt_key = prompt_key or contract.objective_prompt_key
        # The pass ceiling is read from the plan the caller supplied, before the
        # call rather than after it, because it is now part of the request: the
        # schema sent to the provider narrows `recommendations.maxItems` to this
        # number (E8), and the identical-request guard hashes that schema.
        pass_ceiling = None
        if objective_request is not None:
            try:
                pass_ceiling = int(objective_request.get('propose'))
            except (TypeError, ValueError):
                pass_ceiling = None
        # ``attempt_slot`` is passed ONLY above slot 1. The ordinary path must
        # call the runner exactly as it always has, so every existing double --
        # and every caller that has not heard of slots -- keeps working
        # unchanged. Same rule as ``review()`` and the ledger's
        # ``attempt_kwargs``.
        # The pass ceiling is read from the plan the caller supplied, before the
        # call rather than after it, because it is now part of the request: the
        # schema sent to the provider narrows `recommendations.maxItems` to this
        # number (E8), and the identical-request guard hashes that schema.
        pass_ceiling = None
        if objective_request is not None:
            try:
                pass_ceiling = int(objective_request.get('propose'))
            except (TypeError, ValueError):
                pass_ceiling = None
        slot_kwargs = ({'attempt_slot': attempt_slot}
                       if attempt_slot != 1 else {})
        # Dispatch controls are opted into by capability, like ``prompt_key``, so
        # a double that predates them keeps its exact call shape.
        control_kwargs = ({'max_recommendations': pass_ceiling,
                           'pre_dispatch': pre_dispatch}
                          if getattr(runner, 'supports_dispatch_controls', False)
                          else {})
        if getattr(runner, 'supports_prompt_key', False):
            raw = runner('BDJ', model_packet, ObjectiveProposal,
                         prompt_key=selected_prompt_key,
                         **control_kwargs, **slot_kwargs)
        elif prompt_key is not None:
            # A runner that cannot select a prompt must not silently run the
            # adopted one while the receipt claims the requested arm.
            raise WorkflowHeld('BDJ_OBJECTIVE_ARM_UNSUPPORTED')
        else:
            raw = runner('BDJ_OBJECTIVE', model_packet, ObjectiveProposal,
                         **slot_kwargs)
        events.append({'checkpoint': 3, 'name': 'Uncertainty interpretation',
                       'outcome': 'model_returned'})
        # The pass ceiling is re-applied to the model's output as well, not
        # merely requested from it: the schema narrowed what the model could
        # return, and this refuses anything that ignored the schema anyway.
        # ``pass_ceiling`` was resolved before the dispatch because it is part of
        # the request, so the request and the enforcement cannot disagree.
        try:
            proposal = validate_objective_proposal(raw, packet,
                                                   max_recommendations=pass_ceiling)
            bound = bind_to_business_context(proposal, context_packet=context_packet,
                                             context_id=context_id)
        except ValidationError as exc:
            return self._objective_result(packet, events + [
                {'checkpoint': 4, 'outcome': 'rejected',
                 'reason': 'CANDIDATE_VALIDATION_FAILED'},
                {'checkpoint': 5, 'outcome': 'held'}], [], 'rejected',
                diagnostics=validation_diagnostics.collect(
                    exc, detail_code='CANDIDATE_VALIDATION_FAILED'),
                refused_objectives=_refused_objectives(raw))
        except WorkflowHeld as exc:
            # Record the actual hold code on the internal checkpoint. Codes are
            # safe identifiers; the external API keeps its sanitised message, so
            # no source content leaks to an unauthorised caller.
            return self._objective_result(packet, events + [
                {'checkpoint': 4, 'outcome': 'rejected', 'reason': str(exc)},
                {'checkpoint': 5, 'outcome': 'held'}], [], 'rejected',
                diagnostics=validation_diagnostics.collect(
                    exc, detail_code=str(exc)),
                refused_objectives=_refused_objectives(raw))
        events.append({'checkpoint': 4, 'name': 'Candidate validation', 'outcome': 'checked'})

        try:
            current = recheck_current()
        except (ConflictError, NotFoundError):
            current = None
        if current != packet['source_fingerprint']:
            return self._objective_result(packet, events + [
                {'checkpoint': 5, 'outcome': 'stale'}], [], 'stale')
        events.append({'checkpoint': 5, 'name': 'Source-linked explanation',
                       'outcome': 'review_required' if bound.proposals
                                  else 'bounded_no_recommendation'})
        return self._objective_result(
            packet, events, [r.model_dump() for r in bound.proposals], 'reviewed',
            context_packet_hash=bound.context_packet_hash, context_id=bound.context_id)

    @staticmethod
    def _objective_result(packet, events, proposals, outcome, *,
                          context_packet_hash=None, context_id=None,
                          diagnostics=None, refused_objectives=None):
        return {'contract_version': 'bdj-objective-proposal/2',
                'assessment_id': packet['assessment_id'],
                'assessment_revision': packet['assessment_revision'],
                'source_fingerprint': packet['source_fingerprint'],
                'context_id': context_id, 'context_packet_hash': context_packet_hash,
                'outcome': outcome, 'checkpoints': events,
                'proposals': proposals, 'findings': [],
                # What the model actually proposed when validation refused it.
                # Without this a refusal left no evidence at all: the raw
                # response is not retained on this path and the validator's
                # exception only names a code (DD-212).
                'refused_objectives': list(refused_objectives or []),
                # Structural explanation of a refusal. Empty on success, never
                # absent, so a caller cannot mistake "no diagnostics" for "not
                # recorded".
                'diagnostics': list(diagnostics or []),
                'finding_authority': 'CANDIDATE_ONLY',
                'status_contract': 'UNRECONCILED_PROPOSAL', **no_authority()}

    def review(self, packet: dict, *, recheck_current,
               policy: str | None = None, optional_coverage=(),
               attempt_slot: int = 1) -> dict:
        """Evaluate one confirmed source under the active policy.

        ``policy`` defaults to the configured one. It is resolved here
        rather than at the call site so every caller -- route, script or
        test -- is governed by the same decision, and an unrecognised or
        unadopted policy is refused instead of falling back to the
        historical mechanism.
        """
        from sitewise.project1 import bdj_policy
        policy = bdj_policy.require_adopted(
            policy or bdj_policy.active(), packet.get('instrument_version'))
        events = []
        contract = verify_source(packet)
        events.append({'checkpoint': 1, 'name': 'Source integrity', 'outcome': 'verified'})
        if self.rules is None:
            return self._result(packet, events + [
                {'checkpoint': i, 'outcome': 'held', 'reason': 'BDJ_RULE_ADOPTION_REQUIRED'}
                for i in range(2, 6)], [], 'held', policy=policy)
        # Legacy rules read M2-xx keys, so they cannot establish that an M2V1
        # declaration has no issues. Hold before model dispatch instead of
        # reporting a misleading successful review with an empty catalogue.
        if (packet.get('instrument_version') == 'M2V1-20261114-1' and
                getattr(self.rules, 'RULE_VERSION', None) in
                {'BDJ-EXPLICIT-FORMAT-0.1-CANDIDATE', 'BDJ-RULESET-0.2-CAND'}):
            return self._result(packet, events + [
                {'checkpoint': i, 'outcome': 'held', 'reason': 'BDJ_M2V1_RULESET_ADOPTION_REQUIRED'}
                for i in range(2, 6)], [], 'held', policy=policy)
        if bdj_policy.is_expanded_a(policy):
            # Under this policy the catalogue is the findings source, so there is
            # nothing for a model to add and nothing to merge. Returning here --
            # before any prompt is selected and before ``self.model_runner`` is
            # reachable -- is what makes the run deterministic in fact and not
            # merely in name: no provider is dispatched, and therefore no
            # receipt, token count or model identity may be recorded for it.
            if not hasattr(self.rules, 'evaluate_findings'):
                # A ruleset registered for this policy that cannot evaluate is a
                # configuration fault, not a zero-finding result. Holding is
                # honest; reporting "reviewed, no issues" would not be.
                return self._result(packet, events + [
                    {'checkpoint': i, 'outcome': 'held',
                     'reason': 'BDJ_RULESET_NOT_DETERMINISTIC'}
                    for i in range(2, 6)], [], 'held', policy=policy)
            return self._review_expanded_a(packet, events, recheck_current, policy)
        answers = {d['item_key']: {'id': d['answer_revision_id'],
                    'answer_state': d['answer_state'], 'value_json': d['value']}
                   for d in packet['declarations']}
        proposals = (self.rules.evaluate_candidate_issues(answers)
                     if hasattr(self.rules, 'evaluate_candidate_issues') else
                     list(filter(None, [self.rules.format_conflict(answers)])))
        by_id = {d['answer_revision_id']: d for d in packet['declarations']}
        candidates = []
        for p in proposals:
            refs = []
            for answer_id in p['source_answer_ids']:
                source = by_id[answer_id]
                value = source['value']
                refs.append({k: source[k] for k in
                             ('item_key', 'answer_revision_id', 'item_version_id')} | {
                                 'quote': value[0] if isinstance(value, list) else value})
            kind = ('INFORMATION_GAP' if p['issue_type'] == 'INFORMATION_GAP'
                    else 'SOURCE_CONFLICT' if len(refs) > 1 and
                    p['issue_type'] == 'POTENTIAL_DECLARATION_CONFLICT'
                    else 'UNSUPPORTED_ASSERTION')
            candidates.append({'rule_id': p['rule_id'],
                'kind': kind,
                'source_refs': refs, 'observed_condition': p['explanation'],
                'counterargument': p['not_proven'], 'justification': p['not_proven'],
                'next_action': p['next_action']})
        events.append({'checkpoint': 2, 'name': 'Consistency rules', 'outcome': 'checked',
                       'rule_version': self.rules.RULE_VERSION})
        # Model claims must also pass the selected independent detector. Source
        # existence/quoting alone cannot establish that a contradiction exists.
        allowed = {p['rule_id'] for p in proposals}
        raw = {'issues': candidates, 'overall_note':
               'Only the checked rules were reviewed. Business viability is not established.'}
        # Empty under RULES_V1, where the coverage reference does not exist.
        coverage_ids = frozenset()
        if self.model_runner:
            # The admission contract only accepts rule ids the deterministic
            # detector also fired, so the model must be told that vocabulary;
            # otherwise it invents identifiers (observed: 'BDJ-001') and every
            # candidate dies on BDJ_RULE_NOT_REGISTERED. The catalogue is policy,
            # not source data, and does not change the source fingerprint.
            if bdj_policy.is_approach_b(policy):
                # No catalogue to copy from: the model is given the categories it
                # may use, the dispositions it may choose, and the coverage that
                # already exists, so it can say "already covered" instead of
                # proposing a duplicate objective.
                # No ``rule_catalogue``: the Approach B prompt states there is
                # none to copy from, and sending one would contradict it and
                # invite catalogue-shaped identifiers back into the output.
                model_packet = {
                    **packet,
                    'finding_categories': list(bdj_policy.categories(policy)),
                    'finding_dispositions': list(DISPOSITIONS),
                }
                coverage = research_coverage.for_objective_arm(optional_coverage)
                model_packet[research_coverage.COVERAGE_FIELD] = coverage
                # The ids the model is shown are the ids it may cite. Built from
                # the same object so the check cannot drift from the prompt.
                coverage_ids = frozenset(
                    row['id']
                    for bucket in (research_coverage.REQUIRED, research_coverage.OPTIONAL)
                    for row in coverage[bucket])
            else:
                model_packet = {**packet, 'rule_catalogue': sorted(allowed)}
            if getattr(self.model_runner, 'supports_prompt_key', False):
                # Same governed ledger stage, different registered prompt. For
                # M2 V1 the key is still 'BDJ', so that path is unchanged.
                #
                # The prompt that runs must be the one the POLICY selected, which
                # is also the one the adoption bound and the one the real-data
                # authorization was matched against. Using the contract's key
                # instead named the RULES_V1 M2V2 prompt under Approach B: that
                # prompt requires every `rule_id` to be copied from
                # `source_data.rule_catalogue`, which Approach B deliberately does
                # not send, and the attempt ledger recorded a prompt identity the
                # run never used (observed: prompt_version BDJ-SOURCE-3-M2V2-CAND
                # on a run authorized for BDJ-SOURCE-4-M2V2-CAND).
                selected_prompt_key = (bdj_policy.APPROACH_B_PROMPT_KEY
                                       if bdj_policy.is_approach_b(policy)
                                       else contract.findings_prompt_key)
                # ``attempt_slot`` is passed ONLY above slot 1. The ordinary
                # path must call the runner exactly as it always has, so every
                # existing double -- and every caller that has not heard of
                # slots -- keeps working unchanged. Same rule as the ledger's
                # ``attempt_kwargs``.
                slot_kwargs = ({'attempt_slot': attempt_slot}
                               if attempt_slot != 1 else {})
                raw = self.model_runner('BDJ', model_packet, BDJOutput,
                                        prompt_key=selected_prompt_key,
                                        **slot_kwargs)
            else:
                # A runner without ``prompt_key`` support cannot select a
                # prompt; it still has to be told which slot to reserve, or a
                # completion attempt would collide with the attempt it is
                # completing.
                slot_kwargs = ({'attempt_slot': attempt_slot}
                               if attempt_slot != 1 else {})
                raw = self.model_runner('BDJ', model_packet, BDJOutput,
                                        **slot_kwargs)
        events.append({'checkpoint': 3, 'name': 'Uncertainty interpretation',
                       'outcome': 'model_returned' if self.model_runner else 'not_called'})
        try:
            output = validate_candidates(raw, packet, allowed, policy=policy,
                                         coverage_ids=coverage_ids)
            if not bdj_policy.is_approach_b(policy):
                # A model returning no issues cannot suppress a reproducible
                # finding. This merge is the RULES_V1 anti-suppression control:
                # there the catalogue is the findings source, so its output must
                # survive an empty model answer.
                #
                # Under Approach B the catalogue is deliberately not a findings
                # source, so merging it would present a literal-token match as an
                # evidence-supported business finding -- and would carry kinds
                # outside the adopted five, with no disposition, into a result
                # labelled Approach B. A zero-finding Approach B run is a valid
                # outcome, not a suppressed one.
                deterministic = validate_candidates({'issues': candidates,
                    'overall_note': 'Deterministic candidate checks only.'}, packet, allowed)
                merged = {digest({'rule': i.rule_id, 'refs': [r.answer_revision_id
                          for r in i.source_refs]}): i for i in deterministic.issues}
                for issue in output.issues:
                    key = digest({'rule': issue.rule_id,
                                  'refs': [r.answer_revision_id for r in issue.source_refs]})
                    merged.setdefault(key, issue)
                output = output.model_copy(update={'issues': list(merged.values())})
        except (ValidationError, WorkflowHeld) as exc:
            # The closed code is all the caller sees. The diagnostics explain it
            # structurally -- pydantic's error types and field paths, or our own
            # grounding code -- so the refusal is actionable without retaining
            # any model text. See ``validation_diagnostics`` for the boundary.
            return self._result(packet, events + [
                {'checkpoint': 4, 'outcome': 'rejected', 'reason': 'CANDIDATE_VALIDATION_FAILED'},
                {'checkpoint': 5, 'outcome': 'held'}], [], 'rejected', policy=policy,
                diagnostics=validation_diagnostics.collect(
                    exc, detail_code='CANDIDATE_VALIDATION_FAILED'))
        events.append({'checkpoint': 4, 'name': 'Candidate validation', 'outcome': 'checked'})
        # An edit while the model ran invalidates the response before presentation.
        try:
            current = recheck_current()
        except (ConflictError, NotFoundError):
            # A confirmed source edited or removed during inference is stale,
            # not a successful empty result. The caller can persist the receipt.
            current = None
        if current != packet['source_fingerprint']:
            return self._result(packet, events + [
                {'checkpoint': 5, 'outcome': 'stale'}], [], 'stale', policy=policy)
        events.append({'checkpoint': 5, 'name': 'Source-linked explanation',
                       'outcome': 'review_required' if output.issues else 'bounded_no_issue'})
        return self._result(packet, events, [i.model_dump() for i in output.issues],
                            'reviewed', policy=policy)

    def _review_expanded_a(self, packet, events, recheck_current, policy):
        """Evaluate the pinned deterministic catalogue against one revision.

        This path is the whole of ``EXPANDED_A``. It never reads
        ``self.model_runner``, so a run under this policy cannot dispatch, cannot
        incur token usage and cannot record a provider receipt. That is a
        property of the control flow, not a promise made in a status field.

        The findings are produced by the ruleset and then put through the *same*
        ``validate_candidates`` the model path uses, so the structural floor does
        not relax: every finding still has to cite an ANSWERED declaration of
        this revision with an exact quoted span, still has to carry one of the
        five categories, a disposition and the four grounding statements, still
        has to satisfy the two-source rule for an inconsistency, and is still
        refused as a duplicate on an identical signature. Being deterministic
        makes a finding reproducible; it does not make it self-justifying.
        """
        findings, omitted = self.rules.evaluate_findings(packet['declarations'])
        # ``_construct`` is the rule's research construct. It cannot travel
        # inside a Finding (that model forbids extra fields) and it does not need
        # to: the catalogue is pinned by SHA-256, so rule_id -> construct is
        # reproducible from the adoption record rather than from the payload.
        for finding in findings:
            finding.pop('_construct', None)
        allowed = {finding['rule_id'] for finding in findings}
        events.append({'checkpoint': 2, 'name': 'Deterministic rule evaluation',
                       'outcome': 'checked',
                       'rule_version': getattr(self.rules, 'RULE_VERSION', None),
                       'rules_in_catalogue': len(getattr(self.rules, 'RULE_CATALOGUE', ())),
                       'findings_emitted': len(findings),
                       'findings_omitted_by_limit': omitted})
        try:
            output = validate_candidates(
                {'issues': findings,
                 'overall_note': ('Deterministic evaluation only. Business '
                                  'viability is not established.')},
                packet, allowed, policy=policy)
        except (ValidationError, WorkflowHeld) as exc:
            # A rule whose own output fails the shared contract is a defect in
            # the catalogue. It is reported as a rejected evaluation rather than
            # downgraded to a partial result, so the failure is visible.
            return self._result(packet, events + [
                {'checkpoint': 3, 'outcome': 'rejected',
                 'reason': 'CANDIDATE_VALIDATION_FAILED'},
                {'checkpoint': 4, 'outcome': 'held'},
                {'checkpoint': 5, 'outcome': 'held'}], [], 'rejected', policy=policy,
                diagnostics=validation_diagnostics.collect(
                    exc, detail_code='CANDIDATE_VALIDATION_FAILED', check_no=3))
        events.append({'checkpoint': 3, 'name': 'Uncertainty classification',
                       'outcome': 'deterministic_no_provider',
                       'note': 'No model was dispatched; no provider receipt exists.'})
        events.append({'checkpoint': 4, 'name': 'Candidate validation',
                       'outcome': 'checked'})
        # An edit while the catalogue ran still invalidates the result: the
        # findings quote a revision that no longer is the confirmed one.
        try:
            current = recheck_current()
        except (ConflictError, NotFoundError):
            current = None
        if current != packet['source_fingerprint']:
            return self._result(packet, events + [
                {'checkpoint': 5, 'outcome': 'stale'}], [], 'stale', policy=policy)
        events.append({'checkpoint': 5, 'name': 'Source-linked explanation',
                       'outcome': 'review_required' if output.issues else 'bounded_no_issue'})
        return self._result(packet, events, [i.model_dump() for i in output.issues],
                            'reviewed', policy=policy)

    @staticmethod
    def _result(packet, events, findings, outcome, *, policy, diagnostics=None):
        """One result shape. ``policy`` is required, never defaulted.

        Every branch that can be reached after the policy is resolved must name
        it. Defaulting it here silently relabelled a stale or rejected Approach B
        run as a ``RULES_V1`` run -- the reverse of the reinterpretation the
        policy split exists to prevent -- so the parameter has no default and a
        new early return cannot inherit the wrong label.

        ``diagnostics`` is the structural explanation of a checkpoint-4 refusal
        (CP-INT-01a). Always present, empty on success: a caller that receives
        ``outcome='rejected'`` with no diagnostics is looking at a refusal this
        build could not describe, which is itself worth knowing.
        """
        return {'assessment_id': packet['assessment_id'],
                'policy': policy,
                'assessment_revision': packet['assessment_revision'],
                'source_fingerprint': packet['source_fingerprint'],
                'outcome': outcome, 'checkpoints': events, 'findings': findings,
                'diagnostics': list(diagnostics or []),
                'finding_authority': 'CANDIDATE_ONLY',
                'status_contract': 'UNRECONCILED_PROPOSAL', **no_authority()}
