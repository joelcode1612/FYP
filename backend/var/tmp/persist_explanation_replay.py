"""Persist the captured live explanation through the governed pathway.

Replay, not a new dispatch: the candidate is the provider response captured from
attempt 2 (slot 2, run 2f0254e8-…), and the ledger facts it is stored under are
that same attempt's. The service re-derives the evidence packet from the
authenticated readback, re-validates the candidate against it, and only then
writes the row. No provider call is made.
"""
import json
import os
import sys
from uuid import UUID

sys.path.insert(0, 'src')

from sqlalchemy import create_engine

from sitewise.core.config import settings
from sitewise.project1 import explanation_live as live
from sitewise.project1 import explanation_prompt as prompt

OUT = os.path.join(os.path.dirname(__file__),
                   'persist_replay_result.json')
receipt_src = os.path.join(os.path.dirname(__file__),
                           'live_dispatch_result.json.receipt.json')
receipt_doc = json.load(open(receipt_src, encoding='utf-8'))
receipt = receipt_doc['receipt']
candidate = receipt_doc['candidate']

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ASSESSMENT = UUID('df15adf3-be2c-4751-86aa-78fda663cf93')
CAMPAIGN = UUID('de3121ff-8e96-46dc-9330-1cc438b143a5')
SNAPSHOT = UUID('47bae3eb-7f0d-4345-b1f4-87478ab7b18a')
CONTEXT = '137a174c26e08807c26b1cc4841882ff1924be569e7e53d1b4cd7ad283cce7ae'


class ReplayDispatch:
    """Returns the captured candidate; carries the attempt's real ledger facts."""

    def __init__(self, output, receipt):
        self.output = output
        self.receipt = dict(receipt)
        self.calls = 0

    def __call__(self, packet):
        self.calls += 1
        # The packet the service rebuilt must be the one that was dispatched:
        # same snapshot, same context hash. Refuse to validate anything else.
        if packet.get('snapshot_id') != self.receipt.get('snapshot_id') \
                or packet.get('context_id') != self.receipt.get('context_id'):
            raise RuntimeError('replay packet does not match the captured attempt')
        return self.output

    @property
    def last_execution(self):
        return self.receipt


class Principal:
    def __init__(self, user_id):
        self.user_id = user_id


store_engine = create_engine(
    settings.explanation_store_database_url.get_secret_value(),
    hide_parameters=True, pool_pre_ping=True)
from sitewise.project1.explanation_store import PostgresExplanationStore
store = PostgresExplanationStore(
    store_engine, actor_id=str(ACTOR), role='p1ai_runtime',
    allowed_databases=frozenset({settings.explanation_store_expected_database}),
    allowed_port=settings.explanation_store_expected_port)

from sitewise.api.v1.customer_questionnaire import build_ee01_service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
ee01 = build_ee01_service(SyntheticPreviewAuthorization.for_record(
    developer_user_id=ACTOR))

output = candidate  # a dict; execute() validates it into ExplanationOutput
dispatch = ReplayDispatch(output, {
    'snapshot_id': str(SNAPSHOT),
    'context_id': CONTEXT,
    **{k: v for k, v in receipt.items() if k != 'run_id'},
    # The captured receipt predates the run_id fix, so the run identity is
    # restored from the ledger row this attempt is recorded against.
    'run_id': '2f0254e8-7823-49de-a638-3fb7419f8741',
})

from sitewise.services.ee01_explanation_service import Ee01ExplanationService
service = Ee01ExplanationService(
    ee01, store=store, dispatch=dispatch, execution_authorized=True,
    authorized_prompt_version=prompt.PROMPT_VERSION)

body = service.explain(
    ACTOR, ASSESSMENT, CAMPAIGN, SNAPSHOT,
    task_mode='CLAIM_EXPLANATION', claim_ids=[], context_hash=CONTEXT,
    question_id='Q05')

doc = {
    'persisted': True,
    'result_id': body.get('result_id'),
    'execution_kind': body.get('execution_kind'),
    'outcome': body.get('outcome'),
    'llm_execution': body.get('llm_execution'),
    'validation_status': body.get('validation_status'),
    'run_id': body.get('run_id'),
    'attempt_no': body.get('attempt_no'),
    'model_returned': body.get('model_returned'),
    'admitted': body.get('admitted'),
    'insufficient_evidence': (body.get('candidate') or {}).get('insufficient_evidence'),
    'headline': (body.get('candidate') or {}).get('headline'),
    'dispatch_replayed': dispatch.calls,
}
json.dump(doc, open(OUT, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
print(json.dumps(doc, indent=2, ensure_ascii=False))
