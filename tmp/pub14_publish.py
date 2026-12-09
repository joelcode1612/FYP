"""PUB14 — publish the current questionnaire and verify the write.

Runs the real preview, the real publication, a repeat publication for the
idempotency check, and then reads the persisted release, assignments and
campaign binding back out of the database.
"""
import json
from uuid import UUID

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import customer_questionnaire as cq
from sitewise.api.v1.customer_questionnaire import get_publication_service
from sitewise.domain.cq_runtime import CqRefused
from sitewise.repositories.cq_repository import get_publication_engine

A = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
REV = 14


class U:
    user_id = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
    role = 'entrepreneur'


svc = get_publication_service()

preview = cq.publication_preview(A, U(), svc, Response())
manifest_hash = preview['manifest_hash']
release_id = preview['release_id']
print('== preview ==')
print('state                ', preview['state'])
print('publication_eligible ', preview['publication_eligible'])
print('publication_blockers ', preview['publication_blockers'])
print('question_count       ', preview['question_count'])
print('manifest_hash        ', manifest_hash)
print('release_id           ', release_id)
print('assessment_revision  ', preview['assessment_revision'])

body = cq.PublicationRequest(expected_revision=REV, expected_manifest_hash=manifest_hash)
first = cq.publication_publish(A, U(), svc, Response(), body)
print('\n== publish (1st) ==')
for k in ('state', 'release_id', 'manifest_hash', 'question_count', 'assignments',
          'already_published', 'source_class', 'fielding_authorized'):
    print(f'{k:20}', first.get(k))
print('campaign             ', json.dumps(first.get('campaign'), default=str))

second = cq.publication_publish(A, U(), svc, Response(), body)
print('\n== publish (2nd, idempotency) ==')
for k in ('state', 'release_id', 'manifest_hash', 'assignments', 'already_published'):
    print(f'{k:20}', second.get(k))
print('same release id      ', first.get('release_id') == second.get('release_id'))

engine = get_publication_engine()
with engine.connect() as conn:
    rel = conn.execute(text("""
        SELECT id, manifest_hash, policy_hash, source_class, published_at
        FROM cq_release WHERE manifest_hash = :h
    """), {'h': manifest_hash}).mappings().all()
    print('\n== persisted release rows for this manifest ==', len(rel))
    for r in rel:
        print({k: str(v)[:40] for k, v in r.items()})

    counts = conn.execute(text("""
        SELECT count(*) FROM cq_assignment WHERE release_id = :r
    """), {'r': str(release_id)}).scalar()
    print('assignment rows      ', counts)

    camp = conn.execute(text("""
        SELECT id, release_id FROM cq_campaign WHERE release_id = :r
    """), {'r': str(release_id)}).mappings().all()
    print('campaign rows        ', len(camp), [dict(c) for c in camp])

    dupes = conn.execute(text("""
        SELECT manifest_hash, count(*) n FROM cq_release
        GROUP BY manifest_hash HAVING count(*) > 1
    """)).mappings().all()
    print('duplicate manifests  ', [dict(d) for d in dupes] or 'none')
