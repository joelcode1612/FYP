"""Apply the approved QG V7 migration and verify its post-conditions.

Approval: owner approved 2026-12-01 (C04 "apply as proposed").
Backup:   database_backups/20261201T065014Z/project1_pg18_migrated_tests.dump

This applies DDL only. It writes no question row and calls no provider.
"""
from __future__ import annotations

import json
import os
import sys

import psycopg2

HERE = os.path.dirname(__file__)
SQL = os.path.join(HERE, '..', 'migrations', 'deferred', '20261201_01_qg_v7_multi_question.sql')


def url() -> str:
    for line in open(os.path.join(HERE, '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip().replace('postgresql+psycopg2://', 'postgresql://')
    raise SystemExit('DATABASE_URL missing')


def main() -> int:
    conn = psycopg2.connect(url())
    conn.autocommit = True
    cur = conn.cursor()
    report: dict = {'migration': os.path.basename(SQL), 'checks': []}

    cur.execute("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='public'
                      AND table_name IN ('m2_qg_v7_runs','m2_qg_v7_questions')""")
    if cur.fetchall():
        raise SystemExit('tables already exist; nothing applied')

    cur.execute(open(SQL, encoding='utf-8').read())
    report['applied'] = True

    def check(name, sql, expect):
        cur.execute(sql)
        value = cur.fetchone()[0]
        ok = value == expect
        report['checks'].append({'check': name, 'expected': expect, 'actual': value,
                                 'result': 'PASS' if ok else 'FAIL'})
        if not ok:
            raise SystemExit(f'post-condition failed: {name} expected {expect} got {value}')

    check('both tables exist',
          """SELECT count(*) FROM information_schema.tables WHERE table_schema='public'
             AND table_name IN ('m2_qg_v7_runs','m2_qg_v7_questions')""", 2)
    check('both guards installed',
          """SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname IN
             ('m2_qg_v7_questions_guard','m2_qg_v7_runs_append_only')""", 2)
    check('owner RLS policies installed',
          """SELECT count(*) FROM pg_policy p JOIN pg_class c ON c.oid=p.polrelid
             WHERE c.relname IN ('m2_qg_v7_runs','m2_qg_v7_questions')""", 2)
    check('RLS enabled and forced on both',
          """SELECT count(*) FROM pg_class WHERE relname IN
             ('m2_qg_v7_runs','m2_qg_v7_questions') AND relrowsecurity AND relforcerowsecurity""", 2)
    check('runtime grants present',
          """SELECT count(*) FROM information_schema.role_table_grants
             WHERE table_schema='public' AND table_name IN ('m2_qg_v7_runs','m2_qg_v7_questions')
               AND grantee IN ('p1_m2_runtime','p1ai_engine')""", 7)
    check('legacy index untouched',
          """SELECT count(*) FROM pg_indexes WHERE schemaname='public'
             AND indexname='m2_qg_candidates_one_unresolved_additional'""", 1)
    check('legacy candidate rows unchanged',
          'SELECT count(*) FROM public.m2_qg_candidates', 19)
    check('new tables empty',
          """SELECT (SELECT count(*) FROM public.m2_qg_v7_runs)
                  + (SELECT count(*) FROM public.m2_qg_v7_questions)""", 0)

    report['verdict'] = 'APPLIED_AND_VERIFIED'
    print(json.dumps(report, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
