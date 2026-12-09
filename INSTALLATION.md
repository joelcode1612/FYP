# Installation

SiteWise is a property marketplace with location intelligence, property
verification, recommendation, questionnaire research and report generation. One
FastAPI process serves the compiled Jaspr web client and the REST API on port
**8090**; a Flutter mobile client uses the same API.

This document is the authoritative installation procedure. It describes what
the automated installer does, what it deliberately does not do, and what you
must configure yourself.

```
install-sitewise.ps1  ->  configure backend/.env  ->  database setup (separate)
                      ->  verify-installation.ps1 ->  run-sitewise.ps1
```

---

## 1. Supported operating systems

| Platform | Status |
|---|---|
| Windows 10 / 11 (x64) | Supported. The installer, verifier and launchers are PowerShell scripts. |
| Windows PowerShell 5.1 | Supported (no PowerShell 7 requirement). |
| PowerShell 7.3+ | Supported. |
| macOS / Linux | Not supported by the `.ps1` automation. The manual commands in `docs/INSTALLATION.md` are the only path and are untested on those platforms. |

Paths containing spaces are supported throughout. Nothing depends on a fixed
installation directory: every path is derived from the script location.

---

## 2. Prerequisites

### Required for the web profile

| Software | Version | Why it is required |
|---|---|---|
| Python | 3.11 or newer (verified with 3.13) | Backend runtime. `backend/pyproject.toml` declares `requires-python = ">=3.11"`. |
| Node.js | 20 or newer (`.nvmrc` pins 22) | Generates the public auth configuration and the mobile runtime configuration; the launcher runs both generators. |
| Dart SDK | 3.12 or newer | Resolves and builds the Jaspr web client. The Dart SDK bundled with Flutter also satisfies this. |
| Git | any recent version | Only needed to clone the repository or report its revision. |

### Additional for the mobile profile

| Software | Version | Why it is required |
|---|---|---|
| Flutter SDK | 3.44.6 (`.fvmrc`) | Resolves the pub workspace and builds the Android app. |
| Android SDK + platform-tools | current stable | Builds and runs the Android app; `adb` is required for device connectivity. |
| An emulator or a physical device | - | Only for running the app, not for installation. |

### Additional for database setup

| Software | Version | Why it is required |
|---|---|---|
| PostgreSQL | 18.x | Application and analytics database. |
| PostGIS | 3.6 | Spatial columns, indexes and functions. |
| pgRouting | 4.x | Routing features. |
| `psql` client | matching major version | Applies `backend/baseline/*.sql`. |

The installer **does not** install PostgreSQL, PostGIS, pgRouting, the Android
SDK or the Flutter SDK. These are system-level changes that need administrator
rights and a version decision; the installer detects what is missing and names
the exact fix instead.

### Hardware

- 4 GB RAM minimum, 8 GB recommended (the ML runtime loads scikit-learn, SHAP,
  GeoPandas and Rasterio).
- 6 GB free disk space for the Python and Dart dependency trees plus the web
  build; `verify-installation.ps1` warns below 5 GB and fails below 2 GB.

---

## 3. Installation profiles

| Profile | Installs | Does not require |
|---|---|---|
| `web` (default) | Backend virtual environment and dependencies, Dart/Jaspr packages, generated public configuration, runtime asset check, production web build | Android SDK, an emulator, the Flutter SDK (unless `dart pub get` needs it for the shared workspace) |
| `mobile` | Backend virtual environment and dependencies, Flutter/Dart workspace packages, mobile runtime configuration, Android toolchain report | The web production build |
| `full` | Everything in `web` and `mobile`, plus the backend `dev` extra (pytest, ruff) used by the verification suite | - |

The web profile is the normal choice for demonstrating the application in a
browser. Choose `mobile` or `full` only when you will build or run the Flutter
app.

---

## 4. Getting the source

```powershell
git clone <repository-url> SiteWise_FYP_Submission
cd SiteWise_FYP_Submission
```

