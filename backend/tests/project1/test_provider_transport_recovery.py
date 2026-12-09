"""Offline transport regression tests for sitewise.project1.provider.

Copy of the supplied R01 test, bound to the real ``sitewise.project1.contracts``
and extended to cover the model-identity record. No outbound requests:
``httpx.MockTransport`` only.
"""
import json

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.provider import MODEL, ModelRunner, TokenHarbor


class SmallOutput(BaseModel):
    issues: list[str]


class StubPrompt:
    version = 'synthetic-test-v1'
    fingerprint = 'synthetic-only'

    def messages(self, packet, schema):
        return [{'role': 'user', 'content': 'synthetic only'}]


class StubLedger:
    def __init__(self):
        # The real ledger carries the run identity and the provider writes it into
        # the governed receipt. A double without it fails before any transport
        # assertion runs, which silently retired this whole suite: six tests were
        # reporting an attribute error rather than the behaviour they name.
        self.run_id = 'stub-run-transport-recovery'
        self.reservations = []
        self.reservation_kwargs = []
        self.finishes = []
        self.finish_kwargs = []

    def reserve(self, *args, **kwargs):
        # Positional arguments stay flat because these tests index them; the
        # keyword arguments are recorded beside them rather than merged in.
        self.reservations.append(args)
        self.reservation_kwargs.append(kwargs)
        return len(self.reservations)

    def finish(self, *args, **kwargs):
        # DD-055 records two bounded provider facts with the receipt
        # (``model_returned``, ``provider_response_status``). The double accepts
        # them rather than asserting an older signature: these tests are about
        # transport behaviour, and a double that cannot accept what the real
        # ledger accepts tests the double instead of the code.
        self.finishes.append(args)
        self.finish_kwargs.append(kwargs)


class StubDisclosure:
    def require_current(self, stage, packet, endpoint, model):
        assert stage == 'BDJ'
        assert packet['synthetic'] is True


def _runner(handler, *, identity_exception=False, model=None):
    ledger = StubLedger()
    provider = TokenHarbor(
        SecretStr('test-secret-not-real'),
        enabled=True,
        identity_exception=identity_exception,
        transport=httpx.MockTransport(handler),
        **({'model': model} if model else {}),
    )
    runner = ModelRunner(provider, ledger, {'BDJ': StubPrompt()}, disclosure=StubDisclosure())
    return runner, ledger


def _ok_body(content: str, model: str = MODEL) -> dict:
    return {'model': model,
            'choices': [{'finish_reason': 'stop', 'message': {'content': content}}]}


def test_bad_gzip_header_fails_closed_and_consumes_exactly_one_attempt():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers['accept-encoding'] == 'identity'
        return httpx.Response(
            200,
            headers={'Content-Encoding': 'gzip', 'Content-Type': 'application/json'},
            content=b'{"model":"not-compressed"}',
        )

    runner, ledger = _runner(handler)
    with pytest.raises(WorkflowHeld, match='E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN'):
        runner('BDJ', {'synthetic': True}, SmallOutput)
    assert len(requests) == 1
    assert len(ledger.reservations) == 1
    assert len(ledger.finishes) == 1
    assert ledger.finishes[0][1] == 'unknown_outcome'
    assert ledger.finishes[0][2] is None
    assert runner.last_identity is None


def test_valid_uncompressed_response_survives_and_finishes_returned():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers['accept-encoding'] == 'identity'
        return httpx.Response(200, json=_ok_body(json.dumps({'issues': []})))

    runner, ledger = _runner(handler)
    assert runner('BDJ', {'synthetic': True}, SmallOutput) == {'issues': []}
    assert len(requests) == 1
    assert ledger.finishes[0][1] == 'returned'


