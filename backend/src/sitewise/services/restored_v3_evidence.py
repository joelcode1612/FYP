"""Authorized Stage 1 property binding and existing catalogue-service reads.

Catalogue access stays on the existing analytics connection, never p1_m2_runtime.
No external measurements or peer values are invented.
"""
from sqlalchemy import text
from sqlmodel import Session
from sitewise.db.session import engine as marketplace_engine
from sitewise.db.analytics_session import analytics_engine
from sitewise.repositories.catalog_repository import CatalogRepository
from sitewise.modules.decision_engine.domain.m2_rules import M2ValidationError

def read_evidence(m2_session,assessment):
    links=m2_session.execute(text('SELECT marketplace_assessment_id FROM public.m2_assessment_links WHERE m2_assessment_id=:id AND user_id=:owner AND revoked_at IS NULL'),{'id':assessment['id'],'owner':assessment['owner_user_id']}).mappings().all()
    if len(links)!=1:raise M2ValidationError('Restored V3 requires one authorized active assessment binding.')
    with Session(marketplace_engine) as session:
        row=session.execute(text('SELECT property_id FROM public.assessment WHERE assessment_id=:id AND user_id=:owner'),{'id':links[0]['marketplace_assessment_id'],'owner':assessment['owner_user_id']}).mappings().first()
        if row is None:raise M2ValidationError('The selected-property assessment is not owned by this account.')
        property_id=row['property_id']
    if not property_id:return {'property':{},'peers':[],'state':'AUTHORIZED_NO_PROPERTY','source':'public.assessment'}
    with Session(analytics_engine) as session:
        repository=CatalogRepository(session)
        evidence=repository.get_restored_v3_property_evidence(property_id)
        if evidence is None:raise M2ValidationError('The selected property could not be retrieved from the catalogue.')
        prop=evidence['property']
        peers=repository.get_restored_v3_peer_evidence(prop.get('state'))
        return {'property':prop,'peers':peers,'state':'CATALOGUE_AND_RECORDED_GEO',
            'source':'fyp.catalogue_properties.source_data',
            'property_evidence':evidence}
