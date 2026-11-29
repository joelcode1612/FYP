import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
for raw in (ROOT / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = raw.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, _, v = line.partition('=')
    os.environ.setdefault(k.strip(), v.strip())
out = []
say = out.append
try:
    from sitewise.core.config import settings
    from sitewise.project1 import bdj_policy
    from sitewise.project1.ruleset_resolver import resolve_deterministic_ruleset, resolve_ruleset
    from sitewise.project1.contracts import POLICY_APPROACH_B, POLICY_EXPANDED_A, POLICY_RULES_V1
    say('settings.policy=' + settings.project1_bdj_policy)
    active = bdj_policy.active()
    say('active=' + active)
    say('is_expanded_a=%s' % bdj_policy.is_expanded_a(active))
    say('is_deterministic=%s' % bdj_policy.is_deterministic(active))
    say('is_approach_b=%s' % bdj_policy.is_approach_b(active))
    say('categories=%s' % (list(bdj_policy.categories(active)),))
    say('is_deterministic(APPROACH_B)=%s' % bdj_policy.is_deterministic(POLICY_APPROACH_B))
    say('is_deterministic(RULES_V1)=%s' % bdj_policy.is_deterministic(POLICY_RULES_V1))
    try:
        bdj_policy.require_adopted(POLICY_EXPANDED_A, 'M2V1-20261114-1')
        say('EXPANDED_A_on_M2V1=ACCEPTED_UNEXPECTED')
    except Exception as exc:
        say('EXPANDED_A_on_M2V1=REFUSED %s' % exc)
    det = resolve_deterministic_ruleset('M2V2-20261122-1')
    say('det_version=' + det.version)
    say('det_module=' + det.module.__name__)
    say('det_rules=%d' % len(det.module.RULE_CATALOGUE))
    model = resolve_ruleset('M2V2-20261122-1')
    say('model_version=' + model.version)
    say('model_module=' + model.module.__name__)
    say('bindings_differ=%s' % (det.version != model.version))
    say('STATUS=PASS')
except Exception as exc:
    import traceback
    say('STATUS=FAIL %s: %s' % (type(exc).__name__, exc))
    say(traceback.format_exc())
(ROOT / 'var/bdj_a/verify_wiring.out').write_text('\n'.join(out), encoding='utf-8')
