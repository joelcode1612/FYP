import psycopg2, json
AI = "postgresql://p1ai_engine:p1ai_engine_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(AI); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id','32ef694a-69b0-4863-a77f-b9cf6c056b56',false)")
k.execute("""select result_id, assessment_id, campaign_id, snapshot_id, question_id,
                    left(source_fingerprint,24), registry_version, ruleset_version,
                    task_mode, execution_kind, outcome, run_id, prompt_version,
                    left(prompt_sha256,12), left(request_sha256,12),
                    model_requested, model_returned, validation_status,
                    rejection_code, authority, admitted, stale_reason, created_at,
                    headline, summary, insufficient_evidence, limitations
               from project1_ai.explanation_results""")
row = k.fetchone()
cols = [d[0] for d in k.description]
for c_, v in zip(cols, row):
    print(f"{c_:24} = {v}")
k.execute("select rule_id, passed, code, detail from project1_ai.explanation_result_validations")
print("validations:", k.fetchall())
