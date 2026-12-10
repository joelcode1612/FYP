"""Owner-authorized operator setup only; answers always use the CQ API.

CP-R08 parameterisation
-----------------------
This tool previously hardcoded five identifiers (owner, assessment, source
release, run seed, output directory) and asserted exactly sixty accounts, so
running it for a new questionnaire would silently rebind a new campaign to the
2026-12-03 synthetic identity. Every identity is now a required argument; there
is no default, and the historical run seed is explicitly retired. The tool
refuses to run unless every value is supplied, and (unless ``--commit`` is
given) prints the resolved plan and exits without writing.

Invoke from ``backend/``::

    python tools/prepare_dynamic_synthetic_cohort.py \
        --owner <uuid> --assessment <uuid> --source-release <uuid> \
        --run-seed sitewise:<day>:<label> --out var/<dir> \
        --accounts-csv var/<dir>/SELECTED_ACCOUNTS.csv \
        --receipt "<operator receipt>" [--commit]

Nothing in this module imports production code with a hardcoded research
identity; the identifiers come only from the command line.
"""
import argparse
import ast
import csv
import json
import sys
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid5, NAMESPACE_URL

from sqlalchemy import create_engine, text

sys.path.insert(0, 'src')
from sitewise.domain.customer_questionnaire import digest  # noqa: E402
from sitewise.services.cq_release_builder import release_rows, release_id_for  # noqa: E402
from sitewise.services.dynamic_cq_release import verify  # noqa: E402
from sitewise.services.cq_synthetic_binding import record_campaign_binding  # noqa: E402
from sitewise.db.models import cq_runtime_schema as db  # noqa: E402

#: The authoritative cluster this operator tool may write to. Not an identity —
#: a target guard. The tool refuses any other database.
AUTHORITY = ('project1_pg18_migrated_tests', 5544)

#: Run seeds that must never be rebound. The 2026-12-03 seed already owns
#: campaign ``a8cf9ac8…``; re-running with it would reuse that campaign, which
#: the specification forbids. New work uses a new seed, hence a new run and a
#: new campaign. This is a reuse *guard*, not a referenced identity.
RETIRED_RUN_SEEDS = frozenset({'sitewise:20261203:eleven-sixty-owner-authorized'})


def _args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--owner', required=True, help='operator user id that owns the new campaign')
    p.add_argument('--assessment', required=True, help='assessment the new campaign links to')
    p.add_argument('--source-release', required=True,
                   help='ADOPTED release whose manifest/policy are cloned as the synthetic counterpart')
    p.add_argument('--run-seed', required=True,
                   help='stable namespace seed; RUN = uuid5(NAMESPACE_URL, seed). Must not be a retired seed.')
    p.add_argument('--out', required=True, type=Path, help='output directory for PREPARED_RUNTIME.json')
    p.add_argument('--accounts-csv', type=Path, default=None,
                   help='existing 60-account CSV (defaults to <out>/SELECTED_ACCOUNTS.csv)')
    p.add_argument('--operator-config', type=Path,
                   default=Path('var/e2e/pg18/synthetic_cohort_20261125.py'),
                   help='module exposing OPERATOR_DSN (never logged)')
    p.add_argument('--receipt', required=True, help='operator receipt recorded on the run/grants')
    p.add_argument('--expected-accounts', type=int, default=60,
                   help='required distinct account count (default 60)')
    p.add_argument('--expected-questions', type=int, default=None,
                   help='if given, the source release must declare exactly this many questions')
    p.add_argument('--expected-assignment-revision', type=int, default=None,
                   help='if given, the source release assignment revision must equal this')
    p.add_argument('--commit', action='store_true',
                   help='perform the writes; without it the resolved plan is printed and nothing is written')
    return p.parse_args(argv)


def _operator_dsn(config_path: Path):
    tree = ast.parse(config_path.read_text(encoding='utf-8'))
    return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == 'OPERATOR_DSN' for t in n.targets))


