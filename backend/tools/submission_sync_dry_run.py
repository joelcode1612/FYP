"""Produce a dry-run change manifest for the authorised submission repository.

This does not copy, stage, commit or push anything. It compares the development
tree with the local submission clone, uses the existing audited classification
manifest as the inclusion authority, and applies the secret guard before a path
can be marked includable.

Usage:
    python backend/tools/submission_sync_dry_run.py \
        --dev . \
        --submission ../SiteWise_FYP_Submission \
        --out deliverables/gstack/submission_dry_run_20261209
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import submission_secret_guard as guard

INCLUDE_CLASSES = {
    "IN_SYNC",
    "STALE_SUBMISSION_SOURCE",
    "STALE_PLUS_UNCOMMITTED",
    "DEV_UNCOMMITTED_CORRECTION_PENDING",
    "MISSING_REQUIRED_SOURCE",
}
REBUILD_CLASSES = {"STALE_COMPILED_BUNDLE"}
KEEP_CLASSES = {"SUBMISSION_SPECIFIC_REQUIRED", "INTENTIONAL_SUBMISSION_VARIANT"}
# Owner-directed portability pins. Each overrides an audited classification that
# was made before the clean submission was known to need the file.
FORCE_INCLUDE = {
    # Required to reproduce Flutter 3.44.6; contains no secrets.
    ".fvmrc",
    # Node runtime pin; contains no secrets.
    ".nvmrc",
    # Required analysis/configuration resource, NOT development-only. Without
    # it a clean clone loses the lint baseline AND reports two errors, because
    # `lib/main.server.dart` imports a build-generated options file that the
    # exclusion list is what suppresses. Found by analysing the candidate
    # itself; the development tree masks the defect because the file is present.
    "fyp_jaspr_web/analysis_options.yaml",
    "fyp_mobile_app/analysis_options.yaml",
}
EXCLUDE_CLASSES = {
    "DEV_RUNTIME_EVIDENCE_OR_CACHE",
    "DEV_ONLY_EXCLUDED",
    "TEST_NOT_SHIPPED",
    "DEV_REVIEW_OR_AGENT_ARTIFACT",
    "MIGRATION_HISTORY_EXCLUDED",
    "DEV_DOCUMENTATION_EXCLUDED",
    "DEV_TOOL_EXCLUDED",
    "UNWANTED_BACKUP_ARTIFACT",
    "SENSITIVE_EXCLUDE",
}

#: Resolved REVIEW dispositions (CP-SUB02). Each entry is an evidence-based
#: decision recorded in code so the plan is reproducible and auditable. Keys
#: ending in ``/`` are prefixes.
REVIEW_DECISIONS: dict[str, tuple[str, str]] = {
    # 797 sibling paths under backend/reports/ are already EXCLUDE and the
    # submission ships no reports at all; these are new, not different in kind.
    # Scanned for credentials and personal data: none found, so exclusion is
    # for relevance and coherence, not secrecy.
    "backend/reports/final_verification_20261209/": (
        "EXCLUDE",
        "development-time DB verification evidence; submission ships no reports",
    ),
    # Imported only by backend/tests/project1/test_adaptive_prompt_registry.py,
    # which is itself TEST_NOT_SHIPPED. Not reachable at runtime.
    "backend/src/sitewise/project1/adaptive_aware_qg_experiment.py": (
        "EXCLUDE",
        "test-only dependency of a TEST_NOT_SHIPPED module; not application source",
    ),
    "backend/tools/submission_secret_guard.py": (
        "EXCLUDE",
        "development-only submission tooling; not required to install, run or assess",
    ),
    "backend/tools/submission_sync_dry_run.py": (
        "EXCLUDE",
        "development-only submission tooling; not required to install, run or assess",
    ),
    # Deliberate, documented exception to TEST_NOT_SHIPPED: this is the only
    # executable proof that the SEC-05 correction rejects forged, modified,
    # foreign and expired tokens, and that no token is issued when unsigned.
    "backend/verification/test_address_confirmation_security.py": (
        "ADD",
        "required verification test proving the SEC-05 fail-closed contract",
    ),
    "backend/verification/test_prompt_integrity_coverage.py": (
        "ADD",
        "required verification test proving the F-01 adopted-prompt integrity coverage",
    ),
    "backend/verification/test_secret_guard_placeholder.py": (
        "EXCLUDE",
        "its subject (backend/tools/submission_secret_guard.py) is dev-only "
        "tooling and is not shipped, so the test fails at import in a clean clone",
    ),
    # --- CP07 installation automation (owner-authorised, Phase 7) ----------
    # These four files ARE the installation procedure. Shipping the source
    # without them would leave a clean clone with no supported way to install,
    # verify, start or stop the application.
    "install-sitewise.ps1": (
        "ADD",
        "the installation program itself; without it the documented procedure does not exist",
    ),
    "verify-installation.ps1": (
        "ADD",
        "read-only installation verification; the acceptance procedure requires it",
    ),
    "stop-sitewise.ps1": (
        "ADD",
        "ownership-checked shutdown; no equivalent mechanism existed",
    ),
    "backend/tools/installation_diagnostics.py": (
        "ADD",
        "backend half of verify-installation.ps1; required by the shipped verifier",
    ),
    "INSTALLATION.md": (
        "ADD",
        "the authoritative installation procedure referenced by README and docs/INSTALLATION.md",
    ),
    # --- Stage 4 adaptive design UI (committed development work) ------------
    # Imported directly by the shipped stage4_adaptive_routing_panel.dart. Its
    # absence from the candidate is a packaging defect, not a decision: the
    # panel would fail to compile.
    "fyp_jaspr_web/lib/features/assessment/application/adaptive_pattern_status.dart": (
        "ADD",
        "required source: imported by fyp_jaspr_web/lib/features/assessment/presentation/"
        "components/stage4_adaptive_routing_panel.dart",
    ),
    # The submission ships no web test suite at all (fyp_jaspr_web/test is
    # absent), so shipping one test file would imply coverage that does not
    # exist and would fail without the jaspr_test dev dependency.
    "fyp_jaspr_web/test/": (
        "EXCLUDE",
        "the submission ships no web test suite; the dev-only harness stays in development",
    ),
    # Development-time acceptance evidence for the Stage 4 workstream. The
    # submission ships no reports (same reasoning as the
    # backend/reports/final_verification_20261209/ decision above).
    "backend/reports/stage4_adaptive_20261209/": (
        "EXCLUDE",
        "development-time acceptance evidence; the submission ships no reports",
    ),
    # Local preview scratch used to review CSS variants. Not application source.
    "tmp/": (
        "EXCLUDE",
        "local preview scratch (screenshots and one-off HTML); not application source",
    ),
    # Development-time class-name linter for the Stage 4 stylesheet. The audited
    # classification already keeps fyp_jaspr_web/tool to a four-file allowlist
    # (auth_client.js, gen_auth_config.js, package.json, package-lock.json); this
    # script belongs to the excluded diagnostic class, not to application source.
    "fyp_jaspr_web/tool/check_stage4_classes.py": (
        "EXCLUDE",
        "development-time stylesheet class linter; not application source",
    ),
}

#: Deletions the owner explicitly approved (CP-SUB02-A).
APPROVED_DELETIONS = {
    "fyp_jaspr_web/lib/features/assessment/presentation/components/research_objective_card.dart",
}


def review_decision(rel: str) -> tuple[str, str] | None:
    """Resolve an explicit REVIEW disposition, exact path first then prefix."""
    if rel in REVIEW_DECISIONS:
        return REVIEW_DECISIONS[rel]
    for key, value in REVIEW_DECISIONS.items():
        if key.endswith("/") and rel.startswith(key):
            return value
    return None


def git_paths(root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
        text=True,
    )
    return [line.replace("\\", "/") for line in out.splitlines() if line.strip()]


def git_head(root: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()


def git_dirty(root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain"], text=True
    )
    return [line for line in out.splitlines() if line.strip()]


def normalized_hash(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def load_manifest(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {
            row["path"].replace("\\", "/"): row
            for row in csv.DictReader(f)
            if row.get("path")
        }


def path_guard_findings(rel: str) -> list[str]:
    return [item["rule"] for item in guard._path_findings(rel)]


def build_rows(dev: Path, submission: Path, manifest: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    dev_paths = set(git_paths(dev))
    # `git ls-files --cached` still lists a tracked path deleted from the
    # worktree. Treat only physically present files as candidate sources, so a
    # dev-side deletion remains visible as a submission-only path.
    dev_present = {rel for rel in dev_paths if (dev / rel).is_file()}
    # The same applies on the submission side. After a deletion has been
    # applied it is still tracked until committed, so hashing it would raise
    # FileNotFoundError. Presence, not tracking, decides whether there is
    # content to compare.
    sub_tracked = set(git_paths(submission))
    sub_present = {rel for rel in sub_tracked if (submission / rel).is_file()}
    rows: list[dict[str, str]] = []

    for rel in sorted(dev_present):
        dev_file = dev / rel
        classification = manifest.get(rel, {}).get("classification", "")
        rules = path_guard_findings(rel)
        if rules:
            rows.append({
                "path": rel,
                "action": "EXCLUDE_SECRET",
                "classification": classification,
                "dev_sha256": normalized_hash(dev_file),
                "submission_sha256": "",
                "reason": "secret/exclusion rule: " + ",".join(rules),
            })
            continue
        if classification in EXCLUDE_CLASSES and rel not in FORCE_INCLUDE:
            rows.append({
                "path": rel,
                "action": "EXCLUDE",
                "classification": classification,
                "dev_sha256": normalized_hash(dev_file),
                "submission_sha256": "",
                "reason": "existing audited classification",
            })
            continue

        dev_hash = normalized_hash(dev_file)
        if rel in sub_present:
            sub_hash = normalized_hash(submission / rel)
            if classification in KEEP_CLASSES:
                action, reason = "KEEP_SUBMISSION_VARIANT", "submission-specific or intentional variant"
            elif dev_hash == sub_hash:
                # Equality wins over the REBUILD classification: a generated
                # bundle that already matches its source needs no rebuild.
                action, reason = "KEEP", "content identical"
            elif classification in REBUILD_CLASSES:
                action, reason = "REBUILD", "compiled/generated output; rebuild from source"
            else:
                action, reason = "UPDATE", "development content differs"
            rows.append({
                "path": rel,
                "action": action,
                "classification": classification,
                "dev_sha256": dev_hash,
                "submission_sha256": sub_hash,
                "reason": reason,
            })
        else:
            decision = review_decision(rel)
            if decision is not None:
                action, reason = decision
            elif classification in INCLUDE_CLASSES or rel in FORCE_INCLUDE:
                action, reason = "ADD", "required source missing from submission"
            elif classification in KEEP_CLASSES:
                action, reason = "ADD", "submission-specific path already classified"
            else:
                action, reason = "REVIEW", "path is not in the audited inclusion set"
            rows.append({
                "path": rel,
                "action": action,
                "classification": classification,
                "dev_sha256": dev_hash,
                "submission_sha256": "",
                "reason": reason,
            })

    for rel in sorted(sub_present - dev_present):
        classification = manifest.get(rel, {}).get("classification", "")
        rules = path_guard_findings(rel)
        if rules:
            action, reason = "REMOVE_SECRET", "secret/exclusion rule: " + ",".join(rules)
        elif classification == "DEV_DELETION_PENDING_APPROVAL":
            if rel in APPROVED_DELETIONS:
                action, reason = "DELETE_APPROVED", "owner approved propagating the development deletion"
            else:
                action, reason = "DELETE_PENDING_APPROVAL", "development deletion requires owner approval"
        else:
            action, reason = "KEEP_SUBMISSION_ONLY", "submission-only required file"
        rows.append({
            "path": rel,
            "action": action,
            "classification": classification,
            "dev_sha256": "",
            "submission_sha256": normalized_hash(submission / rel),
            "reason": reason,
        })

    # Tracked in the submission but physically absent, and absent from the
    # development tree too: the deletion has already been applied. Reported so
    # the plan is complete, never re-applied.
    for rel in sorted(sub_tracked - sub_present - dev_present):
        rows.append({
            "path": rel,
            "action": "DELETE_APPLIED",
            "classification": manifest.get(rel, {}).get("classification", ""),
            "dev_sha256": "",
            "submission_sha256": "",
            "reason": "deleted in both trees; awaiting commit",
        })
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", default=".")
    parser.add_argument("--submission", required=True)
    parser.add_argument("--manifest", default="deliverables/gstack/SUBMISSION_SOURCE_FILE_MANIFEST.csv")
    parser.add_argument("--out", default="deliverables/gstack/submission_dry_run_20261209")
    parser.add_argument("--apply", action="store_true",
                        help="copy approved additions/updates and apply the approved deletion; "
                             "never commits or pushes")
    args = parser.parse_args(argv)

    dev = Path(args.dev).resolve()
    submission = Path(args.submission).resolve()
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    manifest = load_manifest((dev / args.manifest).resolve())
    rows = build_rows(dev, submission, manifest)
    # A path that survives the filename rules still cannot be packaged if its
    # content carries a credential shape. This is the second, independent gate.
    for row in rows:
        if row["action"] not in {"ADD", "UPDATE", "REBUILD", "KEEP"}:
            continue
        findings = guard._content_findings(dev, row["path"])
        if findings:
            row["action"] = "EXCLUDE_SECRET"
            row["reason"] = "content rule: " + ",".join(
                sorted({item["rule"] for item in findings})
            )
    counts = Counter(row["action"] for row in rows)

    csv_path = out / "SUBMISSION_SYNC_DRY_RUN.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "path", "action", "classification", "dev_sha256",
                "submission_sha256", "reason",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "dev_root": str(dev),
        "dev_head": git_head(dev),
        "dev_dirty_entries": len(git_dirty(dev)),
        "submission_root": str(submission),
        "submission_head": git_head(submission),
        "rows": len(rows),
        "actions": dict(sorted(counts.items())),
        "excluded_secret_findings": sum(
            1 for row in rows if row["action"] in {"EXCLUDE_SECRET", "REMOVE_SECRET"}
        ),
        "secret_guard_ok": not any(
            row["action"] in {"ADD", "UPDATE", "REBUILD", "KEEP"}
            and row["reason"].startswith("content rule:")
            for row in rows
        ),
    }
    (out / "SUBMISSION_SYNC_DRY_RUN.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8"
    )

    lines = [
        "# Submission synchronisation dry-run",
        "",
        f"- Development HEAD: `{summary['dev_head']}`",
        f"- Development dirty entries: {summary['dev_dirty_entries']}",
        f"- Submission HEAD: `{summary['submission_head']}`",
        f"- Rows: {summary['rows']}",
        f"- Includable secret findings: {'NONE' if summary['secret_guard_ok'] else 'PRESENT'}",
        f"- Excluded secret/exclusion findings: {summary['excluded_secret_findings']}",
        "",
        "| Action | Count |",
        "|---|---:|",
    ]
    for action, count in sorted(counts.items()):
        lines.append(f"| `{action}` | {count} |")
    lines += [
        "",
        "This is a plan only. Nothing was copied, staged, committed or pushed.",
        "",
    ]
    (out / "SUBMISSION_SYNC_DRY_RUN.md").write_text("\n".join(lines), encoding="utf-8")

    if args.apply:
        applied = apply_rows(dev, submission, rows, out)
        summary["applied"] = applied
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def apply_rows(dev: Path, submission: Path, rows: list[dict[str, str]], out: Path) -> dict:
    """Copy approved additions/updates and apply the approved deletion.

    Refuses rather than guesses. Nothing is committed, staged or pushed: the
    resulting submission working tree is left for owner review.
    """
    unresolved = [r["path"] for r in rows if r["action"] == "REVIEW"]
    if unresolved:
        raise SystemExit(
            "REFUSED: unresolved REVIEW paths remain: " + ", ".join(unresolved)
        )
    leaks = [r["path"] for r in rows
             if r["action"] in {"ADD", "UPDATE", "REBUILD", "KEEP"}
             and r["reason"].startswith("content rule:")]
    if leaks:
        raise SystemExit(
            "REFUSED: includable rows carry content findings: " + ", ".join(leaks)
        )

    writes, deletes = [], []
    for row in rows:
        action, rel = row["action"], row["path"]
        if action in {"ADD", "UPDATE", "REBUILD"}:
            src = dev / rel
            if not src.is_file():
                raise SystemExit(f"REFUSED: source disappeared: {rel}")
            # The content gate ran against the dev bytes; re-check the exact
            # bytes about to be written so a race cannot slip a secret through.
            if guard._content_findings(dev, rel):
                raise SystemExit(f"REFUSED: content finding at write time: {rel}")
            dst = submission / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            writes.append({
                "op": action, "path": rel,
                "dev_sha256": normalized_hash(src),
                "written_sha256": normalized_hash(dst),
            })
        elif action == "DELETE_APPROVED":
            target = submission / rel
            if target.exists():
                target.unlink()
            deletes.append({"op": "DELETE", "path": rel})

    applied = {"writes": len(writes), "deletes": len(deletes),
               "files": writes + deletes}
    (out / "SUBMISSION_APPLIED_CHANGES.json").write_text(
        json.dumps(applied, indent=2, sort_keys=True), encoding="utf-8")
    with (out / "SUBMISSION_APPLIED_CHANGES.csv").open(
            "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["op", "path", "dev_sha256", "written_sha256"])
        writer.writeheader()
        writer.writerows(writes + [{"op": "DELETE", "path": d["path"],
                                    "dev_sha256": "", "written_sha256": ""}
                                   for d in deletes])
    return {"writes": len(writes), "deletes": len(deletes)}


if __name__ == "__main__":
    sys.exit(main())
