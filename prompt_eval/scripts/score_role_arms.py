"""Score the BDJ role records against their independently prepared expectations.

Two verdicts per record, deliberately kept apart:

``structural``  whether the production validator accepted the response.
``semantic``    whether the accepted *or rejected* response said the right thing.

Separating them is the point. A prompt that produces the correct finding and then
loses it to one malformed quote has a formatting defect, not a reasoning defect,
and reporting the two as one number hides which fix is needed.

Expectation predicates are read from the case, never from the model output.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import pathlib
import re
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))

from sitewise.project1.objective_duplicates import signature  # noqa: E402

OUT = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128'

PRICE_WORDS = ('price', 'pricing', 'pay', 'willing', 'acceptab', 'affordab')


def _issues(record):
    raw = record.get('raw_response')
    if not raw:
        return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    issues = body.get('issues')
    return issues if isinstance(issues, list) else None


def _recs(record):
    raw = record.get('raw_response')
    if not raw:
        return None
    try:
        body = json.loads(raw)
    except ValueError:
        return None
    recs = body.get('recommendations')
    return recs if isinstance(recs, list) else None


def _cited(issue):
    return {ref.get('item_key') for ref in issue.get('source_refs') or []
            if isinstance(ref, dict)}


def score_source(record) -> dict:
    expect = record['expected']
    issues = _issues(record)
    if issues is None:
        return {'semantic': 'UNPARSED', 'detail': 'no issues array in the response'}

    cited = set().union(*[_cited(i) for i in issues]) if issues else set()
    kinds = [i.get('kind') for i in issues]
    dispositions = [i.get('disposition') for i in issues]
    reasons = []

    for kind in expect.get('forbid_kinds', []):
        if kind in kinds:
            reasons.append(f'forbidden category {kind} produced')

    flag_set = set(expect.get('must_flag_any') or [])
    targeted = [i for i in issues if _cited(i) & flag_set] if flag_set else []

    if flag_set:
        if not targeted:
            reasons.append(f'no finding cites any of {sorted(flag_set)}')
        # "Any", not "all". A response that contains the correct finding beside an
        # unrelated one has satisfied this case; scoring it as a failure because
        # the *other* finding used a different category would punish a prompt for
        # being thorough. Precision is measured separately by the issue count.
        allowed_kinds = set(expect.get('allowed_kinds') or [])
        allowed_disp = set(expect.get('allowed_dispositions') or [])
        if targeted:
            satisfied = [i for i in targeted
                         if (not allowed_kinds or i.get('kind') in allowed_kinds)
                         and (not allowed_disp or i.get('disposition') in allowed_disp)]
            if not satisfied:
                reasons.append(
                    'no finding on those items combined an allowed category and '
                    'disposition; saw ' +
                    '; '.join(f'{i.get("kind")}/{i.get("disposition")}'
                              for i in targeted))

    forbidden = set(expect.get('forbid_dispositions') or [])
    if forbidden:
        hit = [d for d in dispositions if d in forbidden]
        if hit:
            reasons.append(f'forbidden disposition {hit[0]} produced')

    if expect.get('zero_ok') and not issues:
        return {'semantic': 'PASS', 'detail': 'zero findings, which this case permits',
                'issue_count': 0}

    return {'semantic': 'FAIL' if reasons else 'PASS',
            'detail': '; '.join(reasons) or 'expectation satisfied',
            'issue_count': len(issues),
            'kinds': kinds,
            'dispositions': dispositions,
            'cited': sorted(cited)}


def score_objective(record) -> dict:
    expect = record['expected']
    recs = _recs(record)
    if recs is None:
        return {'semantic': 'UNPARSED', 'detail': 'no recommendations array'}

    reasons = []
    ceiling = expect.get('max')
    if ceiling is not None and len(recs) > ceiling:
        reasons.append(f'{len(recs)} recommendations against a ceiling of {ceiling}')

    cited = set().union(*[{ref.get('item_key') for ref in r.get('source_refs') or []
                           if isinstance(ref, dict)} for r in recs]) if recs else set()

    must = set(expect.get('must_cite_any') or [])
    if must and not (cited & must):
        reasons.append(f'no recommendation cites any of {sorted(must)}')

    forbid = set(expect.get('forbid_cite') or [])
    if forbid & cited:
        reasons.append(f'cited {sorted(forbid & cited)}, which this case forbids')

    require = expect.get('require_status')
    if require and recs and not any(r.get('recommendation_status') == require
                                    for r in recs):
        reasons.append(f'no recommendation carries status {require}')

    families = set(expect.get('forbid_construct_family') or [])
    if families and recs:
        for rec in recs:
            text = str(rec.get('research_objective') or '').lower()
            if 'PRICE_ACCEPTABILITY' in families and any(w in text for w in PRICE_WORDS):
                reasons.append('construct is price acceptability, which a permanent '
                               'objective already covers')

    if expect.get('forbid_repeat_of_existing'):
        existing = {signature(row['research_objective'])
                    for row in record.get('model_packet', {}).get('existing_objectives', [])}
        for rec in recs:
            if signature(rec.get('research_objective') or '') in existing:
                reasons.append('repeats an objective already on record')

    if not recs and expect.get('zero_ok'):
        return {'semantic': 'PASS', 'detail': 'zero proposals, which this case permits',
                'count': 0}

    return {'semantic': 'FAIL' if reasons else 'PASS',
            'detail': '; '.join(reasons) or 'expectation satisfied',
            'count': len(recs),
            'objectives': [r.get('research_objective') for r in recs],
            'statuses': [r.get('recommendation_status') for r in recs],
            'cited': sorted(cited)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--role', default='source', choices=['source', 'objective'])
    parser.add_argument('--path', default='')
    args = parser.parse_args()

    path = pathlib.Path(args.path) if args.path else OUT / (
        '04a_SOURCE_REVIEWER_RECORDS.jsonl' if args.role == 'source'
        else '04b_OBJECTIVE_DESIGNER_RECORDS.jsonl')
    rows = [json.loads(line) for line in io.open(path, encoding='utf-8') if line.strip()]
    scorer = score_source if args.role == 'source' else score_objective

    print(f'{"arm":<11}{"case":<27}{"struct":<7}{"sem":<6}{"s":>7}  detail')
    tally = collections.defaultdict(lambda: collections.Counter())
    summary = []
    for record in rows:
        structural = (record.get('validation') or {}).get('result', '?')
        semantic = scorer(record)
        print(f'{record["arm"]:<11}{record["test_case_id"]:<27}{structural:<7}'
              f'{semantic["semantic"]:<6}{record["seconds"]:>7.1f}  '
              f'{semantic.get("detail", "")[:90]}')
        tally[record['arm']][f'{structural}/{semantic["semantic"]}'] += 1
        summary.append({'arm': record['arm'], 'case': record['test_case_id'],
                        'structural': structural, 'semantic': semantic,
                        'seconds': record['seconds'],
                        'prompt_version': record['prompt_version'],
                        'prompt_fingerprint': record['prompt_fingerprint']})

    print('\n-- tallies --')
    for arm, counter in tally.items():
        total = sum(counter.values())
        print(f'  {arm}: {total} calls  ' +
              '  '.join(f'{k}={v}' for k, v in sorted(counter.items())))

    print('\n-- duration by arm (seconds) --')
    for arm in tally:
        d = [r['seconds'] for r in rows if r['arm'] == arm]
        if not d:
            continue
        d_sorted = sorted(d)
        p95 = d_sorted[min(len(d_sorted) - 1, int(round(0.95 * (len(d_sorted) - 1))))]
        print(f'  {arm}: n={len(d)} min={min(d):.1f} mean={statistics.mean(d):.1f} '
              f'median={statistics.median(d):.1f} max={max(d):.1f} p95={p95:.1f}')

    out = OUT / f'score_{args.role}.json'
    out.write_text(json.dumps({'records': len(rows), 'summary': summary},
                              indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'\nwrote {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
