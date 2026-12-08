BEGIN READ ONLY;
SELECT current_database(), inet_server_port();
SELECT id, manifest_hash, policy_hash, source_class FROM cq_manifest_releases WHERE id='819f0c53-9c08-50c5-bc16-a0d1f1481d03';
SELECT question_id,question_version,content_hash FROM cq_question_assignments WHERE release_id='819f0c53-9c08-50c5-bc16-a0d1f1481d03' ORDER BY question_id;
SELECT x.case_key,s.id,s.revision,s.state,
 (SELECT count(*) FROM cq_answer_revisions a WHERE a.session_id=s.id) AS answer_events,
 (SELECT count(*) FROM cq_presentations p WHERE p.session_id=s.id) AS presentations,
 (SELECT count(*) FROM cq_submission_receipts r WHERE r.session_id=s.id) AS receipts
FROM cq_sessions s JOIN cq_synthetic_cases x ON x.session_id=s.id
WHERE x.run_id='1eeaaac7-d572-5cf3-b7aa-09d527c2a22c' ORDER BY x.case_key;
SELECT a.session_id,a.slot_id,a.revision,a.state,a.value_json,a.context_digest FROM cq_answer_revisions a JOIN cq_synthetic_cases x ON x.session_id=a.session_id WHERE x.run_id='1eeaaac7-d572-5cf3-b7aa-09d527c2a22c' ORDER BY a.session_id,a.revision;
SELECT e.* FROM cq_effective_answers e JOIN cq_synthetic_cases x ON x.session_id=e.session_id WHERE x.run_id='1eeaaac7-d572-5cf3-b7aa-09d527c2a22c';
SELECT r.* FROM cq_submission_receipts r JOIN cq_synthetic_cases x ON x.session_id=r.session_id WHERE x.run_id='1eeaaac7-d572-5cf3-b7aa-09d527c2a22c';
ROLLBACK;
