"""Publication forwards the authenticated owner to restricted routing reads."""
from contextlib import contextmanager
from uuid import uuid4

import pytest

from sitewise.services.cq_publication_service import PublicationService
from sitewise.domain.cq_runtime import CqRefused


def test_publication_policy_reader_receives_owner_and_exact_versions():
    seen={}
    def reader(**kwargs):
        seen.update(kwargs);return kwargs['policy'],[],[]
    service=PublicationService(store=object(),rule_reader=reader)
    owner=uuid4()
    service._derive_policy({'items':[{'section':'B_ADDITIONAL','item_id':'q','question_version':'v'}]},
        {'version':'p'},'assessment',14,actor_id=owner)
    assert seen['actor_id']==owner
    assert seen['question_ids']==['q'] and seen['expected_versions']=={'q':'v'}


def test_no_additional_routing_read_for_legacy_fixed_only_document():
    service=PublicationService(store=object(),rule_reader=lambda **k:pytest.fail('unnecessary routing read'))
    p={'version':'legacy'}
    assert service._derive_policy({'items':[{'section':'A_FIXED_CORE','item_id':'Q01'}]},
        p,'assessment',14,actor_id=uuid4())==(p,[],[])


@pytest.mark.parametrize('row,code',[(None,'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND'),
                                   ((15,14),'CQ_PUBLICATION_SOURCE_STALE')])
def test_unowned_or_changed_assessment_cannot_read_routing(monkeypatch,row,code):
    from sitewise.api.v1 import customer_questionnaire as api
    from sitewise.db import m2_session
    class Session:
        def execute(self,*a,**k):return self
        def first(self):return row
    @contextmanager
    def m2(*a,**k):yield Session()
    monkeypatch.setattr(m2_session,'m2_session_for',m2)
    monkeypatch.setattr(api,'_publication_routing_session',lambda *a:pytest.fail('unauthorized routing read'))
    with pytest.raises(CqRefused) as exc:
        api._compile_routing_gates(policy={},assessment_id=uuid4(),revision=14,
            question_ids=['question'],expected_versions={},actor_id=uuid4())
    assert exc.value.code==code
