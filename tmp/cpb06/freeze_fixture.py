"""CP-B06B/C/D: freeze ONE QG request so every arm sees the same prompt.

Holding the prompt constant is what makes the timeout / output-cap arms
comparable. The fixture is built through the same code path a real dispatch uses,
so it is a genuine ~35 KB questionnaire context rather than a toy prompt.
"""
import json, os, sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / 'backend'
sys.path.insert(0, str(BACKEND / 'src'))
os.environ.setdefault('SITEWISE_TEST_ISOLATION', 'off')

from sqlalchemy import create_engine
from sitewise.core.config import settings
from sitewise.services import legacy_qg_generation as legacy
from sitewise.project1.qg_fixed_options import CompactFixedOptionCandidate

ASSESSMENT = 'fa3f8b7b-92df-45bb-9a38-e58e0764e40b'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
OBJECTIVE = 'O01'

engine = create_engine(settings.database_url)
source, provenance = legacy.build_input(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                        objective_ids=[OBJECTIVE], requested_count=1)
prompt = legacy.PROMPTS[legacy.active_prompt_key()]
messages = prompt.messages(source.payload, CompactFixedOptionCandidate.model_json_schema())

out = Path(__file__).parent / 'fixture.json'
out.write_text(json.dumps({
    'assessment_id': ASSESSMENT, 'owner_user_id': OWNER, 'objective_id': OBJECTIVE,
    'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
    'schema': CompactFixedOptionCandidate.model_json_schema(),
    'messages': messages,
}, ensure_ascii=False), encoding='utf-8')

payload_bytes = len(json.dumps(messages, ensure_ascii=False).encode())
print('fixture written  :', out)
print('prompt version   :', prompt.version)
print('messages         :', len(messages))
print('message bytes    :', payload_bytes)
print('provider input ceiling:', 64_000)
