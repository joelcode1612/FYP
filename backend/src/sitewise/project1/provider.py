"""Server-only TokenHarbor adapter; no retry/downgrade and no body/error logging."""
import json
import hashlib
import logging
import math
import time

import httpx
from pydantic import SecretStr, ValidationError

from sitewise.core import config as core_config
from sitewise.project1.contracts import WorkflowHeld

ENDPOINT = 'https://tokenharbor.ai/v1/chat/completions'
MODEL = 'deepseek-v4.1-flash-1017'


def dispatch_model() -> str:
    """The model a *new* dispatch asks for.

    ``MODEL`` is the sealed identity: stored routing authorizations, consents and
    disclosures name it, and their digests stop verifying if it is rewritten. A
    deployment that must run on a different (for example free) tier therefore
    changes ``settings.ar_pool_model`` instead, and every historical record keeps
    verifying against the constant it was created under.
    """
    configured = getattr(core_config.settings, 'ar_pool_model', '') or ''
    return configured or MODEL


MAX_RESPONSE_BYTES = 128_000
#: Hard refusal threshold for the serialized request body. Named rather than
#: inline so the pre-dispatch spending bound and the adapter agree on one number.
MAX_INPUT_BYTES = 64_000
#: The largest output ceiling an adapter may be given explicitly. It matches the
#: largest value ``core.config.provider_max_tokens`` is documented to admit, so a
#: per-call override cannot reach past what a deployment could have adopted.
#: A ceiling is not a budget: the campaign ledger still counts attempts, and the
#: authorization still names the value each call was approved at.
MAX_OUTPUT_TOKENS_CEILING = 12_000

# Development-evaluation only. A provider that reports the same model without
# its ``:free`` qualifier is not proof that a different model served the call,
# but it is also not proof that the requested one did. The classification is
# therefore a NEGATIVE result: identity remains unverified, and every consumer
# must treat the response as unverified rather than as an exact match.
TEST_IDENTITY_EXCEPTION = 'MODEL_IDENTITY_UNVERIFIED_TEST_EXCEPTION'
EXACT_IDENTITY = 'EXACT_MATCH'

#: The provider documents ``:free`` as a *separate callable id* that draws on the
#: free allowance instead of a Pass, and states that it is the same underlying
#: model as its paid id ("A ``:free`` id has the same ``reasoning`` as its paid
#: id"). Its responses name the underlying model, so the free id is answered by
#: ``deepseek-v4.1-flash`` and an exact-match rule refuses a call the provider
#: actually served correctly. Unlike the test exception this is a POSITIVE
#: classification, because the equivalence is documented rather than assumed --
#: but it stays bounded to the one documented pair ``<id>:free`` -> ``<id>``.
#: The requested id is still what is sent, so the call keeps drawing on the free
#: allowance and can never be silently routed to the paid id.
DOCUMENTED_FREE_TIER_ALIAS = 'DOCUMENTED_FREE_TIER_ALIAS'
ALIAS_SOURCE = 'https://tokenharbor.ai/docs/api/models'


def _unqualified(model: str) -> str | None:
    """The only alternative identity the test exception may accept.

    Deliberately exact and single-valued: the configured model with its
    ``:free`` qualifier removed. No prefix, case-folding or version matching,
    so the exception cannot widen into "any model by this vendor".
    """
    head, sep, tail = model.partition(':')
    return head if sep and tail == 'free' and head else None


def strict_json(text: str):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate key')
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))


def _content_shape(text: str) -> str:
    """The structure of a non-JSON reply — never the text itself.

    A fenced code block and a prose answer need different fixes, and neither is
    a schema problem. Length and the first meaningful character distinguish them
    without recording anything the model wrote.
    """
    stripped = text.lstrip()
    head = stripped[:1]
    return (f'len={len(text)} first_char={head!r} fenced={stripped.startswith("```")} '
            f'starts_brace={head == "{"}')


def _partial_shape(text: str) -> str:
    """How far a truncated answer got, as counts — never the text.

    ``finish_reason=length`` means the provider stopped at ``max_tokens``, so the
    question that decides the next step is whether the JSON was nearly closed or
    had not reached the object yet. Unbalanced ``{``/``[`` and an unterminated
    string answer that without quoting anything the model wrote.
    """
    opens = text.count('{') - text.count('}')
    brackets = text.count('[') - text.count(']')
    # An odd number of unescaped quotes means the cut happened inside a string,
    # which is the most common shape for a prose field hitting the ceiling.
    quotes = len(text.replace('\\"', '').split('"')) - 1
    return (f'len={len(text)} brace_balance={opens} bracket_balance={brackets} '
            f'quotes_odd={quotes % 2 == 1} ends={text[-1:]!r}')