A ZIP download works equally well. Do not rename or move the individual
`backend/`, `fyp_jaspr_web/`, `fyp_mobile_app/` or `shared_logic/` directories:
they are members of one Dart pub workspace and must stay siblings.

---

## 5. Automated installation

From the repository root:

```powershell
.\install-sitewise.ps1
```

Common variants:

```powershell
.\install-sitewise.ps1 -Profile full -WithDevDependencies
.\install-sitewise.ps1 -Profile web -SkipWebBuild
.\install-sitewise.ps1 -Profile mobile
.\install-sitewise.ps1 -ReportPath .\install-report.json
```

| Option | Effect |
|---|---|
| `-Profile web\|mobile\|full` | Selects the installation profile (default `web`). |
| `-SkipWebBuild` | Skips the production Jaspr build. Only use this when the bundle was built elsewhere; the server will not start without it. |
| `-WithDevDependencies` | Installs the backend `dev` extra (pytest, ruff, openai) in any profile. |
| `-RebuildAuthBundle` | Re-bundles `fyp_jaspr_web/web/auth_bundle.js` with esbuild. Needed only when `fyp_jaspr_web/tool/auth_client.js` changed. |
| `-PythonExe <path>` | Uses a specific interpreter to create `backend/.venv`. |
| `-ReportPath <path>` | Writes a JSON summary of every step. |

The installer is idempotent and non-destructive:

- an existing `backend/.venv` is reused, not recreated;
- an existing `backend/.env` is never overwritten;
- no file outside the repository is modified;
- no global PowerShell execution policy is changed;
- no remote script is downloaded or executed;
- no PostgreSQL instance is created, started or restarted;
- no database schema is applied.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Every requested step completed. |
| `1` | At least one required step failed. Fix the reported step and re-run. |
| `3` | Installation completed, but operator action is still required (an unfilled configuration value or a missing system prerequisite). The pending items are listed with the exact fix. |

### What the installer does, and what you must do

| Performed automatically | Performed by you |
|---|---|
| Creates or reuses `backend/.venv` and installs `backend/pyproject.toml` dependencies | Installing Python, Node.js, the Dart/Flutter SDK and PostgreSQL |
| Resolves the Dart pub workspace | Supplying Supabase, Google Maps and database credentials |
| Copies `backend/.env.example` to `backend/.env` when absent | Filling the values in `backend/.env` |
| Runs `gen_auth_config.js` and `ensure_sitewise_dev_config.js` | Creating the PostgreSQL database and applying the baseline |
| Checks required runtime assets and model digests | Installing an Android emulator or connecting a device |
| Builds the production web bundle | Granting API access in the Supabase and Google Cloud consoles |

---

## 6. Configuration

### 6.1 Backend environment

The installer creates `backend/.env` from `backend/.env.example` if it does not
exist. It never overwrites an existing file. Fill in at least:

| Variable | Required | Effect when missing |
|---|---|---|
| `DATABASE_URL` | Yes | `Settings()` refuses to start. There is no default. |
| `SECRET_KEY` | Yes | Address preview still works, but signed confirmation is withheld and draft validation fails closed. |
| `SUPABASE_URL` | Yes | Authentication cannot be configured; the web and mobile generators refuse to run. |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Same as above. Must be a publishable key (`sb_publishable_...`), never a secret key. |

Optional, feature-specific:

| Variable | Effect when missing |
|---|---|
| `GOOGLE_MAPS_API_KEY` | Address preview and static maps degrade; geocoding is unavailable. |
| `TOKENHARBOR_API_KEY` | Every cloud-LLM dispatch path holds with `PROVIDER_NOT_CONFIGURED`. Configuring a key authorises spend against it. |
| `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_IOS_CLIENT_ID` | Mobile Google Sign-In is unavailable; the generated mobile config still builds. |
| `EE01_DATABASE_URL`, `EXPLANATION_STORE_DATABASE_URL`, `CQ_*_DATABASE_URL`, `PROJECT1_*_DATABASE_URL` | The matching research feature holds with a named 503 / HELD code. These are deliberately off by default. |
| `SITEWISE_AGE_RASTER_DIR`, `SITEWISE_POPULATION_RASTER`, `SITEWISE_PU_GAP_DATA_ROOT` | The affected enrichment category reports "unavailable: not configured". |

