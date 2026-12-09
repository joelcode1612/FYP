"""EGD-CS independent runtime acceptance probe.

Read-only database access; deterministic in-memory execution of the real
ready-set interpreter. No QG/AR calls, no persistence, no respondent data.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1.routing_design_engine import (
    RecordedTransitionAnswer,
    TransitionReleaseAuthority,
    _execute_ready_set,
    internal_fact_ids,
    transition_design_from_dict,
    transition_digest,
)

M2 = UUID("da774d86-2e75-41a5-8ab2-39bb96a7cd12")
OWNER = UUID("f56fa3fa-6dde-4176-92e5-d8a460aafd01")
MARKET = UUID("a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff")
RELEASE = UUID("88632cdc-bae0-5b2c-8b9a-fe08720cd073")
POLICY_EVENT = UUID("6223c7fc-9942-4848-9de1-5bbb98ebb1be")
REV = 14
FORMAT_Q = "v7:10becdb2-bbee-5035-a1f8-113da5499dcd"


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


def _jsonable(value):
    if isinstance(value, (dict, list, tuple, str, int, float, bool)) or value is None:
        return value
    if isinstance(value, UUID):
        return str(value)
    return str(value)


def main() -> int:
    out: dict = {
        "identities": {
            "marketplace_assessment": str(MARKET),
            "m2_assessment": str(M2),
            "owner": str(OWNER),
            "revision": REV,
            "release": str(RELEASE),
            "policy_event": str(POLICY_EVENT),
        }
    }

    with routing_session_for(str(OWNER), write=False) as session:
        response = Response()
        bundle = api.confirmed_pool_policy(M2, REV, _User(OWNER), session, response)["bundle"]
        contract = api.execution_contract(M2, REV, _User(OWNER), session, response)
        try:
            rel = session.execute(
                text(
                    "SELECT id, manifest_hash, policy_hash, source_class, "
                    "jsonb_array_length(manifest_json->'questions') AS question_count "
                    "FROM cq_manifest_releases WHERE id=:rid"
                ),
                {"rid": str(RELEASE)},
            ).mappings().one()
            release_row = {k: _jsonable(v) for k, v in dict(rel).items()}
            release_row["assignment_count"] = session.execute(
                text("SELECT count(*) FROM cq_question_assignments WHERE release_id=:rid"),
                {"rid": str(RELEASE)},
            ).scalar()
            release_row["session_count"] = session.execute(
                text("SELECT count(*) FROM cq_sessions WHERE release_id=:rid"),
                {"rid": str(RELEASE)},
            ).scalar()
        except Exception as exc:  # pragma: no cover - readback visibility
            release_row = {"error": f"{type(exc).__name__}: {exc}"}
        out["release_readback"] = release_row

    design = transition_design_from_dict(bundle["design"])
    fingerprint = transition_digest(design)
    policy = design.ready_set_policy
    internal = internal_fact_ids(design)
    respondent = [q for q in design.questions if q.question_id not in internal]
    rules = {r.question_id: r for r in policy.question_rules}
    derived_sources = {str(r["source_question_id"]) for r in design.derived_facts}
    derived_fact_nodes = {
        "DERIVED_INTERNAL_PREFIX_" + str(r["fact_id"])
        for r in design.derived_facts
    }

    followups = []
    for q in respondent:
        gates = {c.question_id for c in q.applicability}
        if gates & (internal | derived_fact_nodes) or q.question_id in {
            "v7:45396734-7517-5959-8c53-a7c21f8cff54",
            "v7:42ff5705-392f-5038-8cb0-7bf189750d17",
        }:
            followups.append(q.question_id)
    independent = [q.question_id for q in respondent if q.question_id not in followups]

    out["instrument"] = {
        "execution_mode": design.execution_mode,
        "configuration_id": design.configuration_id,
        "design_digest": fingerprint,
        "revision": design.revision,
        "respondent_question_count": len(respondent),
        "independent_count": len(independent),
        "conditional_followup_count": len(followups),
        "independent_questions": independent,
        "conditional_followups": followups,
        "derived_fact_sources": sorted(derived_sources),
        "derived_facts": [
            {
                "fact_id": str(r["fact_id"]),
                "node_id": "DERIVED:" + str(r["fact_id"]),
                "definition_digest": r["definition_digest"],
                "source_question_id": str(r["source_question_id"]),
            }
            for r in design.derived_facts
        ],
        "question_versions": contract.get("question_bindings"),
        "question_rules": [
            {
                "question_id": q.question_id,
                "obligation": rules[q.question_id].item_obligation,
                "availability": rules[q.question_id].availability,
                "priority": rules[q.question_id].priority,
                "applicability": [
                    {"question_id": c.question_id, "operator": c.operator, "code": c.code}
                    for c in q.applicability
                ],
                "codes": list(q.codes),
            }
            for q in respondent
        ],
    }
    out["execution_policy"] = {
        "contract": {
            k: contract.get(k)
            for k in (
                "ready_set_policy_adopted",
                "adopted_manifest_sha256",
                "adopted_stopping_policy_id",
                "adopted_terminal_policy_kinds",
                "confirmed_question_count",
                "blockers",
            )
        },
        "policy_id": policy.policy_id,
        "selection_policy_id": policy.selection_policy_id,
        "stopping_policy_id": policy.stopping_policy_id,
        "catalogue_digest": policy.catalogue_digest,
        "catalogue_version": policy.catalogue_version,
        "catalogue_approval_ref": policy.catalogue_approval_ref,
        "allow_incomplete_submission": policy.allow_incomplete_submission,
        "allow_supplementary_omission": policy.allow_supplementary_omission,
        "evidence_completion_policy_id": policy.evidence_completion_policy_id,
        "hard_dependencies": list(policy.hard_dependencies),
        "requirements": [
            {
                "requirement_id": r.requirement_id,
                "mandatory": r.mandatory,
                "evidence_role": r.evidence_role,
                "applicability": [
                    {"question_id": c.question_id, "operator": c.operator, "code": c.code}
                    for c in r.applicability
                ],
            }
            for r in policy.requirements
        ],
        "mappings": [
            {
                "question_id": m.question_id,
                "requirement_id": m.requirement_id,
                "substantive_codes": list(m.substantive_codes),
                "approval_ref": m.approval_ref,
            }
            for m in policy.mappings
        ],
        "terminals": [
            {"policy_id": t.policy_id, "kind": t.kind, "reason": t.reason}
            for t in design.terminals
        ],
        "adoption_ids": bundle.get("adoption_ids"),
        "catalogue_adoption_ids": bundle.get("evidence_catalogue_adoption_ids"),
    }

    substantive: dict[str, list[str]] = defaultdict(list)
    for m in policy.mappings:
        substantive.setdefault(m.question_id, list(m.substantive_codes))

    authority = TransitionReleaseAuthority(
        design_digest=fingerprint,
        configuration_id=design.configuration_id,
        revision=design.revision,
        receipt="EGD-CS-INDEPENDENT-ACCEPTANCE-20261209-IN_MEMORY",
        policies=(),
    )

    def run_journey(label: str, forced_code: str) -> dict:
        answers: list[RecordedTransitionAnswer] = []
        presented: list[str] = []
        seen: set[str] = set()
        terminal = None
        steps = 0
        for steps in range(len(respondent) + 4):
            terminal = _execute_ready_set(
                design,
                authority=authority,
                answers=tuple(answers),
                fingerprint=fingerprint,
            )
            if terminal["status"] != "AWAITING_ANSWER":
                break
            qid = terminal["next_question_id"]
            presented.append(qid)
            if qid in seen:
                return {
                    "label": label,
                    "defect": "REPEATED_QUESTION_WITHOUT_PROGRESS",
                    "question": qid,
                    "presented": presented,
                }
            seen.add(qid)
            if qid == FORMAT_Q:
                codes = (forced_code,)
            else:
                allowed = next(q.codes for q in respondent if q.question_id == qid)
                pool = [c for c in substantive.get(qid, []) if c in allowed]
                codes = (pool[0],) if pool else tuple(allowed[:1])
            answers.append(RecordedTransitionAnswer(qid, tuple(codes), f"{label}-evt-{steps}"))

        eligibility = terminal["eligibility"]
        withheld = terminal.get("unresolved_applicability", [])
        withheld_ids = {w["question_id"] for w in withheld}
        non_applicable = sorted(
            qid for qid, state in eligibility.items()
            if state in ("INAPPLICABLE", "SKIP_NOT_APPLICABLE")
        )
        applicable = sorted(
            q.question_id for q in respondent
            if q.question_id not in non_applicable and q.question_id not in withheld_ids
        )
        outstanding = sorted(
            q.question_id for q in respondent
            if rules[q.question_id].item_obligation == "ASK_WHEN_APPLICABLE"
            and q.question_id not in {a.question_id for a in answers}
            and q.question_id not in non_applicable
            and q.question_id not in withheld_ids
        )
        evidence = terminal["evidence"]
        return {
            "label": label,
            "forced_code": forced_code,
            "steps": steps,
            "presentation_order": presented,
            "selected_answers": [
                {"question_id": a.question_id, "codes": list(a.codes), "event_id": a.event_id}
                for a in answers
            ],
            "applicable_questions": applicable,
            "non_applicable_questions": non_applicable,
            "withheld_unresolved_applicability": withheld,
            "derived_fact_states": terminal["derived_fact_states"],
            "evidence": evidence,
            "mandatory_evidence": [e for e in evidence if e["mandatory"]],
            "optional_evidence": [e for e in evidence if not e["mandatory"]],
            "unresolved_mandatory": terminal["unresolved_mandatory"],
            "outstanding_items": outstanding,
            "remaining_ready_set": terminal["ready_set"],
            "terminal": {
                "status": terminal["status"],
                "can_submit": terminal["can_submit"],
                "reason": terminal["reason"],
                "policy_id": terminal["policy_id"],
            },
            "eligibility": eligibility,
            "trace": terminal["trace"],
            "repeated_question_detected": False,
            "dead_end_detected": (
                terminal["status"] in ("EVIDENCE_INSUFFICIENT", "HOLD_BLOCKED")
                and not terminal["ready_set"]
            ),
        }

    cases = [
        ("J1_DINE_IN", "DINE_IN"),
        ("J2_TAKEAWAY", "TAKEAWAY"),
        ("J3_EQUAL_PREFERENCE", "EQUAL_PREFERENCE"),
        ("J4_NEITHER", "NEITHER"),
        ("J5_CANNOT_JUDGE", "CANNOT_JUDGE"),
        ("J6_PREFER_NOT_TO_ANSWER", "PREFER_NOT_TO_ANSWER"),
    ]
    out["journeys"] = [run_journey(label, code) for label, code in cases]

    # Pattern classification from adopted policy + compiled relationships + traces.
    terminal_kinds = set(contract.get("adopted_terminal_policy_kinds") or [])
    gates = {}
    for q in respondent:
        parent_ids = {
            c.question_id for c in q.applicability
            if c.question_id in {r.question_id for r in respondent}
        }
        for parent in parent_ids:
            gates.setdefault(parent, set()).add(q.question_id)
    branch_parents = sorted(p for p, targets in gates.items() if len(targets) > 1)
    gate_count = sum(len(v) for v in gates.values())
    conditional_rules = [
        q.question_id for q in respondent if q.applicability
    ]
    skip_observed = any(
        j["non_applicable_questions"] for j in out["journeys"]
    )
    normal_observed = any(
        j["terminal"]["status"] == "NORMAL_COMPLETE" for j in out["journeys"]
    )
    out["pattern_matrix"] = [
        {
            "pattern": "P01",
            "name": "Screen-out",
            "status": "APPLICABLE" if "SCREEN_OUT" in terminal_kinds else "NOT_APPLICABLE",
            "evidence": {
                "adopted_terminal_kinds": sorted(terminal_kinds),
                "screen_out_terminal_observed": any(
                    j["terminal"]["status"] == "SCREEN_OUT" for j in out["journeys"]
                ),
            },
        },
        {
            "pattern": "P02",
            "name": "Conditional branching",
            "status": "APPLICABLE" if branch_parents else "NOT_APPLICABLE",
            "evidence": {
                "branch_parents": branch_parents,
                "parent_to_targets": {k: sorted(v) for k, v in gates.items()},
                "conditional_rules": conditional_rules,
                "distinct_journey_outcomes": sorted({
                    j["terminal"]["status"] for j in out["journeys"]
                }),
            },
        },
        {
            "pattern": "P03",
            "name": "Skip logic",
            "status": "APPLICABLE" if gate_count and skip_observed else "NOT_APPLICABLE",
            "evidence": {
                "question_gate_count": gate_count,
                "skip_observed_in_journeys": skip_observed,
                "non_applicable_by_journey": {
                    j["label"]: j["non_applicable_questions"] for j in out["journeys"]
                },
            },
        },
        {
            "pattern": "P04",
            "name": "Early completion",
            "status": "APPLICABLE" if "EARLY_COMPLETE" in terminal_kinds else "NOT_APPLICABLE",
            "evidence": {
                "adopted_terminal_kinds": sorted(terminal_kinds),
                "early_complete_terminal_observed": any(
                    j["terminal"]["status"] == "EARLY_COMPLETE" for j in out["journeys"]
                ),
                "evidence_completion_policy_id": policy.evidence_completion_policy_id,
            },
        },
        {
            "pattern": "P05",
            "name": "Normal completion",
            "status": "APPLICABLE" if normal_observed and "NORMAL_COMPLETE" in terminal_kinds else "NOT_VERIFIED",
            "evidence": {
                "normal_complete_observed": normal_observed,
                "adopted_terminal_kinds": sorted(terminal_kinds),
                "stopping_policy_id": policy.stopping_policy_id,
                "adopted_stopping_policy_id": contract.get("adopted_stopping_policy_id"),
                "normal_complete_by_journey": {
                    j["label"]: j["terminal"]["status"] for j in out["journeys"]
                },
            },
        },
    ]

    path = Path("C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/egd_cs_acceptance_20261209.json")
    path.write_text(json.dumps(out, indent=2, default=_jsonable), encoding="utf-8")
    print(f"wrote {path}")
    print("instrument", len(respondent), "respondent questions /", len(independent),
          "independent /", len(followups), "follow-ups")
    print("release", release_row)
    for j in out["journeys"]:
        print(j["label"], j["terminal"]["status"], "can_submit=", j["terminal"]["can_submit"])
    for p in out["pattern_matrix"]:
        print(p["pattern"], p["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