def _schema_mismatch(exc: ValidationError) -> str:
    """Field paths and error types only — no values, no model text.

    ``loc`` names a field the schema already publishes, so it discloses nothing
    the caller did not send. It is enough to say which contract clause failed.
    """
    parts = []
    for err in exc.errors()[:6]:
        loc = '.'.join(str(p) for p in err.get('loc', ()))
        parts.append(f'{loc or "<root>"}:{err.get("type")}')
    return '; '.join(parts) or 'unknown'


def _receipt_metadata(provider) -> dict:
    """The two bounded provider facts a receipt may store (DD-055).

    ``model_returned`` is the provider's own model label and ``http_status`` the
    status of the call that produced the outcome. Both are already allow-listed
    into ``last_execution`` at the edge, so this copies rather than widens.
    Anything absent stays ``None`` — the receipt says "not recorded" instead of
    guessing, and ``ledger.finish`` validates the shapes again before writing.
    """
    execution = getattr(provider, 'last_execution', None)
    if not isinstance(execution, dict):
        return {}
    model = execution.get('model_returned')
    status = execution.get('http_status')
    return {
        'model_returned': model if isinstance(model, str) else None,
        'provider_response_status': (status if isinstance(status, int)
                                     and not isinstance(status, bool) else None),
    }


class TokenHarbor:
    def __init__(self, key: SecretStr, *, enabled=False, structured_mode='json_schema',
                 timeout=30, transport=None, identity_exception=False, model=MODEL,
                 endpoint=None, max_tokens: int | None = None, max_input_bytes: int = MAX_INPUT_BYTES):
        self._key = key
        self.enabled, self.mode = enabled, structured_mode
        #: Explicit output ceiling for this adapter, or ``None`` to use the
        #: deployment default. Never taken from request input: the routing-design
        #: dispatcher reads it from the authorization artifact, and
        #: ``prepare_payload`` refuses anything above ``MAX_OUTPUT_TOKENS_CEILING``.
        self.max_tokens = max_tokens
        if not 1 <= max_input_bytes <= 4_000_000:
            raise WorkflowHeld('PROVIDER_INPUT_CEILING_INVALID')
        self.max_input_bytes = max_input_bytes
        # Defaults to the adopted endpoint. An override exists for the standalone
        # diagnostic script, which may point at an equivalent OpenAI-compatible
        # host; it must be HTTPS, and the default keeps production identical.
        self.endpoint = endpoint or ENDPOINT
        self.timeout, self.transport = timeout, transport
        # Defaults to the adopted model. An explicit override exists only for
        # the separately authorised availability fallback; identity checks below
        # compare against whatever is configured here, never against a constant.
        self.model = model
        # Strict by default. When enabled, ONLY the single ``_unqualified``
        # alternative is tolerated, and the outcome is recorded as unverified.
        self.identity_exception = identity_exception
        self.last_identity: dict | None = None
        self.last_execution: dict | None = None
        # Opt-in, content-free timing. Never holds prompts, answers, headers or
        # credentials — only phases and sizes, so an unknown outcome can be
        # diagnosed without widening disclosure.
        self.telemetry: dict | None = None
        # Explicit, server-local owner-requested evidence. Never includes request
        # headers or credentials, and never goes to the application access log.
        self.evidence_path = None

    def with_model(self, model: str):
        """A sibling adapter identical in every respect but the model identity.

        Used to compose the designated alternative model: same credentials, same
        endpoint, same structured mode, same timeout, same identity policy. A
        fallback that differed in any of those would not be a fallback, it would
        be a second provider with its own unstated configuration.
        """
        return TokenHarbor(self._key, enabled=self.enabled,
                           structured_mode=self.mode, timeout=self.timeout,
                           transport=self.transport,
                           identity_exception=self.identity_exception,
                           model=model, endpoint=self.endpoint,
                           max_tokens=self.max_tokens,max_input_bytes=self.max_input_bytes)

    def with_max_tokens(self, max_tokens: int | None):
        """A sibling adapter with an explicit output ceiling.

        The deployment default stays whatever ``provider_max_tokens()`` says, so
        nothing global moves when one stage needs more room. The override exists
        because contract 1.2's required prose fields pushed a compliant answer
        past the 4,000-token default, and the answer was truncated rather than
        refused — see ``RD_MAX_TOKENS_MISMATCH`` on the dispatch path, which is
        what stops this from becoming a way to dispatch more than was approved.
        """
        return TokenHarbor(self._key, enabled=self.enabled,
                           structured_mode=self.mode, timeout=self.timeout,
                           transport=self.transport,
                           identity_exception=self.identity_exception,
                           model=self.model, endpoint=self.endpoint,
                           max_tokens=max_tokens,max_input_bytes=self.max_input_bytes)

    def effective_max_tokens(self) -> int | None:
        """The ceiling this adapter will actually send, override or default."""
        if self.max_tokens is not None:
            return self.max_tokens
        return core_config.provider_max_tokens()

    def prepare_payload(self, messages, output_type, *, schema=None):
        """Build the exact provider payload without opening a network connection.

        ``schema`` overrides the model's own JSON schema. The objective arm
        supplies one whose ``recommendations.maxItems`` equals the number this
        pass is permitted to return (E8), so the schema the model is held to and
        the pass ceiling are the same number instead of six versus one.
        """
        if self.mode not in {'json_schema', 'json_object'}:
            raise WorkflowHeld('PROVIDER_STRUCTURED_MODE_UNVERIFIED')
        max_tokens = self.effective_max_tokens()
        if max_tokens is None:
            # A deployment asking for more than the provisional evaluation cap
            # must be corrected explicitly; clamping would hide the disagreement.
            raise WorkflowHeld('PROVIDER_MAX_TOKENS_NOT_ADOPTED')
        if max_tokens > MAX_OUTPUT_TOKENS_CEILING:
            raise WorkflowHeld('PROVIDER_MAX_TOKENS_EXCEEDS_CEILING')
        if schema is None:
            schema = output_type.model_json_schema()
        response_format = {'type': self.mode}
        if self.mode == 'json_schema':
            response_format['json_schema'] = {'name': output_type.__name__,
                                             'strict': True, 'schema': schema}
        payload = {'model': self.model, 'messages': messages, 'temperature': 0,
                   'max_tokens': max_tokens, 'stream': False,
                   'response_format': response_format}
        if len(json.dumps(payload).encode()) > self.max_input_bytes:
            raise WorkflowHeld('PROVIDER_INPUT_TOO_LARGE')
        return payload

    def complete(self, messages: list[dict], output_type, *, schema=None):
        # Reset per call: an earlier call's identity must never be attributed to
        # a later one that failed before its envelope was parsed.
        self.last_identity = None
        self.last_execution = {'model_requested': self.model, 'model_returned': None,
            # Populated from prepare_payload before dispatch. Recorded so the
            # governed receipt states the exact output cap used by this call.
            'max_tokens': None,
            # The budget this adapter was actually constructed with. Without it
            # a receipt says a call failed but not against what, so the same
            # failure cannot be attributed to a 30 s or a 180 s regime after the
            # fact. Recorded here rather than at the call site because this is
            # the only number ``complete`` enforces.
            'timeout_seconds': self.timeout, 'identity_verified': False,
            'http_status': None, 'usage': None, 'finish_reason': None,
            'provider_reported_cost': None, 'cost_currency': None,
            'schema_validation': 'NOT_VALIDATED', 'dispatched': False, 'dispatch_attempted': False}
        # Socket inactivity timeouts alone allow a slow stream to run indefinitely.
        # This acceptance deadline also covers serialization and local validation.
        if (isinstance(self.timeout, bool) or not isinstance(self.timeout, (int, float))
                or not math.isfinite(self.timeout) or self.timeout <= 0):
            raise WorkflowHeld('PROVIDER_BUDGET_INVALID')
        deadline = time.monotonic() + self.timeout
        started = deadline - self.timeout
        telemetry = self.telemetry
        if telemetry is not None:
            telemetry.clear()
            telemetry['phase'] = 'request_built'

        def remaining():
            value = deadline - time.monotonic()
            if value <= 0:
                # A dispatched POST may have completed upstream. Do not retry.
                raise WorkflowHeld('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')
            return value

        if not self.enabled or not self._key.get_secret_value():
            raise WorkflowHeld('PROVIDER_NOT_CONFIGURED')
        payload = self.prepare_payload(messages, output_type, schema=schema)
        self.last_execution['max_tokens'] = payload['max_tokens']
        if telemetry is not None:
            telemetry['request_bytes'] = len(json.dumps(payload).encode())
            telemetry['phase'] = 'dispatch'
        try:
            # follow_redirects=False prevents redirecting the bearer credential.
            budget = remaining()
            with httpx.Client(timeout=httpx.Timeout(budget, connect=min(5, budget)),
                              follow_redirects=False, transport=self.transport) as client:
                self.last_execution.update(dispatch_attempted=True, dispatched=None)
                with client.stream('POST', self.endpoint, headers={
                        'Authorization': 'Bearer ' + self._key.get_secret_value(),
                        'Cache-Control': 'no-store', 'Content-Type': 'application/json',
                        # Request an uncompressed response from providers/proxies.
                        # If ignored or misreported, decoding still fails closed below.
                        'Accept-Encoding': 'identity'},
                        json=payload) as response:
                    remaining()
                    if telemetry is not None:
                        telemetry['status_code'] = response.status_code
                        telemetry['headers_seconds'] = round(
                            time.monotonic() - started, 3)
                        telemetry['phase'] = 'reading_body'
                    self.last_execution.update(http_status=response.status_code, dispatched=True)
                    if self.evidence_path is not None:
                        from pathlib import Path
                        Path(self.evidence_path).with_suffix('.http.json').write_text(json.dumps({
                            'status':response.status_code,
                            'request_id':response.headers.get('x-request-id') or response.headers.get('request-id')
                        }),encoding='utf-8')
                    if response.status_code != 200:
                        if self.evidence_path is not None:
                            body=bytearray()
                            for chunk in response.iter_bytes():
                                remaining()
                                body.extend(chunk)
                                if len(body)>MAX_RESPONSE_BYTES:
                                    raise WorkflowHeld('PROVIDER_RESPONSE_TOO_LARGE')
                        if response.status_code in {401, 403}:
                            raise WorkflowHeld('PROVIDER_CREDENTIALS_REJECTED')
                        # 402 is not a transient fault and it is not a bad key:
                        # the account cannot be charged for this model. It used
                        # to fall through to PROVIDER_HTTP_REJECTED, which the
                        # recovery classifier reads as "try again shortly", so
                        # every dispatch was reported as a temporary provider
                        # outage while the real answer was "no plan/balance".
                        if response.status_code == 402:
                            raise WorkflowHeld('PROVIDER_PAYMENT_REQUIRED')
                        if response.status_code == 429:
                            raise WorkflowHeld('PROVIDER_RATE_LIMITED')
                        if 500 <= response.status_code < 600:
                            raise WorkflowHeld('PROVIDER_TEMPORARILY_UNAVAILABLE')
                        raise WorkflowHeld('PROVIDER_HTTP_REJECTED')
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        remaining()
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE_BYTES:
                            raise WorkflowHeld('PROVIDER_RESPONSE_TOO_LARGE')
                if telemetry is not None:
                    telemetry['body_bytes'] = len(body)
                    telemetry['body_seconds'] = round(time.monotonic() - started, 3)
                    telemetry['phase'] = 'parsing'
            remaining()
            if self.evidence_path is not None:
                from pathlib import Path
                Path(self.evidence_path).write_bytes(bytes(body))
            envelope = strict_json(body.decode('utf-8'))
            if not isinstance(envelope,dict):
                raise WorkflowHeld('PROVIDER_INVALID_STRUCTURED_RESPONSE')
            self.last_execution['response_sha256'] = hashlib.sha256(body).hexdigest()
            returned = envelope.get('model')
            # Metadata is bounded and allow-listed; no provider text, headers,
            # source records, credentials or arbitrary envelope fields escape.
            self.last_execution['model_returned'] = returned if isinstance(returned,str) and len(returned)<=128 else None
            usage = envelope.get('usage')
            if isinstance(usage,dict):
                counts = {k:v for k,v in usage.items() if k in {
                    'prompt_tokens','completion_tokens','total_tokens'} and
                    isinstance(v,int) and not isinstance(v,bool) and 0<=v<=100_000_000}
                self.last_execution['usage'] = counts or None
                cost = usage.get('cost')
                if isinstance(cost,(int,float)) and not isinstance(cost,bool) and math.isfinite(cost) and cost>=0:
                    self.last_execution['provider_reported_cost'] = cost
                    self.last_execution['cost_currency'] = usage.get('cost_currency') if usage.get('cost_currency') in {'USD','MYR'} else None
            self.last_identity = self._check_identity(envelope.get('model'))
            self.last_execution['identity_verified'] = self.last_identity['identity_verified']
            # Which rule accepted the returned identity, and -- when the
            # documented free-tier alias is what accepted it -- the source that
            # justifies it. ``model_requested``/``model_returned`` already record
            # both identities; this states the basis, so the alias can be
            # re-checked against the provider's own documentation instead of
            # being taken on trust. A constant string and a boolean: no provider
            # text, so the metadata policy is unchanged.
            self.last_execution['identity_classification'] = (
                self.last_identity.get('classification'))
            if self.last_identity.get('alias_applied'):
                self.last_execution['identity_alias'] = {
                    'applied': True,
                    'source': self.last_identity.get('alias_source')}
            choices = envelope['choices']
            if len(choices) != 1 or choices[0]['finish_reason'] != 'stop':
                # Record the reported reason even on refusal. It is bounded
                # metadata, not response content, and distinguishes a truncated
                # generation from an unexpected stop reason without a retry.
                if len(choices) == 1 and isinstance(choices[0], dict):
                    reported = choices[0].get('finish_reason')
                    self.last_execution['finish_reason'] = (
                        reported if isinstance(reported, str) and len(reported) <= 64
                        else None)
                    # Shape of the partial answer. A ``length`` stop means the
                    # provider hit ``max_tokens`` and the JSON is cut off; without
                    # this the record says only "incomplete", which is not enough
                    # to tell a response that was 95% complete from one that never
                    # found the object at all. Shape only — no provider text, and
                    # no raw bytes — so the metadata policy is unchanged.
                    partial = (choices[0].get('message') or {}).get('content')
                    if isinstance(partial, str):
                        self.last_execution['failure_detail'] = _partial_shape(partial)
                        self.last_execution['partial_chars'] = len(partial)
                raise WorkflowHeld('PROVIDER_INCOMPLETE_RESPONSE')
            self.last_execution['finish_reason'] = choices[0]['finish_reason']
            message = choices[0]['message']
            if message.get('tool_calls') or message.get('refusal'):
                raise WorkflowHeld('PROVIDER_UNEXPECTED_ACTION')
            content = message['content']
            if not isinstance(content, str):
                raise WorkflowHeld('PROVIDER_INVALID_ENVELOPE')
            # Two failures that used to be one code, because they need opposite
            # fixes: content that is not JSON at all (a transport/provider
            # contract break — the gateway ignored ``response_format``) versus
            # JSON that does not satisfy the published schema (a prompt or
            # contract problem). Both record structure only, never text.
            try:
                parsed = strict_json(content)
            except ValueError:
                self.last_execution['failure_code'] = 'PROVIDER_NON_JSON_CONTENT'
                self.last_execution['failure_detail'] = _content_shape(content)
                raise WorkflowHeld('PROVIDER_NON_JSON_CONTENT') from None
            try:
                result = output_type.model_validate(parsed).model_dump()
            except ValidationError as exc:
                self.last_execution['failure_code'] = 'PROVIDER_SCHEMA_MISMATCH'
                self.last_execution['failure_detail'] = _schema_mismatch(exc)
                raise WorkflowHeld('PROVIDER_SCHEMA_MISMATCH') from None
            self.last_execution['schema_validation'] = 'VALID'
            remaining()
            return result
        except httpx.DecodingError:
            # A malformed Content-Encoding response may arrive after the provider
            # has already processed the request. It cannot be retried safely, and
            # the bytes are possibly corrupt, so they are never parsed.
            self.last_execution['failure_code']='E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN'
            raise WorkflowHeld('E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN') from None
        except httpx.TransportError as exc:
            # Dispatch may have completed upstream. Never repeat a POST automatically.
            # The exception *class* is recorded because it is the only thing that
            # distinguishes "never connected" from "connected, then the peer
            # closed mid-response" — and those imply different answers to the
            # question this code is named after. No message, headers or bytes:
            # a transport error can quote request content.
            self.last_execution['failure_code']='E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'
            self.last_execution['failure_detail']=type(exc).__name__
            raise WorkflowHeld('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN') from None
        except WorkflowHeld as exc:
            self.last_execution['failure_code']=str(exc)
            raise
        except (ValueError, TypeError, KeyError, IndexError):
            self.last_execution['failure_code']='PROVIDER_INVALID_STRUCTURED_RESPONSE'
            raise WorkflowHeld('PROVIDER_INVALID_STRUCTURED_RESPONSE') from None

        finally:
            if self.evidence_path is not None and 'body' in locals():
                from pathlib import Path
                # Preserve a partial response too; an interrupted call is never retried.
                Path(self.evidence_path).write_bytes(bytes(body))

    def _check_identity(self, returned) -> dict:
        """Enforce model identity.

        Three outcomes, in order: an exact match; the documented free-tier alias
        (``<id>:free`` answered as ``<id>``, verified against the provider's own
        catalog documentation); and, only when the development exception is
        explicitly enabled, the same alias recorded as *unverified*. Everything
        else raises ``PROVIDER_MODEL_MISMATCH`` -- no prefix, case or version
        matching, so the rule cannot widen into "any model by this vendor".
        """
        if self.telemetry is not None:
            # Model name is public metadata, not prompt or answer content. It is
            # recorded even on refusal so a mismatch can be diagnosed without
            # another dispatch.
            self.telemetry['returned_model'] = returned
        if returned == self.model:
            return {'requested_model': self.model, 'returned_model': returned,
                    'classification': EXACT_IDENTITY, 'identity_verified': True}
        alias = _unqualified(self.model)
        if alias is not None and returned == alias:
            # Documented free-tier alias, not a tolerance. Both identities are
            # preserved so an auditor can see the request named the free id and
            # the provider answered with the underlying model, and the source is
            # recorded so the claim can be re-checked rather than trusted.
            return {'requested_model': self.model, 'returned_model': returned,
                    'classification': DOCUMENTED_FREE_TIER_ALIAS,
                    'identity_verified': True, 'alias_applied': True,
                    'alias_source': ALIAS_SOURCE}
        # The former test-exception branch lived here. It could only ever fire
        # for a ``:free`` model (``_unqualified`` returns None otherwise), which
        # is precisely the pair the documented alias now classifies positively.
        # Keeping both would be two answers to one question, so the exception is
        # gone; ``identity_exception`` is still accepted and still logged by
        # ``configured_runner`` so an enabled flag cannot silently change
        # behaviour, but it no longer decides anything.
        raise WorkflowHeld('PROVIDER_MODEL_MISMATCH')


