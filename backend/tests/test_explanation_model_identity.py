"""CP-R00H #16–#18: one sealed explanation-model identity, not three copies.

The literal ``deepseek-v4.1-flash-1017`` appeared in three modules: as the
provider default, as the explanation service's own class attribute, and twice as
a comparison inside the context validator. Three copies of one identity is how
the dispatcher and its validator drift apart. This pins them to one source and
refuses a re-introduced copy.
"""
from pathlib import Path

from sitewise.api.v1 import ee01_explanation
from sitewise.project1 import explanation_context, provider

LITERAL = 'deepseek-v4.1-flash-1017'
_SRC = Path(__file__).resolve().parents[1] / 'src' / 'sitewise'


def test_the_provider_remains_the_one_source_of_the_sealed_identity():
    assert provider.MODEL == LITERAL


def test_the_explanation_service_references_the_sealed_identity():
    assert ee01_explanation.ProductionV2ExplanationService.MODEL == provider.MODEL


def test_the_context_validator_references_the_sealed_identity():
    assert explanation_context.SEALED_MODEL == provider.MODEL


def test_no_second_copy_of_the_model_literal_survives():
    # Only provider.py may state the sealed identity as a literal. A future edit
    # that re-copies it into either consumer fails here rather than drifting.
    for relative in ('project1/explanation_context.py',
                     'api/v1/ee01_explanation.py'):
        text = (_SRC / relative).read_text(encoding='utf-8')
        assert LITERAL not in text, f'{relative} restates the sealed model identity'
