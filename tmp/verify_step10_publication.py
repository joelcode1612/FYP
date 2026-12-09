"""Step 10 re-verification: persisted release, manifest integrity, frontend status.

Read-only. Recomputes the manifest hash from the stored manifest JSON using the
same canonicaliser the release authority used, so a hash match is real evidence
of integrity rather than a comparison of a value with itself.
"""
from __future__ import annotations

import json
import sys
from uuid import UUID

sys.path.insert(0, 'src')

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import customer_questionnaire as cq
from sitewise.api.v1.customer_questionnaire import get_publication_service
from sitewise.db.m2_session import get_m2_engine
from sitewise.domain.customer_questionnaire import digest as cq_digest

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14
HISTORICAL_RELEASE_PREFIX = '88632cdc'


class U:
    user_id = OWNER
    role = 'entrepreneur'


def section(title: str) -> None:
    print(f'\n=== {title} ===')


engine = get_m2_engine()

section('1. persisted release (newest campaign for the assessment)')
with engine.connect() as conn:
    campaign = conn.execute(text(
        'SELECT id, release_id, created_at FROM cq_campaigns '
        'WHERE assessment_id = :a ORDER BY created_at DESC, id DESC LIMIT 1'),
        {'a': str(ASSESSMENT)}).mappings().first()
    print('campaign_id      ', campaign['id'])
    print('created_at       ', campaign['created_at'])

    release = conn.execute(text(
        'SELECT id, manifest_hash, policy_hash, manifest_json, policy_json, '
        'source_class, created_at FROM cq_manifest_releases WHERE id = :r'),
        {'r': str(campaign['release_id'])}).mappings().first()

    print('release_id       ', release['id'])
    print('stored hash      ', release['manifest_hash'])
    print('policy_hash      ', release['policy_hash'])
    print('source_class     ', release['source_class'])
    print('published_at     ', release['created_at'])

    manifest = release['manifest_json']
    if isinstance(manifest, str):
        manifest = json.loads(manifest)
    recomputed = cq_digest(manifest)
    print('recomputed hash  ', recomputed)
    print('MANIFEST MATCH   ', recomputed == release['manifest_hash'])

    questions = manifest.get('questions') or []
    print('questions        ', len(questions))

    assignments = conn.execute(text(
        'SELECT COUNT(*) FROM cq_question_assignments WHERE release_id = :r'),
        {'r': str(release['id'])}).scalar()
    print('assignments      ', assignments)

    slots = conn.execute(text(
        'SELECT slot_id, question_id FROM cq_question_assignments '
        'WHERE release_id = :r ORDER BY slot_id'), {'r': str(release['id'])}).all()
    print('slot coverage    ', f'{len({s[0] for s in slots})} distinct slots')
    print('question coverage', f'{len({s[1] for s in slots})} distinct questions')

section('2. historical ten-question release preserved')
with engine.connect() as conn:
    hist = conn.execute(text(
        'SELECT id, manifest_hash, policy_hash, manifest_json, created_at '
        'FROM cq_manifest_releases ORDER BY created_at ASC')).mappings().all()
    for row in hist:
        m = row['manifest_json']
        if isinstance(m, str):
            m = json.loads(m)
        qn = len(m.get('questions') or [])
        marker = 'HISTORICAL' if str(row['id']).startswith(HISTORICAL_RELEASE_PREFIX) else 'current   '
        print(f'{marker} {str(row["id"])[:8]}  q={qn:2d}  '
              f'hash={row["manifest_hash"][:16]}  {row["created_at"]}')
    hist_assign = conn.execute(text(
        'SELECT COUNT(*) FROM cq_question_assignments WHERE release_id::text LIKE :p'),
        {'p': HISTORICAL_RELEASE_PREFIX + '%'}).scalar()
    print('historical assignments', hist_assign)

section('3. PUB-V2 seven requirements (live preview)')
svc = get_publication_service()
preview = cq.publication_preview(ASSESSMENT, U(), svc, Response())
print('state                ', preview.get('state'))
print('publication_eligible ', preview.get('publication_eligible'))
print('already_published    ', preview.get('already_published'))
print('question_count       ', preview.get('question_count'))
print('manifest_hash        ', preview.get('manifest_hash'))
print('assessment_revision  ', preview.get('assessment_revision'))
print('source_class         ', preview.get('source_class'))
print('fielding_authorized  ', preview.get('fielding_authorized'))
print('report_admission     ', preview.get('report_admission_granted'))
print('publication_blockers ', preview.get('publication_blockers'))
print('fielding_blockers    ', preview.get('fielding_blockers'))
print('requirement_summary  ', preview.get('publication_requirement_summary'))
reqs = preview.get('publication_requirements') or []
print(f'requirements         {len(reqs)}')
for r in reqs:
    rid = r.get('requirement_id') or r.get('id') or r.get('code')
    print(f"  {str(rid):<22} {str(r.get('status')):<14} {str(r.get('detail'))[:88]}")

section('4. target configuration')
with engine.connect() as conn:
    tgt = conn.execute(text(
        'SELECT respondent_target, updated_at FROM cq_publication_targets '
        'WHERE assessment_id = :a'), {'a': str(ASSESSMENT)}).mappings().first()
    print('target           ', tgt['respondent_target'] if tgt else None,
          '(updated', tgt['updated_at'] if tgt else None, ')')
    cs = conn.execute(text(
        'SELECT campaign_id, respondent_target, lifecycle_state FROM cq_collection_state '
        'WHERE campaign_id = :c'), {'c': str(campaign['id'])}).mappings().first()
    print('collection_state ', dict(cs) if cs else None)
