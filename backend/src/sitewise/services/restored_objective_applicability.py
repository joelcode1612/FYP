"""Read-only, objective-scoped carryover of an existing owner approval.

This does not approve a measurement or a question. AO03 approves investigation
of perceived barriers at a location, not a particular customer travel mode.
"""
from sqlalchemy import text

POLICY='RESTORED-OBJECTIVE-APPLICABILITY/AO03-1'

def ao03_applicability(old,current,original):
    from sitewise.project1.qg_v7_input import _current_justification_hashes
    from sitewise.services.restored_v3_review import SOURCE_SHA,CATALOGUE_VERSION
    result={'policy':POLICY,'applicable':False,'decision_id':str(old.get('decision_id')),
        'original_revision':old.get('assessment_revision'),
        'original_confirmation_id':str(old.get('confirmation_id'))}
    def refuse(reason):return {**result,'reason':reason}
    if (old.get('objective_id')!='AO03' or old.get('finding_key')!='BP05'
            or old.get('decision')!='APPROVED'):
        return refuse('APPROVED_AO03_DECISION_REQUIRED')
    if old.get('rules_source_sha256')!=SOURCE_SHA or old.get('objective_catalogue_version')!=CATALOGUE_VERSION:
        return refuse('OBJECTIVE_RULES_OR_CATALOGUE_CHANGED')
    if _current_justification_hashes(original).get('BP05')!=old.get('justification_sha256'):
        return refuse('ORIGINAL_APPROVAL_JUSTIFICATION_NOT_VERIFIED')
    before=original.get('restored_v3') or {};after=current.get('restored_v3') or {}
    a=before.get('property') or {};b=after.get('property') or {}
    if not a.get('id') or not b.get('id'):
        return refuse('DEFINED_LOCATION_REQUIRED')
    if any(a.get(k)!=b.get(k) for k in ('id','address','latitude','longitude')):
        return refuse('ACCESSIBILITY_TARGET_LOCATION_CHANGED')
    for packet in (original,current):
        readiness=next((r for r in packet.get('measurement_readiness',[]) if r.get('id')=='AO03'),{})
        formats=((packet.get('restored_v3') or {}).get('details') or {}).get('services') or []
        if readiness.get('relevant') is not True or readiness.get('ready') is not True:
            return refuse('ACCESSIBILITY_RELEVANCE_OR_STIMULUS_NOT_ESTABLISHED')
        if not set(formats)&{'Takeaway','Dine-in'}:
            return refuse('PHYSICAL_VISIT_CONTEXT_REQUIRED')
    changed=[]
    for key in ('A5','A6'):
        if (before.get('adaptive') or {}).get(key)!=(after.get('adaptive') or {}).get(key):
            changed.append(key)
    return {**result,'applicable':True,'reason':'SAME_LOCATION_AND_ACCESSIBILITY_CONSTRUCT_REMAINS_RELEVANT',
        'changed_context_fields':changed,'question_revalidation_required_separately':True}

def revalidate_ao03(connection,old,packet):
    row=connection.execute(text("""
        SELECT * FROM public.m2_business_contexts
         WHERE assessment_id=:a AND confirmation_id=:c AND packet_hash=:h
           AND lifecycle_status='PERSISTED'
         ORDER BY created_at DESC LIMIT 1
    """),{'a':str(old['assessment_id']),'c':str(old['confirmation_id']),
          'h':str(old['context_packet_hash'])}).mappings().one_or_none()
    if row is None:
        return {'policy':POLICY,'applicable':False,'reason':'ORIGINAL_APPROVAL_CONTEXT_UNAVAILABLE'}
    from sitewise.services.persisted_business_context_service import PersistedBusinessContextService
    PersistedBusinessContextService._response(dict(row))
    return ao03_applicability(old,packet,row['packet_json'])
