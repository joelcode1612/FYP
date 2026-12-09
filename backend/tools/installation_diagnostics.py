"""Non-destructive installation diagnostics for the backend half of SiteWise.

This module is the backend side of ``verify-installation.ps1``. It is read-only
with one exception: the ``database`` command opens a PostgreSQL connection, and
it runs only when the caller asks for it explicitly. Everything else inspects
files, imports modules and instantiates configuration without touching a
database, a network provider or a paid API.

Design rules
  * Never print a configuration value. Credentials, connection strings, keys
    and personal paths are redacted before any message leaves this module.
  * Never import a module that is not part of the shipped backend.
  * Report a fact, the requirement and the corrective action for every check;
    a missing optional resource must not be reported as a failure.

Usage
    python backend/tools/installation_diagnostics.py backend
    python backend/tools/installation_diagnostics.py backend --json report.json
    python backend/tools/installation_diagnostics.py database --database

Exit codes
    0  no required check failed
    1  at least one required check failed
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"
SRC_ROOT = BACKEND_ROOT / "src"

#: Modules a clean installation must be able to import. Each one is imported by
#: the application at runtime; a failure here is a packaging defect, not a
#: configuration problem.
REQUIRED_MODULES = (
    "sitewise",
    "sitewise.core.config",
    "sitewise.project1.prompts",
    "sitewise.project1.research_artifacts",
    "sitewise.ml.model_loader",
    "sitewise.ml.shap_explainer",
    "sitewise.project1.routing_design_engine",
    "sitewise.services.confirmed_routing_policy",
    "sitewise.api.v1",
)

#: Runtime files whose absence breaks a shipped feature. Paths are relative to
#: the repository root. See deliverables/gstack/RUNTIME_ASSET_MANIFEST.csv.
REQUIRED_ASSETS = (
    "backend/src/sitewise/ml/Expanded64_v2.joblib",
    "backend/src/sitewise/ml/recommender_v3.joblib",
    "backend/src/sitewise/ml/sitewise_pu_47_experimental_features.json",
    "backend/src/sitewise/ml/frozen_pu_shap_background.json",
    "backend/src/sitewise/ml/expanded64_feature_definitions.py",
    "backend/src/sitewise/ml/pu_model_compat.py",
    "backend/src/sitewise/modules/decision_engine/domain/restored_v3_engine.cjs",
    "backend/src/sitewise/modules/decision_engine/domain/restored_v3_stage2_engine.cjs",
    "backend/src/sitewise/modules/decision_engine/domain/restored_v3_definition.json",
    "backend/src/sitewise/project1/research_artifacts.json",
    "backend/src/sitewise/project1/prompts.py",
    "backend/src/sitewise/instruments/m2v1_20261114/definition.json",
    "backend/src/sitewise/instruments/m2v2_20261122/definition.json",
)

#: Tables the application expects after the documented baseline is applied.
CORE_TABLES = ("users", "assessment", "address")

REDACTION_RULES = (
    # Connection strings, with or without a password.
    (re.compile(r"postgres(?:ql)?://[^\s\"']+", re.IGNORECASE), "postgresql://<redacted>"),
    # Supabase secret keys and generic bearer material.
    (re.compile(r"sb_secret_[A-Za-z0-9_-]+"), "sb_secret_<redacted>"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"), "<jwt-redacted>"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "<google-key-redacted>"),
    # Windows user profile paths, which identify the authoring machine.
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+"), "<user-profile>"),
)


def redact(text: object) -> str:
    """Return ``text`` with credentials and personal paths removed."""
    value = "" if text is None else str(text)
    for pattern, replacement in REDACTION_RULES:
        value = pattern.sub(replacement, value)
    return value


class Report:
    """Ordered collection of check results with a stable JSON shape."""

    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(
        self,
        category: str,
        name: str,
        requirement: str,
        status: str,
        detected: str = "",
        expected: str = "",
        action: str = "",
    ) -> None:
        self.checks.append(
            {
                "category": category,
                "name": name,
                "requirement": requirement,
                "status": status,
                "detected": redact(detected),
                "expected": redact(expected),
                "action": redact(action),
            }
        )

    @property
    def failures(self) -> list[dict]:
        return [c for c in self.checks if c["status"] == "FAIL"]

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for check in self.checks:
            counts[check["status"]] = counts.get(check["status"], 0) + 1
        return {
            "checks": len(self.checks),
            "counts": dict(sorted(counts.items())),
            "required_failures": len(self.failures),
            "exit_code": 1 if self.failures else 0,
        }

    def emit_text(self) -> None:
        width = max((len(c["name"]) for c in self.checks), default=0)
        current = None
        for check in self.checks:
            if check["category"] != current:
                current = check["category"]
                print(f"\n{current}")
            print(f"  [{check['status']:<9}] {check['name']:<{width}}  {check['detected']}")
            if check["status"] in {"FAIL", "WARNING", "PENDING"} and check["action"]:
                print(f"              -> {check['action']}")
        summary = self.summary()
        print("\nSummary")
        for status, count in summary["counts"].items():
            print(f"  {status:<10} {count}")
        print(f"  {'checks':<10} {summary['checks']}")


def _ensure_import_path() -> None:
    """Make the in-repository package importable without a PYTHONPATH export."""
    path = str(SRC_ROOT)
    if path not in sys.path:
        sys.path.insert(0, path)


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


# ---------------------------------------------------------------------------
# Backend checks
# ---------------------------------------------------------------------------
def check_python(report: Report) -> None:
    version = ".".join(str(part) for part in sys.version_info[:3])
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    report.add(
        "Backend",
        "Python version",
        "REQUIRED",
        "PASS" if sys.version_info[:2] >= (3, 11) else "FAIL",
        f"{version}",
        ">= 3.11 (backend/pyproject.toml requires-python)",
        "" if sys.version_info[:2] >= (3, 11) else "Install Python 3.11 or newer.",
    )
    report.add(
        "Backend",
        "Virtual environment",
        "REQUIRED",
        "PASS" if in_venv else "WARNING",
        f"prefix={_relative(Path(sys.prefix))}" if in_venv else f"system interpreter ({_relative(Path(sys.prefix))})",
        "backend/.venv",
        "" if in_venv else "Run install-sitewise.ps1, or use backend/.venv/Scripts/python.exe.",
    )


def check_imports(report: Report) -> None:
    _ensure_import_path()
    broken: list[str] = []
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 - the class and message are the evidence
            broken.append(f"{name}: {type(exc).__name__}")
    if broken:
        report.add(
            "Backend",
            "Application modules import",
            "REQUIRED",
            "FAIL",
            f"{len(broken)} of {len(REQUIRED_MODULES)} failed: " + "; ".join(broken),
            "every runtime module imports",
            "Reinstall the backend package: .venv/Scripts/python -m pip install -e backend",
        )
    else:
        report.add(
            "Backend",
            "Application modules import",
            "REQUIRED",
            "PASS",
            f"{len(REQUIRED_MODULES)} modules",
            "every runtime module imports",
        )


def check_dependency_consistency(report: Report) -> None:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "check"],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        report.add(
            "Backend",
            "Dependency consistency",
            "REQUIRED",
            "NOT_TESTED",
            f"pip check could not run: {type(exc).__name__}",
            "pip check reports no broken requirements",
            "Run .venv/Scripts/python -m pip check manually.",
        )
        return
    if result.returncode == 0:
        report.add(
            "Backend",
            "Dependency consistency",
            "REQUIRED",
            "PASS",
            "pip check: no broken requirements",
            "pip check exits 0",
        )
    else:
        detail = (result.stdout or "").strip().splitlines()
        first = detail[0] if detail else f"exit {result.returncode}"
        report.add(
            "Backend",
            "Dependency consistency",
            "REQUIRED",
            "FAIL",
            f"pip check: {first}",
            "pip check exits 0",
            "Re-run the installer to repair the environment; do not hand-edit installed versions.",
        )


def check_settings(report: Report) -> None:
    _ensure_import_path()
    try:
        from sitewise.core.config import Settings
    except Exception as exc:  # noqa: BLE001
        report.add(
            "Backend",
            "Configuration initialises",
            "REQUIRED",
            "FAIL",
            f"cannot import Settings: {type(exc).__name__}",
            "sitewise.core.config.Settings imports",
            "Reinstall the backend package.",
        )
        return

    env_file = BACKEND_ROOT / ".env"
    report.add(
        "Backend",
        "backend/.env present",
        "REQUIRED",
        "PASS" if env_file.is_file() else "FAIL",
        "present" if env_file.is_file() else "missing",
        "backend/.env copied from backend/.env.example",
        "" if env_file.is_file() else "Copy backend/.env.example to backend/.env and fill the required values.",
    )

    try:
        settings = Settings()
    except Exception as exc:  # noqa: BLE001 - the class name is the diagnostic
        report.add(
            "Backend",
            "Configuration initialises",
            "REQUIRED",
            "FAIL",
            f"{type(exc).__name__}",
            "Settings() constructs from backend/.env",
            "Read the field named in the error and set it in backend/.env, then re-run verification.",
        )
        return

    report.add(
        "Backend",
        "Configuration initialises",
        "REQUIRED",
        "PASS",
        "Settings() constructed",
        "Settings() constructs from backend/.env",
    )
    report.add(
        "Backend",
        "Database URL declared",
        "REQUIRED",
        "PASS" if str(getattr(settings, "database_url", "")).strip() else "FAIL",
        "declared" if str(getattr(settings, "database_url", "")).strip() else "empty",
        "DATABASE_URL set (value never printed)",
        "" if str(getattr(settings, "database_url", "")).strip() else "Set DATABASE_URL in backend/.env.",
    )
    secret = str(getattr(settings, "secret_key", "")).strip()
    report.add(
        "Backend",
        "Evidence signing key",
        "REQUIRED",
        "PASS" if secret else "FAIL",
        "declared" if secret else "empty",
        "SECRET_KEY set; there is no source-committed fallback",
        "" if secret else "Set a private random SECRET_KEY; signed address confirmation stays disabled without it.",
    )
    supabase_url = str(getattr(settings, "supabase_url", "")).strip()
    publishable = str(getattr(settings, "supabase_publishable_key", "")).strip()
    report.add(
        "Backend",
        "Supabase authentication configuration",
        "REQUIRED",
        "PASS" if supabase_url and publishable else "FAIL",
        f"url={'set' if supabase_url else 'empty'}, publishable_key={'set' if publishable else 'empty'}",
        "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY set",
        "" if (supabase_url and publishable) else "Set both values from the Supabase project settings.",
    )


def check_manifest(report: Report) -> None:
    _ensure_import_path()
    try:
        from sitewise.project1.research_artifacts import validate_manifest
    except Exception as exc:  # noqa: BLE001
        report.add(
            "Backend",
            "Research artifact manifest",
            "REQUIRED",
            "FAIL",
            f"cannot import validator: {type(exc).__name__}",
            "research_artifacts.validate_manifest importable",
            "Reinstall the backend package.",
        )
        return
    try:
        manifest = validate_manifest()
    except Exception as exc:  # noqa: BLE001
        report.add(
            "Backend",
            "Research artifact manifest",
            "REQUIRED",
            "FAIL",
            f"{type(exc).__name__}: {exc}",
            "every pinned artifact matches its recorded digest",
            "Restore the pinned file from version control; do not regenerate hashes to force a pass.",
        )
        return
    count = len(manifest.get("artifacts", {}))
    report.add(
        "Backend",
        "Research artifact manifest",
        "REQUIRED",
        "PASS",
        f"MANIFEST_OK {count}",
        "every pinned artifact matches its recorded digest",
    )


def check_assets(report: Report) -> None:
    missing = [rel for rel in REQUIRED_ASSETS if not (REPO_ROOT / rel).is_file()]
    if missing:
        report.add(
            "Backend",
            "Runtime assets present",
            "REQUIRED",
            "FAIL",
            f"{len(missing)} missing: " + ", ".join(missing[:5]),
            f"{len(REQUIRED_ASSETS)} required files",
            "Restore the listed files from version control.",
        )
        return
    report.add(
        "Backend",
        "Runtime assets present",
        "REQUIRED",
        "PASS",
        f"{len(REQUIRED_ASSETS)} files",
        f"{len(REQUIRED_ASSETS)} required files",
    )

    registry_path = REPO_ROOT / "MODEL_REGISTRY.json"
    if not registry_path.is_file():
        report.add(
            "Backend",
            "Model artifact digests",
            "OPTIONAL",
            "SKIPPED",
            "MODEL_REGISTRY.json not present in this tree",
            "artifact_sha256 matches the registry",
            "",
        )
        return
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report.add(
            "Backend",
            "Model artifact digests",
            "OPTIONAL",
            "WARNING",
            "MODEL_REGISTRY.json is not valid JSON",
            "artifact_sha256 matches the registry",
            "Restore MODEL_REGISTRY.json; it is provenance, not runtime input.",
        )
        return

    mismatched: list[str] = []
    compared = 0
    for model in registry.get("models", []):
        rel = model.get("artifact_path")
        expected = model.get("artifact_sha256")
        if not rel or not expected:
            continue
        target = REPO_ROOT / rel
        if not target.is_file():
            continue
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        compared += 1
        if digest != expected:
            mismatched.append(Path(rel).name)
    if mismatched:
        report.add(
            "Backend",
            "Model artifact digests",
            "REQUIRED",
            "FAIL",
            "digest mismatch: " + ", ".join(mismatched),
            "artifact_sha256 matches MODEL_REGISTRY.json",
            "Restore the original artifact; do not substitute a retrained model.",
        )
    else:
        report.add(
            "Backend",
            "Model artifact digests",
            "REQUIRED",
            "PASS" if compared else "SKIPPED",
            f"{compared} artifact(s) hashed" if compared else "no registry artifact found in this tree",
            "artifact_sha256 matches MODEL_REGISTRY.json",
        )


def check_geospatial(report: Report) -> None:
    _ensure_import_path()
    optional_modules = {
        "rasterio": "age-band and population raster features",
        "geopandas": "geospatial feature refresh",
        "shapely": "geometry validation",
        "pyproj": "coordinate transformation",
        "duckdb": "bounded open-data ingestion",
    }
    missing: list[str] = []
    for name in optional_modules:
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001
            missing.append(name)
    if missing:
        report.add(
            "Backend",
            "Geospatial runtime libraries",
            "REQUIRED",
            "FAIL",
            f"missing: {', '.join(missing)}",
            "declared in backend/pyproject.toml",
            "Re-run the installer; these are declared runtime dependencies.",
        )
    else:
        report.add(
            "Backend",
            "Geospatial runtime libraries",
            "REQUIRED",
            "PASS",
            f"{len(optional_modules)} libraries",
            "declared in backend/pyproject.toml",
        )

    external = {
        "SITEWISE_PU_GAP_DATA_ROOT": "PU gap-recovery dataset",
        "SITEWISE_POPULATION_RASTER": "population GeoTIFF fallback",
        "SITEWISE_AGE_RASTER_DIR": "WorldPop age-sex rasters",
    }
    configured = [name for name in external if os.environ.get(name, "").strip()]
    report.add(
        "Backend",
        "Optional external datasets",
        "OPTIONAL",
        "PASS" if configured else "SKIPPED",
        f"{len(configured)} of {len(external)} configured: {', '.join(configured) if configured else 'none'}",
        "unset is supported; affected features report 'unavailable'",
        "" if configured else "Set these only if the corresponding datasets are provisioned (see backend/.env.example).",
    )


# ---------------------------------------------------------------------------
# External service configuration (presence only, never a live call)
# ---------------------------------------------------------------------------
def check_external_services(report: Report) -> None:
    """Report whether each optional integration is configured.

    Presence of a value is reported; the value itself never is, and no provider
    endpoint is contacted. A configured value therefore means "credentials
    supplied", not "provider reachable".
    """
    _ensure_import_path()
    try:
        from sitewise.core.config import Settings

        settings = Settings()
    except Exception:  # noqa: BLE001 - already reported by check_settings
        report.add(
            "External services",
            "Integration configuration",
            "OPTIONAL",
            "SKIPPED",
            "configuration could not be constructed",
            "presence of optional integration settings",
            "Resolve the configuration failure reported above first.",
        )
        return

    integrations = (
        ("google_maps_api_key", "Google Maps Platform", "address preview, geocoding and static maps"),
        ("tokenharbor_api_key", "Cloud LLM provider (TokenHarbor)", "question generation and adaptive design dispatch"),
    )
    for attribute, label, purpose in integrations:
        raw = getattr(settings, attribute, "")
        value = raw.get_secret_value() if hasattr(raw, "get_secret_value") else str(raw or "")
        configured = bool(value.strip())
        report.add(
            "External services",
            label,
            "OPTIONAL",
            "PASS" if configured else "SKIPPED",
            "configured (value not shown)" if configured else "not configured",
            f"optional; enables {purpose}",
            "" if configured else f"Set {attribute.upper()} in backend/.env only in an environment authorised to use {label}.",
        )

    report.add(
        "External services",
        "Provider connectivity",
        "OPTIONAL",
        "NOT_TESTED",
        "no provider endpoint is contacted by default verification",
        "reachability is confirmed only by an authorised live call",
        "Exercise the feature in the running application to confirm connectivity.",
    )


# ---------------------------------------------------------------------------
# Database checks (explicit opt-in only)
# ---------------------------------------------------------------------------
def check_database(report: Report) -> None:
    _ensure_import_path()
    try:
        from sitewise.core.config import Settings
    except Exception as exc:  # noqa: BLE001
        report.add("Database", "Configuration available", "REQUIRED", "FAIL", type(exc).__name__, "Settings importable", "Reinstall the backend package.")
        return

    try:
        settings = Settings()
        dsn = str(settings.database_url).strip()
    except Exception as exc:  # noqa: BLE001
        report.add("Database", "Configuration available", "REQUIRED", "FAIL", type(exc).__name__, "Settings() constructs", "Complete backend/.env first.")
        return
    if not dsn:
        report.add("Database", "Configuration available", "REQUIRED", "FAIL", "DATABASE_URL empty", "DATABASE_URL set", "Set DATABASE_URL in backend/.env.")
        return

    try:
        import psycopg2
    except Exception:  # noqa: BLE001
        report.add("Database", "PostgreSQL driver", "REQUIRED", "FAIL", "psycopg2 not importable", "psycopg2-binary installed", "Re-run the installer.")
        return

    try:
        connection = psycopg2.connect(dsn, connect_timeout=5)
    except Exception as exc:  # noqa: BLE001 - SQLSTATE/class only, never the DSN
        state = getattr(exc, "pgcode", None) or ""
        report.add(
            "Database",
            "Connection",
            "REQUIRED",
            "FAIL",
            f"{type(exc).__name__}{(' state=' + state) if state else ''}",
            "a connection to the configured PostgreSQL server",
            "Confirm the server is running, the role and password are correct, and pg_hba.conf permits this host.",
        )
        return

    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("select current_database(), current_user, current_setting('server_version')")
            database, role, server_version = cursor.fetchone()
            report.add("Database", "Connection", "REQUIRED", "PASS", f"server {server_version}", "a connection to the configured PostgreSQL server")
            report.add("Database", "Identity", "REQUIRED", "PASS", f"database={database}, role={role}", "the database named by DATABASE_URL")

            cursor.execute("select extname from pg_extension")
            installed = {row[0] for row in cursor.fetchall()}
            for extension, label in (("postgis", "PostGIS"), ("pgrouting", "pgRouting")):
                report.add(
                    "Database",
                    f"{label} extension",
                    "REQUIRED",
                    "PASS" if extension in installed else "FAIL",
                    "installed" if extension in installed else "missing",
                    f"CREATE EXTENSION {extension}",
                    "" if extension in installed else "Apply backend/baseline/00_extensions.sql to the database.",
                )

            cursor.execute("select count(*) from information_schema.tables where table_schema = 'public'")
            table_count = cursor.fetchone()[0]
            cursor.execute(
                "select count(*) from information_schema.tables "
                "where table_schema = 'public' and table_name = any(%s)",
                (list(CORE_TABLES),),
            )
            present = cursor.fetchone()[0]
            report.add(
                "Database",
                "Baseline schema",
                "REQUIRED",
                "PASS" if present == len(CORE_TABLES) else "FAIL",
                f"{present} of {len(CORE_TABLES)} core tables present ({table_count} public tables)",
                "the documented baseline has been applied",
                "" if present == len(CORE_TABLES) else "Apply backend/baseline/*.sql in filename order to an empty database (see docs/DATABASE_SETUP.md).",
            )
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Non-destructive SiteWise installation diagnostics.")
    parser.add_argument("command", choices=("backend", "database"), help="check group to run")
    parser.add_argument("--json", dest="json_path", default="", help="write the machine-readable report here")
    parser.add_argument(
        "--database",
        action="store_true",
        help="confirm that a live database connection may be attempted (required by the database command)",
    )
    args = parser.parse_args(argv)

    report = Report()
    if args.command == "backend":
        check_python(report)
        check_imports(report)
        check_dependency_consistency(report)
        check_settings(report)
        check_manifest(report)
        check_assets(report)
        check_geospatial(report)
        check_external_services(report)
    else:
        if not args.database:
            print("The database command requires --database: connection attempts are opt-in.", file=sys.stderr)
            return 2
        check_database(report)

    report.emit_text()
    summary = report.summary()

    if args.json_path:
        payload = {"command": args.command, "summary": summary, "checks": report.checks}
        target = Path(args.json_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"\nReport written: {args.json_path}")

    return summary["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
