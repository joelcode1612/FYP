# Handover patch — explicit-policy entry point for the deterministic runner

**Status: NOT APPLIED.** `model_assisted.py` is a shared BDJ module. Brief §10
forbids this agent editing it independently, so the change is specified here for
the Approach B agent to apply during the coordinated handover (§11).

## Why it is needed

`FallbackCoordinator` (CP-BDJ-COMPAT-02) needs to invoke the deterministic
mechanism **while the deployment stays pinned to `APPROACH_B`** (§3: Approach A
must not become the permanent primary selection). It cannot, because
`run_deterministic` resolves its policy from the deployment setting:

```
model_assisted.py:566
    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)
```

With `PROJECT1_BDJ_POLICY=APPROACH_B` (`var/e2e/pg18/app_pg18.env:249`) this
returns `POLICY_APPROACH_B`, and line 567-570 then raises
`BDJ_POLICY_NOT_DETERMINISTIC`. So the fallback callable cannot be wired at all
until the entry point can be told which policy to run.

## Why it is a one-line change, not a redesign

`BDJEngine.review` **already** accepts an explicit policy and already uses
exactly the pattern required (`bdj.py:480-492`):

```python
def review(self, packet: dict, *, recheck_current,
           policy: str | None = None, optional_coverage=()) -> dict:
    ...
    policy = bdj_policy.require_adopted(
        policy or bdj_policy.active(), packet.get('instrument_version'))
```

`run_deterministic` is the only link in the chain that cannot be told. Threading
the same parameter through it makes the entry point consistent with the engine it
calls, and leaves the default behaviour byte-identical for every existing caller
(route, script, test) — `policy or bdj_policy.active()`.

## The change

```diff
--- a/backend/src/sitewise/project1/model_assisted.py
+++ b/backend/src/sitewise/project1/model_assisted.py
@@ -535,2 +535,3 @@
 def run_deterministic(*, packet: dict, actor_id: UUID, runtime_engine,
-                      current_fingerprint: Callable[[], str]) -> dict:
+                      current_fingerprint: Callable[[], str],
+                      policy: str | None = None) -> dict:
@@ -566,1 +567,1 @@
-    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)
+    policy = bdj_policy.require_adopted(policy or bdj_policy.active(), instrument)
```

Docstring addition for line 537, so the parameter is not undocumented:

> ``policy`` names the mechanism explicitly; it defaults to the configured one.
> The fallback coordinator passes ``EXPANDED_A`` here so a deterministic
> evaluation can run while the deployment remains pinned to ``APPROACH_B``
> (§3). Passing a model-assisted policy is refused below, before any run is
> created, so an explicit policy cannot mislabel a deterministic execution mode.

## What must NOT change

- Do **not** add `policy=` to `run_model_assisted` unless the coordinator needs
  to force the primary. It does not: the primary is whatever the deployment
  configures, and forcing it would make the deployment setting a lie.
- Do **not** relax the `is_deterministic` refusal at line 567-570. It is what
  stops a model-assisted policy recording `DETERMINISTIC_RULE_EVALUATION`.
- Do **not** write `PROJECT1_BDJ_POLICY` from code. The policy is deployment
  configuration; the fallback is a per-invocation decision.

## How to verify the patch (no database required)

The policy is resolved **before** `ensure_run` (line 578), but it is *not* the
first refusal in the function. Probing the unpatched function with a packet that
carries nothing but an instrument version gives, in order:

| Precondition supplied | First refusal |
|---|---|
| none | `BDJ_RULE_ADOPTION_REQUIRED` (from `resolve_deterministic_ruleset`, line 563) |
| the deployed `PROJECT1_RULES_M2V2_*` adoption | `BDJ_POLICY_NOT_DETERMINISTIC` (line 570) |

Both were measured (`var/bdj_a/probe_explicit_policy_order.py`,
`probe_explicit_policy_order2.py`). So a test that asserts the policy refusal
must first let the rules adoption resolve, otherwise it fails for an unrelated
reason — the correction matters because the obvious version of this test is
wrong.

```python
# tests/project1/test_bdj_fallback.py
def test_run_deterministic_honours_an_explicit_policy(monkeypatch):
    """An explicit policy is read, and a model-assisted one is refused early."""
    import pytest
    from sitewise.core.config import settings
    from sitewise.core.exceptions import WorkflowHeld
    from sitewise.project1.contracts import POLICY_APPROACH_B
    from sitewise.project1.model_assisted import run_deterministic

    # Let the rules adoption resolve; without it the function refuses at
    # BDJ_RULE_ADOPTION_REQUIRED and never reaches the policy check.
    monkeypatch.setattr(settings, 'project1_rules_m2v2_version', 'BDJ-M2V2-A-2.0')
    monkeypatch.setattr(settings, 'project1_rules_m2v2_sha256', '9b570cd5...')
    monkeypatch.setattr(settings, 'project1_rules_m2v2_adoption_receipt', '...')

    with pytest.raises(WorkflowHeld) as refused:
        run_deterministic(packet={'instrument_version': 'M2V2-20261122-1'},
                          actor_id=None, runtime_engine=None,
                          current_fingerprint=lambda: 'x' * 64,
                          policy=POLICY_APPROACH_B)
    assert str(refused.value) == 'BDJ_POLICY_NOT_DETERMINISTIC'
```

Without the patch this test fails with `TypeError: run_deterministic() got an
unexpected keyword argument 'policy'`; with it, the refusal comes from the policy
check and no database is touched. The positive direction — that
`policy=EXPANDED_A` really runs the 31-rule evaluation — is already proven end to
end by `backend/var/bdj_a/rehearse_fallback_real_engine.py` (**19/19**), which
drives the real `BDJEngine`, the real ruleset binding and the real
`result_contracts.classify` through `FallbackCoordinator` in all three modes.

## After the patch, the remaining wiring is

1. In `services/m2_bdj_execution.py:execute_confirmed_bdj`, when
   `settings.project1_bdj_policy == APPROACH_B` and the mode is
   `B_WITH_A_FALLBACK`, compose:

   ```python
   from sitewise.project1 import bdj_fallback
   from sitewise.project1.bdj_fallback import FallbackCoordinator
   from sitewise.project1.contracts import (
       POLICY_APPROACH_B, POLICY_EXPANDED_A)

   coordinator = FallbackCoordinator(
       # ``mode`` defaults to bdj_fallback.DEFAULT_MODE (B_WITH_A_FALLBACK);
       # name it explicitly so the composition root states its choice.
       mode=bdj_fallback.DEFAULT_MODE,
       run_primary=lambda: workflow.execute_model_assisted_source(...),
       run_fallback=lambda: run_deterministic(..., policy=POLICY_EXPANDED_A),
       requested_policy=POLICY_APPROACH_B,
       primary_policy=POLICY_APPROACH_B,
       fallback_policy=POLICY_EXPANDED_A,
   )
   result = coordinator.run()
   ```

2. `result` is now the **envelope**, not the raw response. The existing
   `admit_and_link` call at `m2_bdj_execution.py:32` reads `result.get('findings')`,
   which the envelope also provides, but the route's response shape must be
   reconciled so the client still receives the accepted result's own fields plus
   the `fallback` / `provenance` blocks. **This reconciliation is the part that
   needs the Approach B agent's knowledge of the Stage 3/4 response contract** —
   it is why §11 is gated on the handover rather than done here.
3. Keep the LLM execution-progress UI truthful: `fallback.executed_mechanism`
   is `DETERMINISTIC_RULE_EVALUATION` and `provider_dispatched` is `False`, so a
   UI that shows a provider run must read those rather than assume one happened.
