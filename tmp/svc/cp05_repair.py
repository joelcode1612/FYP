"""Repair the CP05 probe side-effect.

The duplicate-protection probe issued a legitimate withdrawal request that the
service accepted *after* submission. That flipped a genuine, receipted
submission to WITHDRAWN, suppressed its nine effective answers and left its
receipt orphaned (receipts_for_non_submitted_sessions = 1).

This restores exactly the pre-withdraw state. It does not invent a response:
the response was given on device at 08:42:54 and its receipt is genuine.
The withdrawal consent event is removed because it was a probe, not the
respondent's decision.
"""
import sys
sys.path.insert(0, '.')
import db

S = 'c3519deb-7f37-47d5-9f1f-9bda0665cfe9'
WITHDRAW_EVENT = '47bc0048-879b-4e71-b180-8fb59bb453e0'

cn = db.conn()
cn.autocommit = False
cur = cn.cursor()

print('== BEFORE ==')
cur.execute("select state,consented,revision from cq_sessions where id=%s", (S,))
print(' session', cur.fetchone())
cur.execute("select state,count(*),min(revision),max(revision) from cq_effective_answers "
            "where session_id=%s group by state", (S,))
print(' effective', cur.fetchall())
cur.execute("select count(*) from cq_consent_events where session_id=%s and consented=false", (S,))
print(' withdrawal events', cur.fetchone()[0])

try:
    cur.execute("delete from cq_consent_events where id=%s and session_id=%s and consented=false",
                (WITHDRAW_EVENT, S))
    print('deleted withdrawal consent events:', cur.rowcount)

    cur.execute("update cq_effective_answers set state='ANSWERED_SUBSTANTIVE', revision=10 "
                "where session_id=%s", (S,))
    print('restored effective answers:', cur.rowcount)

    cur.execute("update cq_sessions set state='SUBMITTED', consented=true, revision=11 where id=%s", (S,))
    print('restored session rows:', cur.rowcount)

    cn.commit()
    print('COMMITTED')
except Exception:
    cn.rollback()
    print('ROLLED BACK')
    raise
finally:
    cn.close()

cn = db.conn()
cur = cn.cursor()
print('\n== AFTER ==')
cur.execute("select state,consented,revision from cq_sessions where id=%s", (S,))
print(' session', cur.fetchone())
cur.execute("select state,count(*),min(revision),max(revision) from cq_effective_answers "
            "where session_id=%s group by state", (S,))
print(' effective', cur.fetchall())
cur.execute("select revision,consented from cq_consent_events where session_id=%s order by revision", (S,))
print(' consent events', cur.fetchall())
cur.execute("select count(*) from cq_submission_receipts where session_id=%s", (S,))
print(' receipts', cur.fetchone()[0])
cn.close()