`GOOGLE_API_KEY` is obsolete: no application module reads it. It is retained in
the template only so an existing local `.env` keeps loading.

Adaptive Routing, Adaptive Design and EGD-CS have no database variable of their
own. They write to `DATABASE_URL` and assume the restricted `sitewise_e2e`
principal for the duration of each transaction (`SET LOCAL ROLE`), so row-level
security applies to the effective principal rather than the login. The former
`ROUTING_DATABASE_URL`, `ROUTING_EXPECTED_DATABASE` and `ROUTING_EXPECTED_PORT`
variables are refused at startup with a "delete the line" message if an old
`.env` still carries them.

### 6.2 Generated configuration

Two files are generated from `backend/.env` and are intentionally not committed:

| File | Generator | Contains |
|---|---|---|
| `fyp_jaspr_web/web/auth-config.json` | `fyp_jaspr_web/tool/gen_auth_config.js` | Public Supabase URL and publishable key only. |
| `fyp_mobile_app/assets/config/sitewise_dev.json` | `fyp_mobile_app/tool/ensure_sitewise_dev_config.js` | The same public values plus device networking settings. |

Both generators refuse placeholder or malformed values and print the missing
variable names. Neither writes a secret into a client asset. Re-run
`install-sitewise.ps1` after changing `backend/.env` so they are regenerated
before the next build.

### 6.3 Never commit

`backend/.env`, `.env` backups, generated configuration and database dumps are
git-ignored. Keep it that way: the templates in version control contain
placeholders only.

---

## 7. Installation verification

```powershell
.\verify-installation.ps1
```

The verifier is read-only: it installs nothing, edits no configuration, starts
no service and deletes no file. Every check reports `PASS`, `FAIL`, `WARNING`,
`SKIPPED` or `NOT_TESTED` together with the requirement and the corrective
action, and no configuration value is ever printed.

| Option | Effect |
|---|---|
| `-Profile web\|mobile\|full` | Verifies the profile you installed (default `web`). |
| `-JsonPath <path>` | Writes a machine-readable JSON report. |
| `-Database` | Authorises one real database connection (5 second timeout). Without it, connectivity is reported `NOT_TESTED`. |

Exit codes: `0` no required check failed, `1` at least one required check failed.

Checks are grouped as system prerequisites, backend environment, frontend
environment, mobile environment, database prerequisites and external service
configuration. Backend checks (module imports, dependency consistency,
configuration initialisation, research artifact manifest integrity, runtime
assets, model digests, geospatial libraries) are performed by
`backend/tools/installation_diagnostics.py`, which can be run directly:

```powershell
backend\.venv\Scripts\python.exe backend\tools\installation_diagnostics.py backend
```

A missing optional mobile dependency never fails a web-profile verification.

---

## 8. Starting the application

```powershell
.\run-sitewise.ps1
```

The launcher validates the virtual environment, `backend/.env`, the generated
public configuration, the compiled frontend and the port, then starts uvicorn
in the foreground. It prints the URL before the server is ready and states so;
the application is reachable once `/health` responds.

| Option | Effect |
|---|---|
| `-Port <n>` | Listen port. Default `8090`. |
| `-BindHost <addr>` | Bind address. Default `127.0.0.1`. |
| `-AllowLan` | Bind all interfaces so a device on the same subnet can reach the API. |
| `-Mobile` | Require a working `adb reverse` rule; fail loudly instead of leaving a device unable to reach the API. |
| `-CheckOnly` | Run every precondition check, report the result, and exit without starting the server. |

The launcher does not terminate unrelated processes. If the port is held it
names the owning process and exits; stop it yourself or choose another port.

---

## 9. Accessing the application

