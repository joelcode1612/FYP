"""Policy for new/active M2 operations; historical read paths are separate."""
from sitewise.modules.decision_engine.domain.restored_v3_stage2 import VERSION

ACTIVE_M2_CODE = "M2V3_RESTORED"


def is_active_m2_instrument(instrument) -> bool:
    """Require the exact authorized instrument; no candidate or legacy fallback."""
    if not instrument:
        return False
    return (
        instrument.get("code", instrument.get("instrument_code")) == ACTIVE_M2_CODE
        and instrument.get("version_tag") == VERSION
        and instrument.get("approval_state") == "AUTHORIZED"
    )
