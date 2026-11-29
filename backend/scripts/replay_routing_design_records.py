"""Replay the twelve recorded cloud executions through the corrected diagnostics.

Reads, never writes, the evidence records. Produces a separate evaluation artifact
so the historical report stays a historical report.

    backend/.venv/Scripts/python.exe backend/scripts/replay_routing_design_records.py

No provider call is made. No field is fabricated. A record whose output was not
safely parsed is reported as such and excluded from every candidate count.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'src'))

BASE = ROOT / 'deliverables' / 'adaptive_llm_design_20261129'
OUT = ROOT / 'deliverables' / 'adaptive_design_integration_20261129'
ROUNDS = ('cloud_round1', 'cloud_round3', 'cloud_round4', 'cloud_round4b', 'cloud_round4c')

#: A question id named in prose, so an abstention can be attributed when the model
#: says which question it is declining.
_QUESTION_IN_TEXT = re.compile(r'TESTQ-[A-Z0-9-]+')

from sitewise.project1 import routing_design_consistency as CONS  # noqa: E402
from sitewise.project1 import routing_design_semantics as SEM  # noqa: E402
from sitewise.project1.routing_design_contract import read_candidate  # noqa: E402
from sitewise.project1.routing_design_replay import (  # noqa: E402
    iter_candidates, replay_record,
)


def load_records() -> list[dict]:
    records = []
    for round_name in ROUNDS:
        for path in sorted((BASE / round_name).glob('*.json')):
            if path.name == 'gates.json' or path.name.startswith('summary'):
                continue
            record = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(record, dict) or 'call_id' not in record:
                continue
            record['_round'] = round_name
            records.append(record)
    return records


def observations_from(records: list[dict]) -> list[CONS.Observation]:
    """One observation per parsed candidate, with its configuration's vocabulary.

    An abstention has no ``related_questions`` field — the 1.2 type deliberately
    does not let an abstention name a design. Its target is therefore read from
    the reason text when the model names a question, and left ``UNATTRIBUTED``
    otherwise. Guessing a question for an abstention would let two unrelated
    abstentions be reported as a contradiction about a question neither of them
    addressed.
    """
    observations: list[CONS.Observation] = []
    for record in records:
        packet = record.get('input_packet') or {}
        facts = frozenset((packet.get('facts') or {}).keys())
        stimuli = frozenset(f for f in facts if SEM.is_stimulus(f))
        parsed = record.get('parsed_response') or {}
        if not parsed:
            continue
        for kind, raw in iter_candidates(parsed):
            read = read_candidate(raw, kind)
            conditions = []
            for c in read.cause_conditions:
                if isinstance(c, dict):
                    conditions.append((c.get('fact'), c.get('operator'),
                                       tuple(c.get('values') or ())))
            effects = []
            for e in read.routing_effects:
                if isinstance(e, dict):
                    effects.append((e.get('question_id'), e.get('effect')))

            question_id = ''
            if read.related_questions:
                question_id = read.related_questions[0]
            elif effects:
                question_id = effects[0][0]
            else:
                match = _QUESTION_IN_TEXT.search(read.abstention_reason or '')
                question_id = match.group(0) if match else CONS.UNATTRIBUTED

            observations.append(CONS.Observation(
                configuration_id=record.get('configuration_id') or '',
                question_id=question_id,
                decision=kind,
                conditions=tuple(sorted(conditions)),
                operator=read.logical_operator,
                effects=tuple(effects),
                abstention_code=read.abstention_code or None,
                abstention_reason=read.abstention_reason or None,
                facts=facts,
                stimuli=stimuli,
                source=record.get('call_id') or '',
                prompt_fingerprint=(record.get('design_body_sha256')
                                    or record.get('request_sha256') or ''),
            ))
    return observations


def main() -> int:
    records = load_records()
    replays = [replay_record(r) for r in records]
    for replay, record in zip(replays, records):
        replay['round'] = record['_round']

    observations = observations_from(records)
    consistency = CONS.evaluate(observations)

    parsed = [r for r in replays if r['parse_state'] == 'PARSED']
    candidates = [c for r in parsed for c in r['candidates']]

    summary = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'records': len(replays),
        'parse_states': {
            state: sum(1 for r in replays if r['parse_state'] == state)
            for state in ('PARSED', 'NOT_PARSED', 'CONTEXT_UNREBUILDABLE')},
        'candidates': len(candidates),
        'proposals': sum(1 for c in candidates if c['decision'] == 'PROPOSE'),
        'abstentions': sum(1 for c in candidates if c['decision'] != 'PROPOSE'),
        'structurally_valid': sum(1 for c in candidates if c['structurally_valid']),
        'semantic_states': {
            state: sum(1 for c in candidates if c.get('semantic_state') == state)
            for state in ('VALID', 'UNRESOLVED', 'INVALID')},
        'semantically_valid': sum(1 for c in candidates if c['semantically_valid']),
        'eligible_for_further_review': sum(
            1 for c in candidates if c['eligible_for_further_review']),
        'cloud_calls_made': 0,
        'budget': '50/50 exhausted',
    }

    payload = {
        'summary': summary,
        'replays': replays,
        'consistency': consistency,
        'observations': len(observations),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'offline_replay.json').write_text(
        json.dumps(payload, indent=1, ensure_ascii=False, default=str),
        encoding='utf-8')

    (OUT / 'OFFLINE_REPLAY_MATRIX.md').write_text(
        _markdown(summary, replays, consistency), encoding='utf-8')

    print(json.dumps(summary, indent=1))
    print()
    print('consistency verdicts:')
    for row in consistency['per_question']:
        print(f"  {row['question_id']:16s} {row['verdict']}")
    print(f"  cause categories : {consistency['cause_categories']['verdict']}")
    print()
    print(f'wrote {OUT.relative_to(ROOT)}/offline_replay.json')
    return 0


def _markdown(summary: dict, replays: list[dict], consistency: dict) -> str:
    lines = [
        '# Offline re-evaluation matrix',
        '',
        f"Generated {summary['generated_at']}. **No cloud call was made.**",
        '',
        'Every figure below was recomputed from the recorded artifacts by the',
        'corrected diagnostics. The original validation and reference comparison',
        'are preserved verbatim in `offline_replay.json` under `original`.',
        '',
        '## Summary',
        '',
        '| Quantity | Value |',
        '|---|---|',
        f"| Records replayed | {summary['records']} |",
        f"| Safely parsed | {summary['parse_states']['PARSED']} |",
        f"| Not parsed (excluded from all counts) | {summary['parse_states']['NOT_PARSED']} |",
        f"| Candidates inspected | {summary['candidates']} |",
        f"| — proposals | {summary['proposals']} |",
        f"| — abstentions | {summary['abstentions']} |",
        f"| Structurally valid | {summary['structurally_valid']} |",
        f"| Semantically valid | {summary['semantic_states']['VALID']} |",
        f"| Semantically unresolved (finding, not disqualification) | {summary['semantic_states']['UNRESOLVED']} |",
        f"| Semantically invalid | {summary['semantic_states']['INVALID']} |",
        f"| Eligible for further review | {summary['eligible_for_further_review']} |",
        '',
        '## Per-call re-evaluation',
        '',
        '| Round | Call | Config | Parse | Candidate | Decision | Structural | Semantic | At the time |',
        '|---|---|---|---|---|---|---|---|---|',
    ]
    for r in replays:
        if r['parse_state'] != 'PARSED':
            lines.append(
                f"| {r['round']} | `{r['call_id']}` | {r['configuration_id']} | "
                f"**{r['parse_state']}** ({r.get('not_parsed_cause', '')}) | — | — | — | — | — |")
            continue
        for c in r['candidates']:
            lines.append(
                f"| {r['round']} | `{r['call_id']}` | {r['configuration_id']} | parsed | "
                f"`{c['candidate_id']}` | {c['decision']} | "
                f"{'yes' if c['structurally_valid'] else 'no'} | "
                f"{c.get('semantic_state', '—')} | "
                f"{'ACCEPTED' if c['admissible_at_the_time'] else 'REFUSED'} |")

    lines += ['', '## Semantic findings on previously refused candidates', '']
    found = False
    for r in replays:
        if r['parse_state'] != 'PARSED':
            continue
        for c in r['candidates']:
            if c['semantic_codes']:
                found = True
                lines.append(
                    f"- `{r['call_id']}` / `{c['candidate_id']}`: "
                    + ', '.join(f'`{code}`' for code in c['semantic_codes']))
    if not found:
        lines.append('- None: no refused candidate carried a semantic defect beyond '
                     'its presentation failure.')

    lines += ['', '## Consistency (D-14, D-17)', '',
              f"Overall: **{consistency['cause_categories']['verdict']}** for cause "
              'categories.', '',
              '| Question | Verdict | Findings |', '|---|---|---|']
    for row in consistency['per_question']:
        kinds = sorted({f['kind'] for f in row['findings']})
        lines.append(f"| `{row['question_id']}` | {row['verdict']} | "
                     + (', '.join(kinds) if kinds else '—') + ' |')

    lines += ['', '### Cause-category findings', '']
    if consistency['cause_categories']['findings']:
        for f in consistency['cause_categories']['findings']:
            lines.append(f"- **{f['kind']}** — `{f['configuration_id']}` / "
                         f"`{f['question_id']}`: {f['detail']}")
    else:
        lines.append('- None.')

    lines += ['', '> ' + consistency['limitation'], '']
    return '\n'.join(lines)


if __name__ == '__main__':
    raise SystemExit(main())