| URL | Purpose |
|---|---|
| `http://localhost:8090` | Web application. |
| `http://localhost:8090/health` | Liveness probe; returns `ok` when the API is ready. |
| `http://localhost:8090/docs` | Interactive OpenAPI documentation. |

---

## 10. Mobile: emulator

```powershell
# terminal 1
.\run-sitewise.ps1

# terminal 2
cd fyp_mobile_app
flutter run
```

The launcher installs `adb reverse tcp:8090 tcp:8090` when an authorised
emulator is attached, so the app reaches `http://127.0.0.1:8090` on the device
without a LAN address or a firewall change. The generated
`fyp_mobile_app/assets/config/sitewise_dev.json` defaults to
`API_HOST_MODE=adb-reverse`.

---

## 11. Mobile: physical device

1. Enable developer options and USB debugging on the phone.
2. Connect it over USB and accept the RSA fingerprint prompt.
3. Confirm the device is authorised:

   ```powershell
   adb devices
   ```

4. Start the server with device reachability enforced, then run the app:

   ```powershell
   .\run-sitewise.ps1 -Mobile
   cd fyp_mobile_app
   flutter run
   ```

`-Mobile` fails if no authorised device is attached or if `adb reverse` cannot
be installed, instead of leaving the app pointing at a port nothing forwards.

If the device must use a real LAN address instead, start the server with
`-AllowLan` and set `API_BASE_URL` in the mobile runtime configuration to
`http://<this-pc-ip>:8090`. Windows Firewall must then allow inbound Python on
that port. Rebuild the Flutter app after changing device configuration so the
updated asset is bundled.

---

## 12. Shutting down

Press `Ctrl+C` in the launcher window, or from another window:

```powershell
.\stop-sitewise.ps1
```

The shutdown script stops only the SiteWise server that belongs to this
checkout. A process is stopped only when its command line contains
`sitewise.main:app` **and** its executable or command line references this
repository. A SiteWise server from a different checkout is reported and left
running. PostgreSQL is never stopped, and no unrelated Python, Node.js, Java or
Dart process is touched. If nothing matches, the script reports that SiteWise is
already stopped and exits successfully.

Use `-DryRun` to list what would be stopped without stopping anything.

---

## 13. Common installation failures

| Symptom | Cause | Fix |
|---|---|---|
| `Python 3.11 or newer is required` | Older interpreter first on `PATH` | Install Python 3.11+ and re-run with `-PythonExe "C:\Path\python.exe"`. |
| `dart pub get exited 1` and the message mentions Flutter | The pub workspace also contains the Flutter app | Install the Flutter SDK pinned in `.fvmrc`, then re-run. |
| `the generator rejected the values in backend/.env` | `SUPABASE_URL` or `SUPABASE_PUBLISHABLE_KEY` still placeholder | Set both from the Supabase project settings, then re-run. |
| `the build did not produce .../build/jaspr/index.html` | Dart compile error | Run `dart run jaspr_cli:jaspr build` in `fyp_jaspr_web` and read the compiler output. |
| `ERROR: port 8090 is held in state Listen by ...` | Another process owns the port | Stop that process or run with `-Port 8091`. |
| `ERROR: backend/.env is missing` | Configuration not created | Run `install-sitewise.ps1`, then fill `backend/.env`. |
| `ERROR: the backend package cannot be imported` | Virtual environment incomplete | Run `install-sitewise.ps1`, or `backend\.venv\Scripts\python.exe -m pip install -e backend`. |
| `MANIFEST_OK` check fails | A pinned research artifact was modified | Restore the pinned file from version control. Never regenerate hashes to force a pass. |
| Web page loads but sign-in fails | `auth-config.json` missing or stale | Re-run `install-sitewise.ps1` after setting the Supabase values, then rebuild. |

---

## 14. Troubleshooting and recovery

Run the verifier first; it names the failing category and the fix.

```powershell
.\verify-installation.ps1 -JsonPath .\verification.json
```

**Rebuild from a clean dependency state**