def test_structured_output_failure_is_not_mistaken_for_decode_unknown():
    def handler(request):
        return httpx.Response(200, json={'model': MODEL, 'choices': []})

    runner, ledger = _runner(handler)
    with pytest.raises(WorkflowHeld, match='PROVIDER_INCOMPLETE_RESPONSE'):
        runner('BDJ', {'synthetic': True}, SmallOutput)
    assert ledger.finishes[0][1] == 'rejected'


def test_exact_model_identity_is_recorded_as_verified():
    def handler(request):
        return httpx.Response(200, json=_ok_body(json.dumps({'issues': []})))

    runner, _ = _runner(handler)
    runner('BDJ', {'synthetic': True}, SmallOutput)
    assert runner.last_identity == {
        'requested_model': MODEL,
        'returned_model': MODEL,
        'classification': 'EXACT_MATCH',
        'identity_verified': True,
    }


def test_unqualified_model_is_accepted_only_as_the_documented_free_tier_alias():
    # The provider documents ``:free`` as a separate callable id that draws on
    # the free allowance and states it is the same underlying model as its paid
    # id, and its responses name the underlying model. So the qualified request
    # answered by the unqualified name is a *verified* alias, not a tolerance,
    # and it is accepted without any development flag being enabled.
    #
    # This test used to assert a refusal here and then an excusal only when
    # ``identity_exception=True``. The excusal branch could never fire for
    # anything except a ``:free`` model, which is exactly this pair, so it was
    # one answer too many and has been removed. What must still hold is the
    # boundary: nothing outside the documented pair is accepted.
    qualified = f'{MODEL}:free'
    unqualified = MODEL

    def handler(request):
        return httpx.Response(200, json=_ok_body(json.dumps({'issues': []}), model=unqualified))

    alias_runner, alias_ledger = _runner(handler, model=qualified)
    assert alias_runner('BDJ', {'synthetic': True}, SmallOutput) == {'issues': []}
    assert alias_runner.last_identity == {
        'requested_model': qualified,
        'returned_model': unqualified,
        'classification': 'DOCUMENTED_FREE_TIER_ALIAS',
        'identity_verified': True,
        'alias_applied': True,
        'alias_source': 'https://tokenharbor.ai/docs/api/models',
    }
    # The provenance has to survive into the persisted receipt, not just the
    # in-memory identity: a reader of the record must be able to see which rule
    # accepted the returned id and where that rule comes from.
    assert alias_runner.last_execution['identity_classification'] == 'DOCUMENTED_FREE_TIER_ALIAS'
    assert alias_runner.last_execution['identity_alias'] == {
        'applied': True, 'source': 'https://tokenharbor.ai/docs/api/models'}
    assert alias_runner.last_execution['identity_verified'] is True

    # The alias is single-valued: a neighbouring model name is still refused,
    # with or without the development flag.
    def neighbour(request):
        return httpx.Response(200, json=_ok_body(json.dumps({'issues': []}),
                                                 model=f'{unqualified}-other'))

    for flag in (False, True):
        runner, ledger = _runner(neighbour, identity_exception=flag, model=qualified)
        with pytest.raises(WorkflowHeld, match='PROVIDER_MODEL_MISMATCH'):
            runner('BDJ', {'synthetic': True}, SmallOutput)
        assert ledger.finishes[0][1] == 'rejected'


def test_identity_record_never_leaks_from_an_earlier_call():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json=_ok_body(json.dumps({'issues': []})))
        return httpx.Response(500, json={'error': 'synthetic'})

    runner, ledger = _runner(handler)
    runner('BDJ', {'synthetic': True}, SmallOutput)
    assert runner.last_identity['identity_verified'] is True

    # The second dispatch fails before any envelope is parsed. It must not
    # inherit the first call's verified identity.
    with pytest.raises(WorkflowHeld, match='PROVIDER_TEMPORARILY_UNAVAILABLE'):
        runner('BDJ', {'synthetic': True}, SmallOutput)
    assert len(calls) == 2
    assert runner.last_identity is None
    assert ledger.finishes[1][1] == 'rejected'
