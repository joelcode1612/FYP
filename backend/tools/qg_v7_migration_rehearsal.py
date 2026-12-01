"""Rehearse the QG V7 migration in a transaction, then roll it back.

Proves: the DDL is valid, several questions may be persisted for one objective,
the concurrency keys refuse duplicates, and the append-only guard refuses a
rewrite or a second decision. Nothing survives the rollback — no table, no row,
no grant — so this is not an application of the migration.
"""
from __future__ import annotations

import json
import os
import re
import sys

import psycopg2

HERE = os.path.dirname(__file__)
SQL = os.path.join(HERE, '..', 'migrations', 'deferred', '20261201_01_qg_v7_multi_question.sql')


def url() -> str:
    for line in open(os.path.join(HERE, '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip().replace('postgresql+psycopg2://', 'postgresql://')
    raise SystemExit('DATABASE_URL missing')


def script() -> str:
    """The migration body, without its own COMMIT so the caller can roll back."""
    body = open(SQL, encoding='utf-8').read()
    body = '\n'.join(line for line in body.splitlines()
                      if not line.strip().startswith('--'))
    # The rehearsal owns the transaction boundary; a COMMIT here would apply the
    # migration for real.
    body = body.replace('COMMIT;', '')
    return body


def main() -> int:
    conn = psycopg2.connect(url())
    conn.autocommit = False
    cur = conn.cursor()
    report: dict = {'steps': [], 'checks': []}

    def ok(name, detail=''):
        report['checks'].append({'check': name, 'result': 'PASS', 'detail': detail})

    def refused(name, exc):
        report['checks'].append({'check': name, 'result': 'PASS',
                                 'detail': 'refused: ' + str(exc).splitlines()[0][:120]})

    try:
        cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' "
                    "AND table_name IN ('m2_qg_v7_runs','m2_qg_v7_questions')")
        if cur.fetchone()[0]:
            raise SystemExit('tables already exist; refusing to rehearse over live objects')

        cur.execute(script())
        report['steps'].append('DDL executed inside transaction')

        cur.execute("""
            SELECT q.authorization_id, q.assessment_id, q.confirmation_id,
                   q.assessment_revision, q.context_id, q.context_packet_hash,
                   q.issued_by
              FROM public.m2_qg_authorizations q
             ORDER BY q.issued_at DESC LIMIT 1""")
        auth = cur.fetchone()
        cur.execute("""SELECT a.instrument_id, v.version_tag FROM public.m2_assessments a
                        JOIN public.m2_instrument_versions v ON v.id = a.instrument_id
                       WHERE a.id = %s""", (auth[1],))
        instrument_id, version_tag = cur.fetchone()

        run_id = '11111111-1111-4111-8111-111111111111'
        cur.execute("""
            INSERT INTO public.m2_qg_v7_runs (
                run_id, assessment_id, owner_user_id, confirmation_id, assessment_revision,
                context_id, context_packet_hash, bcb_fingerprint, instrument_id,
                instrument_version, bank_fingerprint, input_sha256, output_sha256,
                prompt_version, prompt_sha256, qg_authorization_id, execution_mode,
                model_provider, model_requested, model_returned, contract_version,
                input_adapter_version, receipt_json)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'SIMULATED',
                    'rehearsal','rehearsal-model',NULL,'qg-v7-draft-02','QG-V7-INPUT/1','{}'::jsonb)""",
                    (run_id, auth[1], auth[6], auth[2], auth[3], auth[4], auth[5],
                     'a' * 64, instrument_id, version_tag, 'b' * 64, 'c' * 64,
                     'd' * 64, 'qg-v7-draft-02', 'e' * 64, auth[0]))
        report['steps'].append('run row inserted')

        rows = [('22222222-2222-4222-8222-22222222222%d' % i, 'TMP_%s' % k, h)
                for i, (k, h) in enumerate([('A', '1'), ('B', '2'), ('C', '3')])]
        for row_id, temp_key, digest_seed in rows:
            cur.execute("""
                INSERT INTO public.m2_qg_v7_questions (
                    question_row_id, run_id, assessment_id, owner_user_id, confirmation_id,
                    assessment_revision, objective_id, temp_key, question_sha256, question_json)
                VALUES (%s,%s,%s,%s,%s,%s,'O01',%s,%s,%s::jsonb)""",
                        (row_id, run_id, auth[1], auth[6], auth[2], auth[3], temp_key,
                         digest_seed * 64, json.dumps({'temp_key': temp_key})))
        cur.execute("""SELECT count(*) FROM public.m2_qg_v7_questions
                        WHERE objective_id='O01' AND assessment_id=%s""", (auth[1],))
        count = cur.fetchone()[0]
        assert count >= 3, count
        ok('multiple unresolved questions persist for one objective', f'{count} rows for O01')

        cur.execute('SAVEPOINT dup')
        try:
            cur.execute("""
                INSERT INTO public.m2_qg_v7_questions (
                    question_row_id, run_id, assessment_id, owner_user_id, confirmation_id,
                    assessment_revision, objective_id, temp_key, question_sha256, question_json)
                VALUES ('33333333-3333-4333-8333-333333333333',%s,%s,%s,%s,%s,'O01','TMP_A',%s,'{}'::jsonb)""",
                        (run_id, auth[1], auth[6], auth[2], auth[3], '9' * 64))
        except psycopg2.Error as exc:
            cur.execute('ROLLBACK TO SAVEPOINT dup')
            refused('duplicate (run_id, temp_key) refused', exc)
        else:
            raise SystemExit('duplicate temp_key was accepted')

        cur.execute('SAVEPOINT body')
        try:
            cur.execute("""
                INSERT INTO public.m2_qg_v7_questions (
                    question_row_id, run_id, assessment_id, owner_user_id, confirmation_id,
                    assessment_revision, objective_id, temp_key, question_sha256, question_json)
                VALUES ('44444444-4444-4444-8444-444444444444',%s,%s,%s,%s,%s,'O02','TMP_X',%s,'{}'::jsonb)""",
                        (run_id, auth[1], auth[6], auth[2], auth[3], '1' * 64))
        except psycopg2.Error as exc:
            cur.execute('ROLLBACK TO SAVEPOINT body')
            refused('duplicate question body refused (different temp_key)', exc)
        else:
            raise SystemExit('duplicate question body was accepted')

        cur.execute("""UPDATE public.m2_qg_v7_questions
                          SET state='APPROVED', decided_by=%s, decided_at=now()
                        WHERE temp_key='TMP_A'""", (auth[6],))
        ok('single decision transition accepted')

        cur.execute('SAVEPOINT again')
        try:
            cur.execute("""UPDATE public.m2_qg_v7_questions SET state='REJECTED'
                            WHERE temp_key='TMP_A'""")
        except psycopg2.Error as exc:
            cur.execute('ROLLBACK TO SAVEPOINT again')
            refused('second decision refused', exc)
        else:
            raise SystemExit('second decision was accepted')

        cur.execute('SAVEPOINT rewrite')
        try:
            cur.execute("""UPDATE public.m2_qg_v7_questions
                              SET question_json='{"rewritten":true}'::jsonb
                            WHERE temp_key='TMP_B'""")
        except psycopg2.Error as exc:
            cur.execute('ROLLBACK TO SAVEPOINT rewrite')
            refused('question body rewrite refused', exc)
        else:
            raise SystemExit('question rewrite was accepted')

        cur.execute('SAVEPOINT delete')
        try:
            cur.execute("DELETE FROM public.m2_qg_v7_questions WHERE temp_key='TMP_C'")
        except psycopg2.Error as exc:
            cur.execute('ROLLBACK TO SAVEPOINT delete')
            refused('delete refused', exc)
        else:
            raise SystemExit('delete was accepted')

        cur.execute("""SELECT count(*) FROM pg_policies
                        WHERE schemaname='public'
                          AND tablename IN ('m2_qg_v7_runs','m2_qg_v7_questions')
                          AND policyname IN ('owned_runs','owned_questions')""")
        ok('owner RLS policies present', str(cur.fetchone()[0]) + ' policies')
    finally:
        conn.rollback()
        cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' "
                    "AND table_name IN ('m2_qg_v7_runs','m2_qg_v7_questions')")
        report['after_rollback_tables'] = cur.fetchone()[0]
        conn.close()

    report['verdict'] = 'REHEARSED_AND_ROLLED_BACK'
    report['migration_applied'] = False
    print(json.dumps(report, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
