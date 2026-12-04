"""Pure, held-by-default explanation registry for immutable V7 questions.

Call only from server-side frozen release/measurement resolution, never from an
HTTP rule override. A proof is a bundle of already verified server records, not
an approval created by this adapter. No database, provider or admission writes.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
import re
from typing import Mapping
from uuid import UUID

from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.contracts import digest
from sitewise.project1.explanation_registry import Registry, QuestionEntry, Template, load_registry

CONTRACT = 'v7-explanation-registry/1'
_KINDS = {'SINGLE_CHOICE':'SINGLE_SELECT', 'BINARY_CHOICE':'SINGLE_SELECT',
          'MULTIPLE_CHOICE':'MULTI_SELECT', 'ORDERED_SCALE':'ORDINAL'}
_HEX = re.compile(r'^[a-f0-9]{64}$')


@dataclass(frozen=True)
class ServerReleaseProof:
    """Construct from verified persisted records, not a client declaration.

    The caller must verify owner/assessment, current release, provenance and
    the adoption records. Nonempty identifiers alone do not prove adoption.
    """
    release_id: str
    release_sha256: str
    question_id: str
    question_version: str
    instrument_version: str
    instrument_sha256: str
    source_class: str
    release_authorized: bool = False
    measurement_adoption_id: str | None = None
    routing_adoption_id: str | None = None
    claim_authorization_id: str | None = None
    report_mapping_adoption_id: str | None = None
    report_sections: tuple[str, ...] = ()


@dataclass(frozen=True)
class DynamicQuestionRegistry:
    registry: Registry
    raw_entry: dict
    question_version: str
    question_sha256: str
    hold_reasons: tuple[str, ...]
    substantive_authorized: bool
    # This adapter never authorises publication or report release.
    report_admission_authorized: bool = False


def _require(condition, code):
    if not condition:
        raise CqRefused('DYNAMIC_EXPLANATION_' + code, 409)


def build_dynamic_registry(*, question_id: str, question_version: str,
                           question_body: Mapping, instrument_version: str,
                           instrument_sha256: str,
                           release_proof: ServerReleaseProof | None = None,
                           base_registry: Registry | None = None) -> DynamicQuestionRegistry:
    """Adapt one original server-stored V7 JSON body without renaming it.

    ``question_version`` is the persisted question JSON digest, as used by V7
    selection and frozen releases. Corrected versions must use their own UUID.
    The raw entry is compatible with explanation_prompt.messages/build_request;
    the typed registry is compatible with resolve_question/decide_state/render.
    Registry identity includes version, original body, instrument and proof.
    """
    _require(isinstance(question_id,str) and question_id.startswith('v7:'), 'QUESTION_ID_INVALID')
    try:
        parsed = UUID(question_id[3:])
    except (ValueError, TypeError, AttributeError):
        raise CqRefused('DYNAMIC_EXPLANATION_QUESTION_ID_INVALID',409) from None
    _require(question_id == 'v7:' + str(parsed), 'QUESTION_ID_INVALID')
    _require(isinstance(question_version,str) and bool(_HEX.fullmatch(question_version)), 'VERSION_INVALID')
    _require(isinstance(question_body,Mapping), 'QUESTION_BODY_INVALID')
    body = deepcopy(dict(question_body))
    _require(digest(body) == question_version, 'QUESTION_DIGEST_MISMATCH')
    _require(isinstance(instrument_version,str) and bool(instrument_version.strip())
             and isinstance(instrument_sha256,str) and bool(_HEX.fullmatch(instrument_sha256)), 'INSTRUMENT_BINDING_INVALID')
    rules = body.get('measurement_rules')
    _require(isinstance(rules,dict), 'MEASUREMENT_REQUIRED')
    construct = rules.get('construct') or rules.get('construct_name')
    _require(isinstance(construct,str) and bool(construct.strip())
             and isinstance(rules.get('population'),str) and bool(rules['population'].strip())
             and isinstance(rules.get('interpretation'),str) and bool(rules['interpretation'].strip()),
             'MEASUREMENT_REQUIRED')
    kind = _KINDS.get(body.get('response_format'))
    _require(kind is not None, 'RESPONSE_KIND_UNSUPPORTED')
    options = body.get('options')
    _require(isinstance(options,list) and len(options)>=2, 'CODEBOOK_INVALID')
    _require(all(isinstance(o,dict) and isinstance(o.get('code'),str)
                 and re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}',o['code'])
                 and isinstance(o.get('label'),str) and o['label'].strip() for o in options), 'CODEBOOK_INVALID')
    codes = tuple(o['code'] for o in options)
    _require(len(set(codes))==len(codes), 'CODEBOOK_INVALID')
    substantive = rules.get('denominator_codes')
    non_substantive = rules.get('non_substantive_codes')
    _require(isinstance(substantive,list) and substantive and isinstance(non_substantive,list), 'DENOMINATOR_INVALID')
    _require(all(isinstance(c,str) for c in substantive+non_substantive)
             and set(substantive)<=set(codes) and set(non_substantive)<=set(codes)
             and set(substantive).isdisjoint(non_substantive)
             and len(set(substantive))==len(substantive), 'DENOMINATOR_INVALID')
    purpose = body.get('question_purpose')
    _require(purpose in ('VALIDATION','EXPLORATION'), 'PURPOSE_REQUIRED')
    _require(isinstance(body.get('stem'),str) and body['stem'].strip(), 'WORDING_REQUIRED')

    holds=[]
    proof=release_proof
    if proof is None:
        holds.append('SERVER_RELEASE_PROOF_ABSENT')
    else:
        _require(isinstance(proof,ServerReleaseProof), 'SERVER_PROOF_TYPE_REQUIRED')
        _require(proof.question_id==question_id and proof.question_version==question_version
                 and proof.instrument_version==instrument_version
                 and proof.instrument_sha256==instrument_sha256, 'RELEASE_BINDING_MISMATCH')
        _require(isinstance(proof.release_id,str) and bool(proof.release_id.strip())
                 and isinstance(proof.release_sha256,str) and bool(_HEX.fullmatch(proof.release_sha256)), 'RELEASE_BINDING_INVALID')
        if proof.source_class != 'PRODUCTION': holds.append('NON_PRODUCTION_RELEASE')
        if proof.release_authorized is not True: holds.append('RELEASE_NOT_AUTHORIZED')
        for value,code in ((proof.measurement_adoption_id,'MEASUREMENT_NOT_ADOPTED'),
                           (proof.routing_adoption_id,'ROUTING_NOT_ADOPTED'),
                           (proof.claim_authorization_id,'CLAIM_NOT_AUTHORIZED'),
                           (proof.report_mapping_adoption_id,'REPORT_MAPPING_NOT_ADOPTED')):
            if not isinstance(value,str) or not value.strip(): holds.append(code)
    sections=tuple(proof.report_sections) if proof and proof.report_mapping_adoption_id else ()
    _require(len(sections)==len(set(sections))
             and all(isinstance(s,str) and re.fullmatch(r'R(?:0[1-9]|1[0-2])',s) for s in sections), 'REPORT_MAPPING_INVALID')
    if not sections and 'REPORT_MAPPING_NOT_ADOPTED' not in holds:
        holds.append('REPORT_MAPPING_NOT_ADOPTED')
    authorised=not holds
    base=base_registry or load_registry()
    identity=digest({'contract':CONTRACT,'base_registry_sha256':base.sha256,
                     'question_id':question_id,'question_version':question_version,
                     'question_body':body,'instrument_version':instrument_version,
                     'instrument_sha256':instrument_sha256,'proof':asdict(proof) if proof else None})
    prefix='v7-explanation:' + identity[:20]
    withheld=Template(prefix+':withheld',
        'The question retains its frozen wording and response codes. '
        'No substantive finding is authorised by this registry adapter.', ())
    valid=Template(prefix+':valid',
        'The server-authorised evidence describes the responses to this question. '
        'Only the supplied question-level findings may be restated.', ())
    limitation=Template(prefix+':limitation',
        'Responses describe stated answers within the measured respondent group. '
        'They do not establish actual behaviour or a population forecast.', ())
    permitted=('Restate only server-authorised question-level response findings.'
               if authorised else 'No substantive response finding is authorised.')
    prohibited='Do not infer actual purchases, visits, demand, revenue or commercial success.'
    coverage=('Hypothetical preferences do not establish confirmed business offerings.'
              if purpose=='EXPLORATION' else 'Findings apply only to the frozen question and its business stimulus.')
    # This is a content identity, not an invented measurement meaning.
    construct_id='V7_MEASUREMENT_' + digest(rules)[:24]
    entry=QuestionEntry(question_id=question_id,construct_id=construct_id,
        instrument_status='SERVER_RELEASE_ADOPTED' if authorised else 'HELD',
        instrument_gate=None if authorised else 'NOT_AUTHORIZED',
        routing_resolved=bool(proof and proof.source_class=='PRODUCTION' and proof.routing_adoption_id),
        response_kind=kind,substantive_codes=tuple(substantive),codes=codes,
        labels={o['code']:o['label'] for o in options},withheld=withheld,valid=valid,limitation=limitation,
        permitted_claim=permitted,prohibited_inference=prohibited,coverage_limitation=coverage,
        report_sections=sections,report_admission={'required':True,'admitted':False},
        template_usable_for_substantive_report=authorised)
    questions=dict(base.questions);questions[question_id]=entry
    # The existing result store bounds registry_version to 64 characters;
    # retain the complete content digest in the separate sha256 field.
    registry=Registry(registry_version=CONTRACT+'/'+identity[:32],sha256=identity,
        instrument_version=instrument_version,instrument_sha256=instrument_sha256,
        questions=questions,state_templates=deepcopy(base.state_templates),framing=deepcopy(base.framing),
        literals=base.literals)
    # Only server-authored rules above enter QUESTION_RULE. Model-authored
    # wording, labels and interpretation remain untrusted source data.
    raw={'question_id':question_id,'question_version':question_version,'construct_id':construct_id,
         'response_kind':kind,'research_objective':body.get('objective_id'),
         'question_purpose':purpose,'question_text':body['stem'],
         'codes':[{'code':o['code'],'label_en':o['label']} for o in options],
         'substantive_codes':list(substantive),'non_substantive_codes':list(non_substantive),
         'display_order':list(codes),'ordinal_meaning':{},'covers_objective':False,
         'objective_proximity':[],'measurement_metadata':rules,'limitations':deepcopy(body.get('limitations') or []),
         'permitted_claim':permitted,'prohibited_inference':prohibited,'coverage_limitation':coverage,
         'limitation':limitation.text,'report_sections':list(sections),
         'report_admission':{'required':True,'admitted':False},'instrument_gate':entry.instrument_gate,
         'routing_resolved':entry.routing_resolved,
         'template_usable_for_substantive_report':authorised,
         'registry_version':registry.registry_version,'registry_sha256':identity,
         'templates':{name:{'template_id':tmpl.template_id,'text':tmpl.text,'placeholders':[]}
                      for name,tmpl in (('withheld',withheld),('valid',valid),('limitation',limitation))}}
    return DynamicQuestionRegistry(registry,raw,question_version,question_version,tuple(holds),authorised)