```powershell
Remove-Item -Recurse -Force backend\.venv
Remove-Item -Recurse -Force .dart_tool
.\install-sitewise.ps1 -Profile full -WithDevDependencies
```

`backend/.env` is not touched by that sequence. If it is damaged, compare it
against `backend/.env.example` rather than starting over: the template documents
every variable.

**Frontend behaves like an older build**

The FastAPI process serves `fyp_jaspr_web/build/jaspr`. Rebuild and restart:

```powershell
cd fyp_jaspr_web
dart run jaspr_cli:jaspr build
cd ..
.\stop-sitewise.ps1
.\run-sitewise.ps1
```

**Backend verification suite**

```powershell
cd backend
.venv\Scripts\python.exe -m pytest verification -q
```

These tests cover prompt-integrity coverage and the address-confirmation
security contract. They do not need a database.

---

## 15. External services by feature

| Feature | Service | Configuration | Without it |
|---|---|---|---|
| Sign-in, sessions, staff administration | Supabase Auth | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWKS_URL` | The application starts, but no user can authenticate. |
| Address preview, geocoding, static maps | Google Maps Platform | `GOOGLE_MAPS_API_KEY` | Preview and maps degrade; geocoding is unavailable. |
| Mobile Google Sign-In | Google Cloud OAuth clients | `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_IOS_CLIENT_ID` | Mobile social sign-in is unavailable; email sign-in still works. |
| Question generation and adaptive design | TokenHarbor (cloud LLM) | `TOKENHARBOR_API_KEY` | Dispatch paths hold with `PROVIDER_NOT_CONFIGURED`; no spend occurs. |
| Property verification evidence storage | Supabase Storage | Supabase project settings | Evidence upload is unavailable; other surfaces work. |
| Property, recommendation, assessment data | PostgreSQL + PostGIS | `DATABASE_URL` | The application refuses to start. |

Verification confirms that configuration is **present**; it does not contact any
provider. A configured value means "credentials supplied", not "provider
reachable". Confirm connectivity by exercising the feature in the running
application.

---

## 16. Database setup handoff

Database setup is a separate workstream and is **not** performed by the
installer. The installer never applies a schema, never creates a database and
never restarts a server.

A fresh installation uses the baseline in `backend/baseline/`, applied in
filename order to an **empty** database:

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f backend/baseline/00_extensions.sql
# ... 01_roles, 02_schemas_types, 02b_functions, 03_tables_core,
#     04_tables_spatial, 05_constraints_indexes, 06_functions,
#     07_views_triggers, 08_rls_grants, 09_seed_reference,
#     10_tracking_heads, 11_verification
```

Then load the reduced geographical dataset:

```sh
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f data/spatial/install_reduced_spatial.sql
```

Full instructions, including the required extensions and the separate
authentication database, are in `docs/DATABASE_SETUP.md`.

After the baseline is applied, confirm it without touching any data:

```powershell
.\verify-installation.ps1 -Database
```

That single command checks the connection, the database identity, the PostGIS
and pgRouting extensions and the presence of the core tables. It does not
modify anything.

> **Upgrading an existing database** is out of scope for this package. The
> baseline creates a schema; it does not migrate one. Migration history remains
> in the original development repository.

---

## Reference: files this procedure relies on

| File | Role |
|---|---|
| `install-sitewise.ps1` | Installation automation. |
| `verify-installation.ps1` | Read-only verification. |
| `run-sitewise.ps1` | Application launcher. |
| `stop-sitewise.ps1` | Ownership-checked shutdown. |
| `backend/tools/installation_diagnostics.py` | Backend half of verification. |
| `backend/.env.example` | Every environment variable, classified. |
| `backend/pyproject.toml` | Authoritative Python dependency manifest. |
| `pubspec.yaml`, `.fvmrc`, `.nvmrc` | Dart workspace and SDK pins. |
| `backend/baseline/*.sql` | Fresh-install database baseline. |
| `docs/DATABASE_SETUP.md` | Database handoff detail. |
| `docs/LIMITATIONS.md` | What the demonstration dataset does and does not cover. |
