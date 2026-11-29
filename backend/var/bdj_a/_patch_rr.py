from pathlib import Path

p = Path('src/sitewise/project1/ruleset_resolver.py')
s = p.read_text(encoding='utf-8')

anchor = """    if instrument not in getattr(module, 'SUPPORTED_INSTRUMENT_VERSIONS', ()):
        raise WorkflowHeld('BDJ_INSTRUMENT_RULESET_UNVERIFIED')
    return RulesetBinding(family, version, sha256, receipt, module)
"""
if s.count(anchor) != 1:
    raise SystemExit(f'anchor count {s.count(anchor)}')

addition = anchor + '''

#: The deterministic catalogue, pinned separately from the model-facing rulesets.
#:
#: A deterministic evaluation is a different mechanism from a model-assisted one,
#: so it gets its own version, hash and receipt. Reusing the M2V2 model pins
#: would mean that adopting the catalogue silently changed what an existing
#: ``RULES_V1`` run loads -- and would make it impossible to say which artefact
#: produced a stored finding. These keys are deliberately distinct.
DETERMINISTIC_SPECS = {
    'M2V2': ('sitewise.project1.rules.bdj_m2v2_expanded_a',
             ('project1_rules_m2v2_a_version', 'project1_rules_m2v2_a_sha256',
              'project1_rules_m2v2_a_adoption_receipt')),
}


def resolve_deterministic_ruleset(instrument: str) -> RulesetBinding:
    """Bind this instrument to its adopted deterministic catalogue, or hold.

    Same refusals as ``resolve_ruleset``, in the same order, against a separate
    set of pins: unknown family, unadopted pins, pinned version disagreeing with
    the module, hash mismatch, and an instrument the module does not claim.
    """
    family = instrument_family(instrument)
    spec = DETERMINISTIC_SPECS.get(family)
    if spec is None:
        raise WorkflowHeld('BDJ_RULE_ADOPTION_REQUIRED')
    module_path, keys = spec
    version, sha256, receipt = (getattr(settings, key) for key in keys)
    if not (version and sha256 and receipt):
        raise WorkflowHeld('BDJ_RULE_ADOPTION_REQUIRED')
    module = import_module(module_path)
    if getattr(module, 'RULE_VERSION', None) != version:
        raise WorkflowHeld('BDJ_RULE_FINGERPRINT_MISMATCH')
    # CRLF-normalised for the same reason as above: the digest identifies the
    # artefact's content, not the checkout's line-ending policy.
    source = Path(module.__file__).read_bytes().replace(b'\\r\\n', b'\\n')
    actual = hashlib.sha256(source).hexdigest()
    if actual != sha256:
        raise WorkflowHeld('BDJ_RULE_FINGERPRINT_MISMATCH')
    if instrument not in getattr(module, 'SUPPORTED_INSTRUMENT_VERSIONS', ()):
        raise WorkflowHeld('BDJ_INSTRUMENT_RULESET_UNVERIFIED')
    return RulesetBinding(family, version, sha256, receipt, module)
'''
s = s.replace(anchor, addition)
p.write_text(s, encoding='utf-8')
print('patched ruleset_resolver.py')

# point run_deterministic at the deterministic resolver
ma = Path('src/sitewise/project1/model_assisted.py')
m = ma.read_text(encoding='utf-8')
old = "    binding = resolve_ruleset(instrument)\n    rules = binding.module\n    require_supported_instrument(rules, instrument)\n    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)"
new = "    from sitewise.project1.ruleset_resolver import resolve_deterministic_ruleset\n    binding = resolve_deterministic_ruleset(instrument)\n    rules = binding.module\n    require_supported_instrument(rules, instrument)\n    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)"
if m.count(old) != 1:
    raise SystemExit(f'model_assisted anchor count {m.count(old)}')
m = m.replace(old, new)
ma.write_text(m, encoding='utf-8')
print('patched model_assisted resolver call')
