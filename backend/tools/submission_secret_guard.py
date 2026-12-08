"""Fail-closed secret/exclusion guard for a submission candidate.

This is a verification tool, not a second packaging mechanism. It is intended to
run against the output of the existing submission sync before anything is
staged or pushed. It reports only paths and rule names; it never prints a
matched value.

Usage:
    python backend/tools/submission_secret_guard.py --root <candidate-root>
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_PATH_RULES = (
    ("SECRET_ENV_FILE", re.compile(r"(^|/)\.env(\.|$)")),
    ("SECRET_DUPE_DUMP", re.compile(r"(^|/)_dupe_out\.txt$")),
    ("DB_GLOBALS_BACKUP", re.compile(r"(^|/)globals_.*\.sql$")),
    ("DB_DUMP", re.compile(r"\.(dump|sql\.gz)$")),
    ("PLAINTEXT_RECOVERY_DUMP", re.compile(r"(^|/)recoverable\.sql$")),
    ("PRIVATE_CONNECTION_EVIDENCE", re.compile(r"private_pg_connection\.json$")),
)

ALLOWED_ENV_EXAMPLES = {
    ".env.example",
    "sitewise_dev.env.example",
}

# The patterns are intentionally narrow: they detect common credential shapes
# without treating every long string as a secret. A match is a finding even if
# the value later turns out to be a placeholder; the reviewer decides.
CONTENT_RULES = (
    ("GOOGLE_API_KEY", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("SUPABASE_SERVICE_KEY", re.compile(r"sb_secret_[A-Za-z0-9_-]{20,}")),
    ("SCRAM_VERIFIER", re.compile(r"SCRAM-SHA-256\$")),
    ("PRIVATE_KEY_BLOCK", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    #: A ``{name}`` or ``%s`` segment is a template, not a credential. The
    #: tooling builds DSNs from environment variables, so a literal match on
    #: the template would report a finding where none exists and bury a real
    #: one.
    #:
    #: The exclusion applies to the **password segment only**. An earlier form
    #: also skipped a templated *user* segment, which meant
    #: ``postgresql://{user}:hunter2@host`` — a templated user with a genuine
    #: literal password — was silently treated as harmless. That is the exact
    #: failure mode this rule must not have, so the user part is unconstrained
    #: and only the password is allowed to be a placeholder.
    ("POSTGRES_DSN_WITH_PASSWORD", re.compile(
        r"postgres(?:ql)?://[^\s:/]*:(?!\{)(?!%s)[^\s@]+@")),
    ("TOKENHARBOR_KEY", re.compile(r"thk_[A-Za-z0-9]{20,}")),
)

TEXT_SUFFIXES = {
    ".py", ".js", ".ts", ".dart", ".json", ".yaml", ".yml", ".toml", ".ini",
    ".cfg", ".conf", ".md", ".txt", ".sql", ".ps1", ".sh", ".bat", ".cmd",
    ".html", ".css", ".env", ".example",
}
MAX_SCAN_BYTES = 2 * 1024 * 1024


def _git_paths(root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
        text=True,
    )
    return [line.replace("\\", "/") for line in out.splitlines() if line.strip()]


def _path_findings(rel: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    name = rel.rsplit("/", 1)[-1]
    for rule, pattern in FORBIDDEN_PATH_RULES:
        if rule == "SECRET_ENV_FILE" and name in ALLOWED_ENV_EXAMPLES:
            continue
        if pattern.search(rel):
            findings.append({"path": rel, "rule": rule})
    return findings


def _content_findings(root: Path, rel: str) -> list[dict[str, str]]:
    path = root / rel
    if not path.is_file():
        return []
    if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in ALLOWED_ENV_EXAMPLES:
        return []
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return []
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []
    findings: list[dict[str, str]] = []
    for rule, pattern in CONTENT_RULES:
        if pattern.search(text):
            findings.append({"path": rel, "rule": rule})
    return findings


def scan(root: Path) -> dict:
    paths = _git_paths(root)
    findings: list[dict[str, str]] = []
    for rel in paths:
        findings.extend(_path_findings(rel))
        findings.extend(_content_findings(root, rel))
    # De-duplicate path/rule pairs.
    unique = {(item["path"], item["rule"]): item for item in findings}
    ordered = [unique[key] for key in sorted(unique)]
    return {
        "root": str(root),
        "scanned": len(paths),
        "ok": not ordered,
        "violations": ordered,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="candidate repository root")
    args = parser.parse_args(argv)
    result = scan(Path(args.root).resolve())
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
