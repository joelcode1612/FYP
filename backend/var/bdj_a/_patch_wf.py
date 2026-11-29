from pathlib import Path

# --- 1. project1_workflow.py: add the deterministic entry point -------------
wf = Path('src/sitewise/api/v1/project1_workflow.py')
s = wf.read_text(encoding='utf-8')
anchor = """    packet = packet_source(session, user, assessment_id, revision)
    return run_model_assisted(packet=packet, actor_id=user.user_id,
        runtime_engine=runtime, runner_factory=runner_factory,
        current_fingerprint=lambda: packet_source(
            session, user, assessment_id, revision)['source_fingerprint'])
"""
if s.count(anchor) != 1:
    raise SystemExit(f'workflow anchor count {s.count(anchor)}')
addition = anchor + '''

def execute_deterministic_source(*, session, user, assessment_id, revision,
                                 packet_source, runtime):
    """Evaluate the confirmed source with the pinned catalogue. No provider.

    Deliberately does *not* call ``require_ai_processing_consent``: that consent
    authorises disclosure of the declarations to a model provider, and this path
    discloses them to nothing. Requiring it here would make a deterministic
    evaluation depend on an authorisation for a call it never makes -- and would
    leave the deterministic path blocked on exactly the consent the owner
    declined to re-grant.
    """
    from sitewise.project1.model_assisted import run_deterministic
    packet = packet_source(session, user, assessment_id, revision)
    return run_deterministic(packet=packet, actor_id=user.user_id,
        runtime_engine=runtime,
        current_fingerprint=lambda: packet_source(
            session, user, assessment_id, revision)['source_fingerprint'])
'''
s = s.replace(anchor, addition)
wf.write_text(s, encoding='utf-8')
print('patched project1_workflow.py')

# --- 2. m2_bdj_execution.py: branch on the active policy --------------------
ex = Path('src/sitewise/services/m2_bdj_execution.py')
e = ex.read_text(encoding='utf-8')
old = """    workflow.configuration_gate(session)
    workflow.model_assisted_gate()
    result = workflow.execute_model_assisted_source(
        session=session, user=user, assessment_id=assessment_id, revision=revision,
        packet_source=workflow.source, runtime=workflow.get_runtime_engine(),
        runner_factory=workflow.configured_runner)
"""
new = """    workflow.configuration_gate(session)
    from sitewise.project1 import bdj_policy
    if bdj_policy.is_deterministic(bdj_policy.active()):
        # The deterministic policy decides its own findings, so neither the
        # model gate nor the AI-processing consent applies: both exist to govern
        # a provider call that this path never makes. Skipping them is not a
        # relaxation -- there is no disclosure to authorise.
        result = workflow.execute_deterministic_source(
            session=session, user=user, assessment_id=assessment_id,
            revision=revision, packet_source=workflow.source,
            runtime=workflow.get_runtime_engine())
    else:
        workflow.model_assisted_gate()
        result = workflow.execute_model_assisted_source(
            session=session, user=user, assessment_id=assessment_id, revision=revision,
            packet_source=workflow.source, runtime=workflow.get_runtime_engine(),
            runner_factory=workflow.configured_runner)
"""
if e.count(old) != 1:
    raise SystemExit(f'execution anchor count {e.count(old)}')
e = e.replace(old, new)
ex.write_text(e, encoding='utf-8')
print('patched m2_bdj_execution.py')