def prepare(args=None):
    args = args or _args()

    if args.run_seed in RETIRED_RUN_SEEDS:
        raise SystemExit(
            f"refusing retired run seed {args.run_seed!r}: it already owns a historical "
            "campaign. Choose a new seed so a new run and campaign are created.")

    owner = UUID(args.owner)
    assessment = UUID(args.assessment)
    source = UUID(args.source_release)
    out = args.out
    accounts_csv = args.accounts_csv or (out / 'SELECTED_ACCOUNTS.csv')

    # Reuse the existing local operator configuration; never log credentials.
    dsn = _operator_dsn(args.operator_config)
    run = uuid5(NAMESPACE_URL, args.run_seed)
    plan_summary = {
        'owner': str(owner), 'assessment': str(assessment), 'source_release': str(source),
        'run_id': str(run), 'run_seed': args.run_seed, 'out': str(out),
        'accounts_csv': str(accounts_csv), 'expected_accounts': args.expected_accounts,
        'receipt': args.receipt, 'commit': bool(args.commit),
    }

    operator = create_engine(dsn)
    selected = list(csv.DictReader(accounts_csv.open(encoding='utf-8')))
    assert len(selected) == args.expected_accounts, (
        f"expected {args.expected_accounts} accounts, found {len(selected)} in {accounts_csv}")
    assert len({r['respondent_user_id'] for r in selected}) == args.expected_accounts

    with operator.begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one() == AUTHORITY, (
            f"refusing to write outside {AUTHORITY}")
        c.execute(text("SELECT set_config('project1.actor_id',:u,true)"), {'u': str(owner)})
        original = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'), {'r': source}).mappings().one()
        assert original['source_class'] == 'ADOPTED' and digest(original['manifest_json']) == original['manifest_hash']
        m = deepcopy(original['manifest_json'])
        policy = deepcopy(original['policy_json'])
        if args.expected_questions is not None:
            assert len(m['questions']) == args.expected_questions, (
                f"source release declares {len(m['questions'])} questions, expected {args.expected_questions}")
        if args.expected_assignment_revision is not None:
            assert m['assignment']['revision'] == args.expected_assignment_revision

        m['synthetic_test'] = {
            'run_id': str(run), 'source_release_id': str(source),
            'source_manifest_hash': original['manifest_hash'], 'origin': 'SYNTHETIC_TEST',
            'real_reportable': False}
        m['title'] = 'SYNTHETIC TECHNICAL TEST — parameterised counterpart'
        m['consent_text'] = {'EN': 'Simulated nonhuman test consent only. Not human respondent consent or customer demand evidence.'}
        m['consent_version'] = digest(m['consent_text'])
        m['consent_notice_hash'] = m['consent_version']
        m['version'] = digest([original['manifest_hash'], str(run), 'SYNTHETIC_TEST'])
        verify(m, policy)
        rid = release_id_for(digest(m))
        cid = uuid5(run, 'campaign')
        rows = release_rows(m, policy, release_id=rid, source_class='SYNTHETIC_FIXTURE')
        assert m['questions'] == original['manifest_json']['questions'] and policy == original['policy_json']

        plan_summary.update({'release_id': str(rid), 'campaign_id': str(cid),
                             'manifest_hash': digest(m)})
        if not args.commit:
            print(json.dumps({'dry_run': True, **plan_summary}))
            raise SystemExit(0)

        if not c.scalar(text('SELECT 1 FROM cq_manifest_releases WHERE id=:r'), {'r': rid}):
            c.execute(db.releases.insert().values(**rows['release']))
            c.execute(db.assignments.insert(), rows['assignments'])
            c.execute(db.campaigns.insert().values(id=cid, assessment_id=assessment,
                                                   owner_user_id=owner, release_id=rid))
        plan = {'source_release_id': str(source), 'release_id': str(rid), 'campaign_id': str(cid),
                'account_ids': [r['respondent_user_id'] for r in selected]}
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_import_runs WHERE run_id=:r'), {'r': run}):
            c.execute(text('INSERT INTO cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,plan_sha256,operator_receipt,manifest_json) '
                           'VALUES(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),
                      {'r': run, 'u': owner, 'h': digest(plan), 'receipt': args.receipt, 'm': json.dumps(plan)})
            c.execute(text("INSERT INTO cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,profile_anchor_sha256,operator_receipt) VALUES(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),
                      {'r': run, 'u': owner, 'h': digest(str(owner)), 'receipt': args.receipt})
            c.execute(text('INSERT INTO cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) VALUES(:r,:u,:receipt)'),
                      {'r': run, 'u': owner, 'receipt': args.receipt})
            campaign = c.execute(text('SELECT * FROM cq_campaigns WHERE id=:c'), {'c': cid}).mappings().one()
            record_campaign_binding(c, run_id=run, campaign=campaign, release_id=rid, manifest_hash=digest(m))

        cases = []
        for i, row in enumerate(selected):
            uid = UUID(row['respondent_user_id'])
            sid = uuid5(run, str(uid))
            key = f'cohort-{i:02d}'
            user = c.execute(text('SELECT email,account_status FROM users WHERE user_id=:u'), {'u': uid}).mappings().one()
            assert user['email'] == row['email'] and user['email'].endswith('@example.invalid') and user['account_status'] == 'active'
            profile = ('STRONG_POSITIVE' if i < 15 else 'MODERATE_POSITIVE' if i < 30 else 'MIXED'
                       if i < 42 else 'LOW_INTEREST' if i < 54 else 'NEGATIVE_NONE')
            existing = c.execute(text('SELECT id FROM cq_sessions WHERE campaign_id=:c AND respondent_user_id=:u'),
                                 {'c': cid, 'u': uid}).scalars().all()
            if existing:
                assert existing == [sid]
            else:
                c.execute(db.participants.insert().values(campaign_id=cid, respondent_user_id=uid))
                c.execute(db.sessions.insert().values(id=sid, campaign_id=cid, release_id=rid, respondent_user_id=uid,
                                                      locale='EN', revision=0, state='ACTIVE', consented=False,
                                                      consent_version=None))
                source_json = {'run_id': str(run), 'case_key': key, 'scenario': 'NORMAL', 'release_id': str(rid),
                               'manifest_hash': digest(m), 'origin': 'SYNTHETIC_TEST', 'real_reportable': False,
                               'consent_semantics': 'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT', 'profile': profile,
                               'operator_receipt': args.receipt}
                c.execute(text('INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) '
                               "VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),
                          {'s': sid, 'r': run, 'k': key, 'j': json.dumps(source_json), 'h': digest(source_json)})
                control = {**source_json, 'source_class': 'SYNTHETIC_FIXTURE', 'synthetic_run_id': str(run),
                           'session_id': str(sid), 'assessment_id': str(assessment), 'campaign_id': str(cid),
                           'owner_user_id': str(owner), 'respondent_user_id': str(uid), 'bank_version': m['bank_version'],
                           'instrument_version': m['version'], 'routing_version': m['policy_version'],
                           'consent_version': m['consent_version'], 'consent_hash': digest(m['consent_text']['EN']),
                           'research_mode': 'DEVELOPER_PREVIEW', 'eligibility': 'ELIGIBLE',
                           'qualification_version': 'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
                c.execute(db.controls.insert().values(session_id=sid, research_mode='DEVELOPER_PREVIEW', eligibility='ELIGIBLE',
                                                      qualification_version=control['qualification_version'],
                                                      source_json=control, source_hash=digest(control)))
            answers = {}
            for j, q in enumerate(m['questions']):
                codes = q['codes']
                labels = q['labels']['EN']
                interest = 'interest' in q['measurement_specification']['construct'].lower() and q['type'] == 'ordinal_single'
                selected_code = codes[(i + j) % len(codes)]
                if interest:
                    patterns = {'STRONG_POSITIVE': ['very interested'], 'MODERATE_POSITIVE': ['somewhat interested'],
                                'LOW_INTEREST': ['not very interested', 'somewhat uninterested', 'not interested'],
                                'NEGATIVE_NONE': ['very uninterested', 'not at all interested', 'not interested', 'not very interested']}.get(profile, [])
                    selected_code = next((code for phrase in patterns for code in codes
                                          if labels[code].lower().strip() == phrase), selected_code)
                elif profile == 'NEGATIVE_NONE':
                    selected_code = next((code for code in codes
                                          if any(t in labels[code].lower() for t in ['none', 'no preference', 'neither'])),
                                         selected_code)
                answers[q['id']] = selected_code
            cases.append({'session_id': str(sid), 'respondent_user_id': str(uid), 'case_key': key,
                          'profile': profile, 'answers': answers})

    result = {'run_id': str(run), 'campaign_id': str(cid), 'release_id': str(rid), 'assessment_id': str(assessment),
              'owner_user_id': str(owner), 'manifest_hash': digest(m), 'manifest': m, 'cases': cases,
              'origin': 'SYNTHETIC_TEST', 'real_reportable': False, 'production_fielding_granted': False}
    out.mkdir(parents=True, exist_ok=True)
    (out / 'PREPARED_RUNTIME.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps({k: result[k] for k in ['run_id', 'campaign_id', 'release_id', 'origin', 'real_reportable']}))


if __name__ == '__main__':
    prepare()