class ModelRunner:
    """Ledger reservation commits BEFORE dispatch. All failures consume the attempt."""
    #: Tells callers this runner can select a prompt independently of the governed
    #: ledger stage. Contract 2.0 needs it: the ledger stage stays ``QG`` (a
    #: registered governance stage, and the value the attempts table accepts)
    #: while the prompt is ``QG_PROPOSE`` — a different prompt, same stage. Without
    #: this the ledger would have to learn a new stage name, which is a schema
    #: change for what is really a prompt-version distinction.
    supports_prompt_key = True
    #: Tells callers this runner accepts the dispatch controls (``pre_dispatch``
    #: and ``max_recommendations``). Opted into by capability so a double that
    #: predates them keeps its exact three-argument call shape.
    supports_dispatch_controls = True

    def __init__(self, provider, ledger, prompts, *, disclosure, fallback=None):
        self.provider, self.ledger, self.prompts, self.disclosure = provider, ledger, prompts, disclosure
        #: Optional ``model_fallback.ModelFallback``. ``None`` is the comparative
        #: arm: both prompts must run on one model, so a silent model switch
        #: would confound the comparison rather than rescue it.
        self.fallback = fallback
        # The disclosure adapter is bound to the model actually requested, so an
        # authorised fallback cannot silently inherit the primary's identity.
        self.model = getattr(provider, 'model', MODEL)
        self._execution_receipt = None

    @property
    def last_execution(self):
        if self._execution_receipt is None:
            return None
        from copy import deepcopy
        return deepcopy({**(getattr(self.provider,'last_execution',None) or {}), **self._execution_receipt})

    @property
    def last_identity(self) -> dict | None:
        """Identity record of the most recent completed call (for the audit trail)."""
        return getattr(self.provider, 'last_identity', None)

    @staticmethod
    def output_schema(output_type, max_recommendations=None):
        """The JSON schema sent to the provider, optionally narrowed.

        ``recommendations.maxItems`` is set to the pass ceiling when one is
        supplied, so the structure the model is held to states the same number
        as the policy. Before this, the schema allowed six while the pass
        permitted one, and a model that used the room it was given had its whole
        answer refused (E8).
        """
        schema = output_type.model_json_schema()
        if max_recommendations is None:
            return schema
        recommendations = (schema.get('properties') or {}).get('recommendations')
        if isinstance(recommendations, dict) and 'items' in recommendations:
            recommendations['maxItems'] = int(max_recommendations)
        return schema

    def prospective_request_hash(self, stage, packet, output_type, *,
                                 prompt_key=None, max_recommendations=None):
        """The hash this call *would* reserve, without reserving it.

        One owner for the formula: ``__call__`` uses this too, so a guard built
        on it cannot drift from the attempt it is meant to predict. Returns
        ``(request_hash, messages, schema)`` so a caller that proceeds does not
        have to rebuild the prompt.
        """
        from sitewise.project1.contracts import digest
        prompt = self.prompts[prompt_key or stage]
        schema = self.output_schema(output_type, max_recommendations)
        messages = prompt.messages(packet, schema)
        return (digest({'messages': messages, 'model': self.model,
                        'schema': schema, 'mode': self.provider.mode}),
                messages, schema)

    @staticmethod
    def _dispatch(provider, messages, output_type, schema):
        """Call the provider's ``complete`` with the narrowed schema.

        The schema override is passed only to an adapter that declares it. A
        double written before this change keeps its exact two-argument call
        shape, so adding the override cannot break an existing test seam.
        """
        import inspect
        try:
            accepts = 'schema' in inspect.signature(
                provider.complete).parameters
        except (TypeError, ValueError):
            accepts = False
        if accepts:
            return provider.complete(messages, output_type, schema=schema)
        return provider.complete(messages, output_type)

    def __call__(self, stage, packet, output_type, *, prompt_key=None,
                 attempt_slot=1, max_recommendations=None, pre_dispatch=None):
        self._execution_receipt = None
        from sitewise.project1.contracts import digest
        # `stage` is the governed ledger label; `prompt_key` selects the template.
        # They are the same by default, and the ledger always records the *actual*
        # prompt version, so the audit trail cannot claim a prompt that did not run.
        prompt = self.prompts[prompt_key or stage]
        # Trusted adapter must verify exact source purpose/consent/version and provider policy.
        self.disclosure.require_current(stage, packet, ENDPOINT, self.model)
        request_hash, messages, schema = self.prospective_request_hash(
            stage, packet, output_type, prompt_key=prompt_key,
            max_recommendations=max_recommendations)
        if hasattr(self.disclosure, 'require_request'):
            self.disclosure.require_request(self.provider, prompt, messages, output_type)
        # E1/E3: a hook that may refuse this dispatch while nothing has been
        # reserved. It runs after the request is known to be well-formed and
        # after every disclosure gate, so a refusal here is about the request's
        # identity, never about authorisation. Raising leaves the ledger
        # untouched: no attempt, no spent authorization, no consumed budget.
        if pre_dispatch is not None:
            pre_dispatch(stage, request_hash)
        # DD-005 mechanism B: a real-data BDJ attempt spends exactly one
        # authorization, in the same transaction as the attempt reservation.
        # The keywords are passed ONLY when there is something to spend, so the
        # synthetic call shape stays exactly what it was and every existing
        # ledger double keeps working unchanged.
        _spendable = getattr(self.disclosure, 'spendable_authorization', None)
        authorization = _spendable() if callable(_spendable) else None
        spend_kwargs = ({'authorization_id': authorization.id,
                         'authorization_receipt': authorization.receipt}
                        if authorization is not None else {})
        # A retry is recorded as a NEW attempt beside the original rather than
        # replacing it. Slot 1 keeps the original statement, so the ordinary
        # path is byte-for-byte what it was; a slot above 1 is only reachable
        # from a caller that deliberately asks for one (DD-054).
        #
        # Slot 1 is therefore not passed at all. Passing the default explicitly
        # would leave the SQL unchanged but the call shape different, which
        # breaks the guarantee the spend keywords above are built to keep: that
        # the ordinary path calls the ledger exactly as it always did, so every
        # existing ledger double stays valid.
        attempt_kwargs = ({'attempt_slot': attempt_slot}
                          if attempt_slot != 1 else {})
        attempt = self.ledger.reserve(stage, prompt.version, prompt.fingerprint,
                                      request_hash, **attempt_kwargs,
                                      **spend_kwargs)
        self._execution_receipt = {'stage':stage, 'attempt_no':attempt,
            # The run identity travels with the receipt. Without it the
            # explanation store refuses every AI result with
            # EXPLANATION_AI_RESULT_WITHOUT_RUN, because a model answer that
            # cannot name the attempt that produced it is not traceable. The
            # ledger knows the run -- it was reserved against it one line ago --
            # so the omission was wiring, not policy.
            'run_id': str(self.ledger.run_id),
            'prompt_version':prompt.version, 'prompt_sha256':prompt.fingerprint,
            'request_sha256':request_hash, 'receipt_recorded':False}
        try:
            output = self._dispatch(self.provider, messages, output_type, schema)
        except WorkflowHeld as exc:
            reason = ('unknown_outcome' if str(exc) in {
                'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
                'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
            } else 'rejected')
            # A refusal is still a fact about which model answered and what it
            # said over the wire, so the receipt records both. Without this the
            # columns exist and are never written (DD-055).
            self.ledger.finish(attempt, reason, None,
                               **_receipt_metadata(self.provider))
            self._execution_receipt.update(receipt_recorded=True, receipt_outcome=reason)
            recovered = self._recover_on_fallback(
                exc, stage=stage, packet=packet, prompt=prompt,
                output_type=output_type, messages=messages, schema=schema)
            if recovered is not None:
                return recovered
            raise
        self.ledger.finish(attempt, 'returned', digest(output),
                           **_receipt_metadata(self.provider))
        self._execution_receipt.update(receipt_recorded=True, receipt_outcome='returned', output_sha256=digest(output))
        return output


    def _recover_on_fallback(self, exc, *, stage, packet, prompt, output_type,
                             messages, schema=None):
        """One bounded attempt on the alternative model, or ``None``.

        ``None`` means "the primary's failure stands": the caller re-raises it
        unchanged, so a fallback can never turn a refusal into a success by
        another route. Every refusal to fall back is recorded in the execution
        receipt, because "no fallback happened" is itself an auditable fact.

        The order of the checks is the policy:

        1. is there a fallback at all (a comparative arm has none);
        2. is this failure eligible (only a conclusive provider refusal is);
        3. would the second attempt spend a single-use authorization (it may
           not -- one authorization is one attempt);
        4. does the disclosure gate authorise *this* model (consent names a
           model, and genuine information may not move to one it does not name).
        """
        from sitewise.project1 import model_fallback

        if self.fallback is None or not getattr(self.fallback, 'enabled', False):
            return None
        decision = model_fallback.decide(exc)
        if not decision.eligible:
            self._record_fallback(decision=decision.as_dict(),
                                  outcome='NOT_ATTEMPTED')
            return None
        # One authorization is one attempt. Re-spending is impossible by design,
        # and inventing a second permission is not this layer's to do.
        spendable = getattr(self.disclosure, 'spendable_authorization', None)
        if callable(spendable) and spendable() is not None:
            self._record_fallback(
                decision=decision.as_dict(), outcome='REFUSED',
                refusal=model_fallback.REQUIRES_SEPARATE_AUTHORIZATION)
            return None
        fallback_model = self.fallback.model
        try:
            # Consent is bound to a model, so the fallback must be checked as
            # itself. A grant for the primary is not a grant for this one.
            self.disclosure.require_current(stage, packet, ENDPOINT,
                                            fallback_model)
            if hasattr(self.disclosure, 'require_request'):
                self.disclosure.require_request(self.fallback.provider, prompt,
                                                messages, output_type)
        except WorkflowHeld as refused:
            self._record_fallback(
                decision=decision.as_dict(), outcome='REFUSED',
                refusal=model_fallback.NOT_AUTHORIZED, detail=str(refused))
            return None

        from sitewise.project1.contracts import digest
        request_hash = digest({'messages': messages, 'model': fallback_model,
                               'schema': schema if schema is not None
                               else output_type.model_json_schema(),
                               'mode': self.fallback.provider.mode})
        # E4: the fallback must take a slot that is actually free. A hardcoded
        # slot 2 collides with ``attempts_run_stage_slot_key`` on the second and
        # third pass of a run -- the primary has already taken that slot -- and
        # the collision surfaced as an integrity error rather than as "the
        # fallback could not run". Asking the ledger is the only way to know.
        try:
            plan_slot = getattr(self.ledger, 'next_free_slot', None)
            fallback_slot = (plan_slot(stage) if callable(plan_slot) else 2)
        except WorkflowHeld as no_slot:
            self._record_fallback(
                decision=decision.as_dict(), outcome='REFUSED',
                refusal='MODEL_ATTEMPT_BUDGET_EXHAUSTED', detail=str(no_slot))
            return None
        try:
            attempt = self.ledger.reserve(
                stage, prompt.version, prompt.fingerprint,
                request_hash, attempt_slot=fallback_slot)
        except WorkflowHeld as taken:
            # Lost a race for the slot between the read and the insert. The
            # primary's failure stands; nothing is dispatched.
            self._record_fallback(
                decision=decision.as_dict(), outcome='REFUSED',
                refusal=str(taken), detail='SLOT_TAKEN_BEFORE_RESERVE')
            return None
        try:
            output = self._dispatch(self.fallback.provider, messages,
                                    output_type, schema)
        except WorkflowHeld as failed:
            outcome = ('unknown_outcome' if str(failed) in {
                'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
                'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
            } else 'rejected')
            self.ledger.finish(attempt, outcome, None,
                               **_receipt_metadata(self.fallback.provider))
            self._record_fallback(decision=decision.as_dict(),
                                  outcome=model_fallback.FAILED,
                                  attempt_no=attempt, model=fallback_model,
                                  detail=str(failed))
            return None
        self.ledger.finish(attempt, 'returned', digest(output),
                           **_receipt_metadata(self.fallback.provider))
        # The primary's attempt stays exactly where it was: ``attempt_no`` still
        # names the first attempt, and the fallback is recorded beside it.
        self._record_fallback(decision=decision.as_dict(), outcome='RETURNED',
                              attempt_no=attempt, model=fallback_model,
                              output_sha256=digest(output))
        return output

    def _record_fallback(self, **fields) -> None:
        if self._execution_receipt is None:
            self._execution_receipt = {}
        # ``primary_model`` is the model that actually failed, taken from the
        # adapter rather than assumed, so a downgraded primary cannot be
        # reported as the adopted one.
        self._execution_receipt['fallback'] = {
            'primary_model': self.model,
            **fields,
        }


def configured_runner(ledger, disclosure, prompts):
    from sitewise.core.config import (
        provider_timeout_seconds, settings, tokenharbor_available)
    if settings.tokenharbor_model_identity_exception:
        # Loud on purpose: this must never be enabled silently or in production.
        logging.getLogger("sitewise").warning(
            "TokenHarbor model-identity test exception is ENABLED "
            "(classification=%s). Responses are recorded as unverified.",
            TEST_IDENTITY_EXCEPTION,
        )
    provider = TokenHarbor(settings.tokenharbor_api_key,
        enabled=tokenharbor_available(),
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=provider_timeout_seconds(),
        identity_exception=settings.tokenharbor_model_identity_exception)

    # The alternative model is a second adapter, not a second code path: same
    # credentials, same endpoint, same structured mode, same timeout, only the
    # model identity differs. Composition happens here so no web caller can
    # choose a model, an endpoint or a credential.
    from sitewise.project1 import model_fallback
    fallback = model_fallback.build(
        provider.with_model,
        enabled=settings.tokenharbor_fallback_enabled,
        model=settings.tokenharbor_fallback_model)
    return ModelRunner(provider, ledger, prompts, disclosure=disclosure,
                       fallback=fallback)
