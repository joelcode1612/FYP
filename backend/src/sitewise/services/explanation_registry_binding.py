"""One registry resolution path for explanation generation and result readback."""
from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.explanation_registry import load_registry


def for_snapshot(ee01,*,actor,assessment_id,campaign_id,snapshot_id,snapshot):
    if not str(snapshot.get('slot_id') or '').startswith('v7:'):
        return load_registry()
    resolve=getattr(ee01,'dynamic_question_registry',None)
    if not callable(resolve):
        raise CqRefused('DYNAMIC_EXPLANATION_SOURCE_UNAVAILABLE',409)
    bundle=resolve(actor,assessment_id,campaign_id,snapshot_id)
    if bundle.question_version!=str(snapshot['question_version']):
        raise CqRefused('DYNAMIC_EXPLANATION_QUESTION_VERSION_MISMATCH',409)
    return bundle.registry
