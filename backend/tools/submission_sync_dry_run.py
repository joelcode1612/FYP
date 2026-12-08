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
# Owner-directed portability pin: the audited manifest classified this as
# dev-only before the clean submission was known to lack it. It is required to
# reproduce Flutter 3.44.6 and contains no secrets.
FORCE_INCLUDE = {".fvmrc", ".nvmrc"}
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
    sub_paths = set(git_paths(submission))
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
        if classification in EXCLUDE_CLASSES:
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
        if rel in sub_paths:
            sub_hash = normalized_hash(submission / rel)
            if classification in KEEP_CLASSES:
                action, reason = "KEEP_SUBMISSION_VARIANT", "submission-specific or intentional variant"
            elif classification in REBUILD_CLASSES:
                action, reason = "REBUILD", "compiled/generated output; rebuild from source"
            elif dev_hash == sub_hash:
                action, reason = "KEEP", "content identical"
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
            if classification in INCLUDE_CLASSES or rel in FORCE_INCLUDE:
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

    for rel in sorted(sub_paths - dev_present):
        classification = manifest.get(rel, {}).get("classification", "")
        rules = path_guard_findings(rel)
        if rules:
            action, reason = "REMOVE_SECRET", "secret/exclusion rule: " + ",".join(rules)
        elif classification == "DEV_DELETION_PENDING_APPROVAL":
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
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", default=".")
    parser.add_argument("--submission", required=True)
    parser.add_argument("--manifest", default="deliverables/gstack/SUBMISSION_SOURCE_FILE_MANIFEST.csv")
    parser.add_argument("--out", default="deliverables/gstack/submission_dry_run_20261209")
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

    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
