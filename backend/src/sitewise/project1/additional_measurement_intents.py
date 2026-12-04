"""Server-owned intent catalogue; approval alone never supplies stimulus."""
INTENTS = {
 'AO01': [
  ('AO01-I01', 'EXPLORATION', 'SUPPORTING', 'Alternative identification', 'Identify the alternative normally used for the declared occasion, including none and prefer not to say. Classification only; does not measure switching intention.'),
  ('AO01-I02', 'VALIDATION', 'CORE', 'Comparative outlet choice', 'Stated choice of this concept over the respondent\'s usual alternative for the declared occasion. Include no usual alternative, neither and unsure; no market-share inference.'),
  ('AO01-I03', 'EXPLORATION', 'EXPLORATORY', 'Switching motivators', 'Explore respondent-reported reasons that might motivate switching for the declared occasion. Hypothetical reasons, no asserted competitor defects or actual behaviour.'),
  ('AO01-I04', 'EXPLORATION', 'EXPLORATORY', 'Switching barriers', 'Explore respondent-reported reasons that might prevent switching for the declared occasion; include no barrier and no usual alternative.')],
 'AO03': [
  ('AO03-I01', 'VALIDATION', 'CORE', 'Perceived accessibility', 'Measure perceived ease or difficulty reaching the confirmed location; include cannot judge. Perception only, not verified physical accessibility.'),
  ('AO03-I02', 'EXPLORATION', 'EXPLORATORY', 'Specific accessibility barriers', 'Explore specific perceived barriers to reaching the location; neutral hypothetical alternatives, none and cannot judge. Do not assert actual obstacles.'),
  ('AO03-I03', 'VALIDATION', 'VALIDATION', 'Visit deterrence', 'Measure stated likelihood that perceived access difficulty would deter a visit. Include no difficulty and cannot judge; no causal inference or actual visit claim.'),
  ('AO03-I04', 'EXPLORATION', 'EXPLORATORY', 'Accessibility improvement preferences', 'Explore preferences among explicitly hypothetical access improvements, including none. Do not promise feasibility or assert provision.')],
}

# Remaining predefined objectives use their catalogue construct, not invented terms.
for _oid in ('AO02', 'AO04', 'AO05', 'AO06', 'AO07'):
    INTENTS[_oid] = [(_oid+'-I01', 'VALIDATION', 'CORE', 'Catalogue-defined validation',
        'Measure the approved catalogue construct using only confirmed required stimulus. '
        'Respect its published needs and boundary; abstain when terms or alternatives are absent.')]


def coverage(objective, packet):
    oid = objective.objective_id
    readiness = next((r for r in packet.get('measurement_readiness', []) if r.get('id') == oid), {})
    inputs = packet.get('restored_v3_inputs') or {}
    details = inputs.get('details') or {}
    prop = inputs.get('property') or {}
    rows = []
    for intent_id, purpose, role, label, instruction in INTENTS.get(oid, []):
        reason = None
        if not objective.eligible():
            reason = 'ADDITIONAL_OBJECTIVE_NOT_AUTHORIZED'
        elif readiness.get('relevant') is not True:
            reason = 'ADDITIONAL_OBJECTIVE_NOT_APPLICABLE'
        elif readiness.get('ready') is not True:
            reason = 'ADDITIONAL_OBJECTIVE_MEASUREMENT_NOT_READY'
        elif oid == 'AO01' and not details.get('occasion'):
            reason = 'AO01_CONFIRMED_OCCASION_REQUIRED'
        elif oid == 'AO03' and not (prop.get('address') or prop.get('title')):
            reason = 'AO03_CONFIRMED_LOCATION_REQUIRED'
        rows.append(dict(intent_id=intent_id, purpose=purpose, role=role, label=label,
                         instruction=instruction, ready=reason is None, blocker=reason,
                         direct_construct_measurement=role in ('CORE', 'VALIDATION')))
    return rows
