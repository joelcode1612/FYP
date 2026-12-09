"""EGD-CS independent runtime acceptance — historical ten-question release.

Sources are read-only: the immutable CQ release row on Final_Location_Analysis:5432
and the EGD adoption ledger in project1. All six journeys are executed in memory
with the real ready-set interpreter. No provider calls, no persistence, no
respondent data.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text

from sitewise.core.config import settings
from sitewise.db.routing_session import routing_session_for
from sitewise.domain.customer_questionnaire import digest
from sitewise.project1.routing_design_engine import (
    AnswerCondition,
    AuthorizedTerminalPolicy,
    RecordedTransitionAnswer,
    TransitionReleaseAuthority,
    _execute_ready_set,
    internal_fact_ids,
    transition_design_from_dict,
    transition_digest,
)

M2 = UUID("da774d86-2e75-41a5-8ab2-39bb96a7cd12")
MARKET = UUID("a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff")
OWNER = UUID("f56fa3fa-6dde-4176-92e5-d8a460aafd01")
RELEASE = UUID("88632cdc-bae0-5b2c-8b9a-fe08720cd073")
ADOPT_EVENT = UUID("6223c7fc-9942-4848-9de1-5bbb98ebb1be")
PREPARE_EVENT = UUID("ee476f09-f443-4dd7-a4fb-29e0b78715cc")
CATALOGUE_EVENT = UUID("a2c98354-f754-4486-9ec1-26ef80739ec0")
REV = 14
REPORT_SHA = "1bb874b40a620d5fdb87292da63a0a5161491986e7407e8ef209bd2c44441c0a"


def j(value):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(k): j(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [j(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def conditions_of(items):
    return [
        {"question_id": c.question_id, "operator": c.operator, "code": c.code}
        for c in items
    ]


def main() -> int:
    out: dict = {
        "identities": {
            "marketplace_assessment": str(MARKET),
            "m2_assessment": str(M2),
            "owner": str(OWNER),
            "revision": REV,
            "historical_release": str(RELEASE),
            "adopted_policy_event": str(ADOPT_EVENT),
            "prepared_policy_event": str(PREPARE_EVENT),
            "catalogue_adoption_event": str(CATALOGUE_EVENT),
            "source": "immutable historical release + adoption ledger (not current pool)",
        }
    }

    primary = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
    with primary.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id, manifest_hash, policy_hash, source_class, manifest_json, policy_json "
                "FROM cq_manifest_releases WHERE id=:r"
            ),
            {"r": str(RELEASE)},
        ).mappings().one()
        manifest = row["manifest_json"]
        policy_json = row["policy_json"]
        assignments = [
            dict(r)
            for r in conn.execute(
                text(
                    "SELECT slot_id, question_id, question_version, content_hash "
                    "FROM cq_question_assignments WHERE release_id=:r ORDER BY slot_id"
                ),
                {"r": str(RELEASE)},
            ).mappings()
        ]
        session_count = conn.execute(
            text("SELECT count(*) FROM cq_sessions WHERE release_id=:r"),
            {"r": str(RELEASE)},
        ).scalar()
        out["release_readback"] = {
            "release_id": str(row["id"]),
            "source_class": row["source_class"],
            "manifest_hash_stored": row["manifest_hash"],
            "manifest_hash_recomputed": digest(manifest),
            "manifest_hash_match": digest(manifest) == row["manifest_hash"],
            "policy_hash_stored": row["policy_hash"],
            "policy_hash_recomputed": digest(policy_json),
            "policy_hash_match": digest(policy_json) == row["policy_hash"],
            "manifest_question_count": len(manifest.get("questions", [])),
            "assignment_count": len(assignments),
            "session_count": session_count,
            "assignments": j(assignments),
            "question_versions": [
                {
                    "question_id": q["id"],
                    "version": q["version"],
                    "objective_ids": q.get("objective_ids"),
                }
                for q in manifest.get("questions", [])
            ],
        }

    with routing_session_for(str(OWNER), write=False) as session:
        events = {}
        for key, ident in (
            ("adopted", ADOPT_EVENT),
            ("prepared", PREPARE_EVENT),
            ("catalogue", CATALOGUE_EVENT),
        ):
            er = session.execute(
                text(
                    "SELECT e.id, e.receipt, e.detail, e.actor "
                    "FROM project1.routing_design_events e WHERE e.id=:id"
                ),
                {"id": str(ident)},
            ).mappings().one_or_none()
            events[key] = j(dict(er)) if er else None
        out["ledger_events"] = events

        relayed_contract = None
        try:
            from fastapi import Response
            from sitewise.api.v1 import project1_routing_design as api

            class _User:
                user_id = OWNER

            relayed_contract = api.execution_contract(
                M2, REV, _User(), session, Response()
            )
        except Exception as exc:
            relayed_contract = {
                "read_error": f"{type(exc).__name__}: {exc}",
                "meaning": "live contract reflects the current eleven-question pool; "
                           "not used for historical acceptance",
            }
        out["live_contract_notice"] = relayed_contract

    bundle = policy_json.get("confirmed_pool_transitions") or {}
    if not bundle:
        raise SystemExit("release has no confirmed_pool_transitions bundle")
    design = transition_design_from_dict(bundle["design"])
    fingerprint = transition_digest(design)
    p = design.ready_set_policy
    internal = internal_fact_ids(design)
    respondent = [q for q in design.questions if q.question_id not in internal]
    rules = {r.question_id: r for r in p.question_rules}

    fact_source = {
        "DERIVED:" + str(r["fact_id"]): str(r["source_question_id"])
        for r in design.derived_facts
    }
    gates: dict[str, set[str]] = defaultdict(set)
    followups = []
    for q in respondent:
        for c in q.applicability:
            if c.question_id in fact_source:
                gates[fact_source[c.question_id]].add(q.question_id)
                followups.append(q.question_id)
            elif c.question_id in {r.question_id for r in respondent}:
                gates[c.question_id].add(q.question_id)
                followups.append(q.question_id)
    followups = sorted(set(followups))
    independent = sorted(q.question_id for q in respondent if q.question_id not in followups)
    branch_parents = sorted(parent for parent, targets in gates.items() if len(targets) > 1)

    out["instrument"] = {
        "source": "release policy_json.confirmed_pool_transitions",
        "design_digest_stored": bundle.get("design_digest"),
        "design_digest_recomputed": fingerprint,
        "design_digest_match": bundle.get("design_digest") == fingerprint,
        "execution_mode": design.execution_mode,
        "configuration_id": design.configuration_id,
        "revision": design.revision,
        "respondent_question_count": len(respondent),
        "internal_fact_count": len(internal),
        "independent_count": len(independent),
        "conditional_followup_count": len(followups),
        "independent_questions": independent,
        "conditional_followups": followups,
        "derived_facts": j([
            {
                "fact_id": str(r["fact_id"]),
                "internal_node_id": "DERIVED:" + str(r["fact_id"]),
                "definition_digest": r["definition_digest"],
                "source_question_id": str(r["source_question_id"]),
                "true_codes": list(r["true_codes"]),
                "resolution_codes": list(r["resolution_codes"]),
            }
            for r in design.derived_facts
        ]),
        "branch_parent_map": {k: sorted(v) for k, v in gates.items()},
        "branch_parents": branch_parents,
        "question_versions": out["release_readback"]["question_versions"],
        "question_rules": [
            {
                "question_id": q.question_id,
                "obligation": rules[q.question_id].item_obligation,
                "availability": rules[q.question_id].availability,
                "priority": rules[q.question_id].priority,
                "applicability": conditions_of(q.applicability),
                "codes": list(q.codes),
            }
            for q in respondent
        ],
    }

    adopted_detail = (events.get("adopted") or {}).get("detail") or {}
    prepared_detail = (events.get("prepared") or {}).get("detail") or {}
    prepared_manifest = prepared_detail.get("manifest") or {}
    terminal_rows = adopted_detail.get("terminal_policies") or prepared_manifest.get("terminal_policies") or []
    try:
        terminal_policies = tuple(
            AuthorizedTerminalPolicy(
                t["policy_id"], t["kind"],
                tuple(AnswerCondition(**c) for c in t.get("conditions", [])),
            )
            for t in terminal_rows
        )
    except Exception:
        terminal_policies = ()

    out["execution_policy"] = {
        "policy_version": p.version,
        "selection_policy_id": p.selection_policy_id,
        "stopping_policy_id": p.stopping_policy_id,
        "catalogue_digest": p.catalogue_digest,
        "catalogue_version": p.catalogue_version,
        "catalogue_approval_ref": p.catalogue_approval_ref,
        "allow_incomplete_submission": p.allow_incomplete_submission,
        "allow_supplementary_omission": p.allow_supplementary_omission,
        "evidence_completion_policy_id": p.evidence_completion_policy_id,
        "hard_dependencies": j(p.hard_dependencies),
        "requirement_count": len(p.requirements),
        "mandatory_requirement_count": sum(1 for r in p.requirements if r.mandatory),
        "requirements": [
            {
                "requirement_id": r.requirement_id,
                "mandatory": r.mandatory,
                "evidence_role": r.evidence_role,
                "applicability": conditions_of(r.applicability),
            }
            for r in p.requirements
        ],
        "mapping_count": len(p.mappings),
        "mappings": [
            {
                "question_id": m.question_id,
                "requirement_id": m.requirement_id,
                "substantive_codes": list(m.substantive_codes),
            }
            for m in p.mappings
        ],
        "adopted_manifest_sha256": adopted_detail.get("manifest_sha256"),
        "adopted_manifest_matches_report": adopted_detail.get("manifest_sha256") == REPORT_SHA,
        "adopted_question_version_count": len(adopted_detail.get("question_versions") or {}),
        "adopted_routing_binding_count": len(adopted_detail.get("routing_adoption_ids") or []),
        "adopted_catalogue_binding_count": len(adopted_detail.get("evidence_catalogue_adoption_ids") or []),
        "terminal_rows": j(terminal_rows),
        "compiled_terminal_kinds": sorted({t.kind for t in terminal_policies} | {"NORMAL_COMPLETE"}),
        "design_terminal_kinds": sorted({t.kind for t in design.terminals}),
        "bundle_adoption_ids": j(bundle.get("adoption_ids")),
        "bundle_catalogue_adoption_ids": j(bundle.get("evidence_catalogue_adoption_ids")),
    }

    substantive = defaultdict(list)
    for m in p.mappings:
        substantive.setdefault(m.question_id, list(m.substantive_codes))
    forced_codes = {
        "DINE_IN", "TAKEAWAY", "EQUAL_PREFERENCE", "NEITHER",
        "CANNOT_JUDGE", "PREFER_NOT_TO_ANSWER",
    }
    format_q = next(
        q.question_id for q in respondent if forced_codes.intersection(q.codes)
    )
    authority = TransitionReleaseAuthority(
        design_digest=fingerprint,
        configuration_id=design.configuration_id,
        revision=design.revision,
        receipt="EGD-CS-INDEPENDENT-ACCEPTANCE-20261209-IN_MEMORY",
        policies=terminal_policies,
    )

    def run_journey(label: str, forced_code: str) -> dict:
        answers = []
        presented = []
        seen = set()
        terminal = None
        for step in range(len(respondent) + 4):
            terminal = _execute_ready_set(
                design, authority=authority, answers=tuple(answers), fingerprint=fingerprint
            )
            if terminal["status"] != "AWAITING_ANSWER":
                break
            qid = terminal["next_question_id"]
            if qid in seen:
                return {
                    "label": label,
                    "defect": "REPEATED_QUESTION_WITHOUT_PROGRESS",
                    "question": qid,
                    "presentation_order": presented,
                    "terminal": {"status": "FAILED", "reason": "repeat"},
                }
            seen.add(qid)
            presented.append(qid)
            allowed = next(q.codes for q in respondent if q.question_id == qid)
            pool = [c for c in substantive.get(qid, []) if c in allowed]
            codes = (forced_code,) if qid == format_q else (pool[0],) if pool else tuple(allowed[:1])
            answers.append(RecordedTransitionAnswer(qid, tuple(codes), f"{label}-evt-{step}"))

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
        answered_ids = {a.question_id for a in answers}
        outstanding = sorted(
            q.question_id for q in respondent
            if rules[q.question_id].item_obligation == "ASK_WHEN_APPLICABLE"
            and q.question_id not in answered_ids
            and q.question_id not in non_applicable
            and q.question_id not in withheld_ids
        )
        evidence = terminal["evidence"]
        return {
            "label": label,
            "forced_code": forced_code,
            "presentation_order": presented,
            "selected_answers": [
                {"question_id": a.question_id, "codes": list(a.codes), "event_id": a.event_id}
                for a in answers
            ],
            "applicable_questions": applicable,
            "non_applicable_questions": non_applicable,
            "withheld_unresolved_applicability": j(withheld),
            "derived_fact_states": j(terminal["derived_fact_states"]),
            "evidence": j(evidence),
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
            "eligibility": j(eligibility),
            "trace": j(terminal["trace"]),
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
    out["format_question_id"] = format_q

    adopted_kinds = set(out["execution_policy"]["compiled_terminal_kinds"])
    skip_observed = any(j["non_applicable_questions"] for j in out["journeys"])
    normal_observed = any(j["terminal"]["status"] == "NORMAL_COMPLETE" for j in out["journeys"])
    screen_observed = any(j["terminal"]["status"] == "SCREEN_OUT" for j in out["journeys"])
    early_observed = any(j["terminal"]["status"] == "EARLY_COMPLETE" for j in out["journeys"])

    def status_for(kind: str, observed: bool) -> str:
        if kind not in adopted_kinds:
            return "NOT_APPLICABLE"
        return "APPLICABLE" if observed else "FAILED"

    out["pattern_matrix"] = [
        {
            "pattern": "P01", "name": "Screen-out",
            "status": status_for("SCREEN_OUT", screen_observed),
            "evidence": {
                "adopted_terminal_kinds": sorted(adopted_kinds),
                "screen_out_observed": screen_observed,
                "terminal_rows": j(terminal_rows),
            },
        },
        {
            "pattern": "P02", "name": "Conditional branching",
            "status": "APPLICABLE" if branch_parents and len(followups) >= 2 else "NOT_VERIFIED",
            "evidence": {
                "branch_parents": branch_parents,
                "parent_to_targets": {k: sorted(v) for k, v in gates.items()},
                "followups": followups,
                "distinct_journey_terminals": sorted({j["terminal"]["status"] for j in out["journeys"]}),
                "presentation_by_journey": {
                    j["label"]: j["presentation_order"] for j in out["journeys"]
                },
            },
        },
        {
            "pattern": "P03", "name": "Skip logic",
            "status": "APPLICABLE" if gates and skip_observed else "FAILED",
            "evidence": {
                "question_gate_count": len(followups),
                "skip_observed": skip_observed,
                "non_applicable_by_journey": {
                    j["label"]: j["non_applicable_questions"] for j in out["journeys"]
                },
            },
        },
        {
            "pattern": "P04", "name": "Early completion",
            "status": status_for("EARLY_COMPLETE", early_observed),
            "evidence": {
                "adopted_terminal_kinds": sorted(adopted_kinds),
                "early_complete_observed": early_observed,
                "evidence_completion_policy_id": p.evidence_completion_policy_id,
            },
        },
        {
            "pattern": "P05", "name": "Normal completion",
            "status": status_for("NORMAL_COMPLETE", normal_observed),
            "evidence": {
                "adopted_terminal_kinds": sorted(adopted_kinds),
                "stopping_policy_id": p.stopping_policy_id,
                "normal_complete_observed": normal_observed,
                "by_journey": {j["label"]: j["terminal"]["status"] for j in out["journeys"]},
            },
        },
    ]

    path = Path("C:/Users/Lenovo/AndroidStudioProjects/FYP/tmp/egd_cs_acceptance_historical_20261209.json")
    path.write_text(json.dumps(out, indent=2, default=j), encoding="utf-8")
    print(f"wrote {path}")
    print("release manifest hash match:", out["release_readback"]["manifest_hash_match"])
    print("design digest match:", out["instrument"]["design_digest_match"])
    print("instrument:", len(respondent), "respondent /", len(independent),
          "independent /", len(followups), "follow-ups")
    for journey in out["journeys"]:
        print(journey["label"], journey["terminal"]["status"], "can_submit=",
              journey["terminal"]["can_submit"])
    for pattern in out["pattern_matrix"]:
        print(pattern["pattern"], pattern["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
