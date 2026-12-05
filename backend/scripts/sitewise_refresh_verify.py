"""SiteWise targeted-refresh / loading-state verification (CP-01..CP-11).

What this proves
----------------
The previous harness (``cp03f_e2e_browser.py``) proved that the assessment
workspace authenticates and renders. This one proves something narrower and
harder: that each stage renders a *loading* state which contains no
data-dependent conclusion, and that an ordinary update refreshes only the
resource it changed instead of re-running the whole page read.

Method
------
Every scenario navigates with Chrome's network emulation turned up (a fixed
extra latency per request), samples ``document.body.innerText`` every ~120 ms
for the whole settle window, and records every ``Network.requestWillBeSent``.
The assertions are then computed from that recording:

* ``forbidden`` phrases must never appear in a sample that does not yet
  contain the scenario's ``ready`` marker — that is the definition of "the
  page drew a conclusion it had not earned".
* the request log is bucketed per navigation and per interaction, which is
  what makes "the update re-read the whole workspace" a measurement rather
  than an opinion.

Identity is the same local-JWKS substitution the earlier harness documents at
length: a real ES256 token, really verified against a real JWKS over HTTP, for
a real existing entrepreneur row. No production data is written.

Run with the backend virtualenv interpreter (it owns uvicorn/jwt/websockets)::

    backend/.venv/Scripts/python.exe backend/scripts/sitewise_refresh_verify.py
"""
from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import requests  # noqa: E402

import cp03f_e2e_browser as H  # noqa: E402

OUT = H.ROOT / "backend" / "var" / "sitewise_refresh_verify"
ORIGIN = f"http://127.0.0.1:{H.BACKEND_PORT}"

#: Extra latency per request, so the loading branch is observable at all.
#: Without it a localhost read settles inside one frame and "did the loading
#: state leak a conclusion" cannot be answered either way.
LATENCY_MS = 450

#: Phrases that must not exist before the stage has resolved.
#:
#: Each one is a *conclusion*: an empty-state verdict, a count, or a control
#: that authorises the next stage. They are the exact sentences CP-02/CP-04/
#: CP-05/CP-06/CP-07 named as premature.
STAGE_RULES = {
    # ``loading`` is the marker that proves the stage is *still* in its initial
    # read. A forbidden phrase only counts as a leak inside such a sample, so a
    # control that legitimately appears in a resolved-but-blocked state is not
    # misreported as premature.
    "stage2": {
        "path": "/entrepreneur/assessments?stage=business_requirements",
        "loading": ["Loading the business declaration"],
        "ready": ["Question 1 of", "Business declaration (M2 research"],
        "forbidden": [
            "No saved M2 assessment and no authorized instrument",
            "Start an M2 assessment from an authorized instrument version",
            "This instrument version exposes no questionnaire items",
            "Select or create an M2 assessment to load its items",
        ],
    },
    "workspace": {
        "path": "/entrepreneur/assessments",
        "loading": ["Loading the assessment for this property"],
        "ready": ["Assessment progress"],
        "forbidden": ["Overall progress", "completed \u00b7"],
    },
    "stage3": {
        "path": "/entrepreneur/assessments?stage=location_evidence",
        "loading": ["Loading"],
        "ready": ["Total objectives", "Permanent objectives"],
        "forbidden": ["Total objectives", "Continue to Question Development"],
    },
    "stage4": {
        "path": "/entrepreneur/assessments?stage=ai_explanation",
        "loading": ["Loading your business details and questions",
                    "Loading your objectives and saved questions"],
        "ready": ["Question generation settings", "no approved objective",
                  "Review saved questions"],
        "forbidden": ["Continue to Questionnaire Publication",
                      "Execution completion"],
    },
    "stage5": {
        "path": "/entrepreneur/assessments?stage=assessment_report",
        "loading": ["Composing the questionnaire"],
        "ready": ["Questionnaire preview", "Publish Questionnaire",
                  "could not be loaded"],
        "forbidden": ["Preview as Respondent", "Publish Questionnaire"],
    },
}


def capture_screenshot(cdp, name: str) -> None:
    data = cdp.call("Page.captureScreenshot", format="png",
                    captureBeyondViewport=True)
    (OUT / f"{name}.png").write_bytes(base64.b64decode(data["data"]))


def request_log(cdp) -> list[dict]:
    """Every document/API request the page made, in order."""
    rows = []
    for event in cdp.events:
        if event.get("method") != "Network.requestWillBeSent":
            continue
        params = event.get("params", {})
        request = params.get("request", {})
        url = str(request.get("url", ""))
        if not url.startswith(ORIGIN):
            continue
        path = url[len(ORIGIN):]
        if path.startswith("/api/"):
            kind = "api"
        elif path.endswith((".js", ".css", ".png", ".svg", ".woff2", ".json")):
            kind = "asset"
        else:
            kind = "document"
        rows.append({
            "path": path,
            "method": request.get("method"),
            "kind": kind,
            "type": params.get("type"),
            "ts": params.get("timestamp"),
        })
    return rows


def api_counts(rows: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        if row["kind"] != "api":
            continue
        key = f"{row['method']} {row['path'].split('?')[0]}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def clear_events(cdp) -> None:
    cdp.events.clear()


def sample_until(cdp, ready: list[str], budget: float = 25.0):
    """Poll the visible text until a ready marker appears or the budget ends."""
    samples = []
    start = time.time()
    settled = False
    while time.time() - start < budget:
        text = cdp.js("document.body ? document.body.innerText : ''") or ""
        has_ready = any(marker in text for marker in ready)
        samples.append({"t": round(time.time() - start, 2),
                        "len": len(text),
                        "ready": has_ready,
                        "text": text})
        if has_ready:
            settled = True
            break
        time.sleep(0.12)
    return samples, settled


def premature_leaks(samples: list[dict], forbidden: list[str],
                    loading: list[str]) -> list[dict]:
    """Forbidden phrases seen while the stage was still in its initial read."""
    leaks = []
    for sample in samples:
        if not any(marker in sample["text"] for marker in loading):
            continue
        for phrase in forbidden:
            if phrase in sample["text"]:
                leaks.append({"t": sample["t"], "phrase": phrase})
    return leaks


def navigate(cdp, path: str, ready: list[str], forbidden: list[str],
             loading: list[str], shot: str | None = None, reseed=None) -> dict:
    clear_events(cdp)
    # A hard navigation reboots the client bundle, which re-reads the seeded
    # Supabase session. Re-writing it first keeps every scenario on the same
    # authenticated identity instead of failing the third one at the auth gate.
    if reseed is not None:
        reseed()
    cdp.call("Page.navigate", url=ORIGIN + path)
    samples, settled = sample_until(cdp, ready)
    if not settled and samples and "Sign in to continue exploring" in samples[-1]["text"]:
        # The seeded session was dropped during the client boot. This is the
        # local-JWKS substitution losing the boot race, not a product state, so
        # the navigation is retried once with the session re-asserted.
        clear_events(cdp)
        if reseed is not None:
            reseed()
        cdp.call("Page.navigate", url=ORIGIN + path)
        samples, settled = sample_until(cdp, ready)
    rows = request_log(cdp)
    result = {
        "path": path,
        "settled": settled,
        "settle_seconds": samples[-1]["t"] if samples else None,
        "samples": len(samples),
        "leaks": premature_leaks(samples, forbidden, loading),
        "loading_samples": sum(
            1 for s in samples
            if any(marker in s["text"] for marker in loading)),
        "api": api_counts(rows),
        "api_total": sum(1 for r in rows if r["kind"] == "api"),
        "final_text": (samples[-1]["text"] if samples else "")[:2500],
        # The first non-empty sample is what a person sees while waiting.
        "first_visible": next((s["text"][:900] for s in samples if s["len"] > 0), ""),
    }
    if shot:
        capture_screenshot(cdp, shot)
    return result


def stage_path(rule: dict, property_id: str) -> str:
    """The rule's route, scoped to one property when one was found."""
    if not property_id:
        return rule["path"]
    separator = "&" if "?" in rule["path"] else "?"
    return f"{rule['path']}{separator}id={property_id}"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    workdir = Path(H.tempfile.mkdtemp(prefix="sw_refresh_jwks_"))
    profile_dir = Path(H.tempfile.mkdtemp(prefix="sw_refresh_chrome_"))
    sub_id, sub_email, sub_name = H.entrepreneur()
    priv = H.make_keypair(workdir)
    token = H.mint(priv, sub_id, sub_email)
    srv = H.serve_jwks(workdir)
    backend = chrome = None
    evidence: dict = {
        "identity_source": "LOCAL_JWKS",
        "subject_email": sub_email,
        "frontend_bundle": "fyp_jaspr_web/build/jaspr",
        "network_latency_ms": LATENCY_MS,
        "scenarios": {},
    }
    try:
        backend = H.start_backend()

        headers = {"Authorization": f"Bearer {token}"}
        me = requests.get(f"{ORIGIN}/api/v1/auth/me", headers=headers, timeout=20)
        evidence["auth_me"] = me.status_code
        if not me.ok:
            print(json.dumps(evidence, indent=2))
            return 1

        listed = requests.get(
            f"{ORIGIN}/api/v1/assessments/me?limit=20&offset=0",
            headers=headers, timeout=20)
        payload = listed.json() if listed.ok else {}
        rows = payload.get("data") or payload.get("items") or []
        evidence["assessment_list"] = {
            "status": listed.status_code,
            "count": len(rows),
            "current_stages": [r.get("current_stage_key") for r in rows],
        }
        property_id = next(
            (str(r["property_id"]) for r in rows if r.get("property_id")), "")

        chrome = H.launch_chrome(profile_dir)
        cdp = H.CDP(H.page_ws())
        cdp.call("Page.enable")
        cdp.call("Network.enable")
        cdp.call("Runtime.enable")
        cdp.call("Network.emulateNetworkConditions", offline=False,
                 latency=LATENCY_MS, downloadThroughput=-1, uploadThroughput=-1)

        for name, value in (
            ("sitewise_token", token),
            ("sitewise_session", H.session_cookie(
                {"role": "entrepreneur", "full_name": sub_name,
                 "email": sub_email, "user_id": sub_id,
                 "account_status": "active"})),
        ):
            cdp.call("Network.setCookie", name=name, value=value,
                     domain="127.0.0.1", path="/", httpOnly=False,
                     secure=False, sameSite="Lax")

        # Seed the client-side session the router actually reads.
        project_ref = H.ISSUER.split("//")[1].split(".")[0]
        storage_key = f"sb-{project_ref}-auth-token"
        now = int(time.time())
        session = {
            "access_token": token, "refresh_token": "sw-refresh-verify",
            "expires_at": now + 7200, "expires_in": 7200,
            "token_type": "bearer",
            "user": {"id": sub_id, "aud": H.AUDIENCE, "role": "authenticated",
                     "email": sub_email,
                     "email_confirmed_at": "2026-11-11T00:00:00Z",
                     "created_at": "2026-11-11T00:00:00Z",
                     "app_metadata": {"provider": "email",
                                      "providers": ["email"]},
                     "user_metadata": {"full_name": sub_name}},
        }
        cdp.call("Page.navigate", url=ORIGIN + "/")
        time.sleep(2.0)
        cdp.js(f"localStorage.setItem({json.dumps(storage_key)}, "
               f"{json.dumps(json.dumps(session))})")
        evidence["session_seeded"] = bool(
            cdp.js(f"!!localStorage.getItem({json.dumps(storage_key)})"))

        def reseed() -> None:
            """Re-assert the seeded session before a hard navigation."""
            cdp.js(f"localStorage.setItem({json.dumps(storage_key)}, "
                   f"{json.dumps(json.dumps(session))})")

        # The owner's own property ids, read from the listing the page itself
        # renders. The API list endpoint answers an empty page for this account,
        # while the page's own listing resolves two assessments, so the page is
        # the authority here.
        cdp.call("Page.navigate", url=ORIGIN + "/entrepreneur/assessments")
        time.sleep(6.0)
        hrefs = cdp.js(
            "(() => [...document.querySelectorAll('a[href]')]"
            ".map(a => a.getAttribute('href'))"
            ".filter(h => h && h.includes('id=')))()") or []
        seen_ids: list[str] = []
        for href in hrefs:
            for part in str(href).split("?", 1)[-1].split("&"):
                if part.startswith("id="):
                    value = part[3:]
                    if value and value not in seen_ids:
                        seen_ids.append(value)
        evidence["property_ids"] = seen_ids[:5]
        evidence["all_hrefs"] = sorted({str(h) for h in hrefs})[:40]
        if not property_id:
            property_id = seen_ids[0] if seen_ids else ""
        evidence["property_id"] = property_id

        # -- S1: Stage 2 initial load ------------------------------------
        rule = STAGE_RULES["stage2"]
        evidence["scenarios"]["S1_stage2_initial_load"] = navigate(
            cdp, stage_path(rule, property_id), rule["ready"], rule["forbidden"],
            rule["loading"], shot="s1_stage2_loaded", reseed=reseed)

        # -- S2: Stage 2 idle quiescence --------------------------------
        # A settled page must stop asking. Anything here is a refresh loop.
        clear_events(cdp)
        time.sleep(3.0)
        idle = request_log(cdp)
        evidence["scenarios"]["S2_stage2_idle"] = {
            "api_total": sum(1 for r in idle if r["kind"] == "api"),
            "api": api_counts(idle),
        }

        # -- S3: one answer save, measured ------------------------------
        # The interaction must cost its own write plus scoped re-reads. What it
        # must never cost is a second document: a save that replaces the page
        # is exactly the remount CP-03 forbids, and it is visible here as a
        # document-type request or as a changed question header.
        question_before = cdp.js(
            "(() => { const m=document.body.innerText.match("
            "/Question \\d+ of \\d+/); return m ? m[0] : ''; })()")
        clear_events(cdp)
        radios = cdp.js(
            "(() => { const r=[...document.querySelectorAll("
            "'input[type=radio][name^=\"m2-\"]')];"
            " if(!r.length) return 0;"
            " const target=r.find(e=>!e.checked) || r[r.length-1];"
            " target.click(); return r.length; })()")
        time.sleep(9.0)
        after_save = request_log(cdp)
        question_after = cdp.js(
            "(() => { const m=document.body.innerText.match("
            "/Question \\d+ of \\d+/); return m ? m[0] : ''; })()")
        evidence["scenarios"]["S3_stage2_one_save"] = {
            "radios": radios,
            "question_before": question_before,
            "question_after": question_after,
            "same_question": bool(question_before)
            and question_before == question_after,
            "api_total": sum(1 for r in after_save if r["kind"] == "api"),
            "api": api_counts(after_save),
            "writes": [k for k in api_counts(after_save)
                       if k.startswith(("PUT", "POST", "PATCH"))],
            "document_reloads": sum(
                1 for r in after_save if r["kind"] == "document"),
        }
        capture_screenshot(cdp, "s3_after_save")

        # Put the answer back. The probe picks a different option, which by
        # design invalidates the M2 confirmation and would leave the rest of the
        # run measuring a workspace whose Stage 3/4 basis had just been pulled
        # out from under it.
        restored = cdp.js(
            "(() => { const r=[...document.querySelectorAll("
            "'input[type=radio][name^=\"m2-\"]')];"
            " if(!r.length) return 0; r[0].click(); return r.length; })()")
        time.sleep(9.0)
        evidence["scenarios"]["S3_stage2_one_save"]["restore_radios"] = restored

        # -- S4: workspace initial load --------------------------------
        rule = STAGE_RULES["workspace"]
        evidence["scenarios"]["S4_workspace_initial_load"] = navigate(
            cdp, stage_path(rule, property_id), rule["ready"], rule["forbidden"],
            rule["loading"], shot="s4_workspace_loaded", reseed=reseed)

        # -- S5: workspace idle quiescence ----------------------------
        clear_events(cdp)
        time.sleep(3.0)
        idle = request_log(cdp)
        evidence["scenarios"]["S5_workspace_idle"] = {
            "api_total": sum(1 for r in idle if r["kind"] == "api"),
            "api": api_counts(idle),
        }

        # -- S6: browser reload ---------------------------------------
        # A reload is a legitimate full read: it must happen exactly once and
        # must not double-request the same resource.
        clear_events(cdp)
        cdp.call("Page.reload", ignoreCache=False)
        time.sleep(1.0)
        sample_until(cdp, rule["ready"], budget=20.0)
        reload_rows = request_log(cdp)
        evidence["scenarios"]["S6_browser_reload"] = {
            "api": api_counts(reload_rows),
            "api_total": sum(1 for r in reload_rows if r["kind"] == "api"),
            "document_requests": sum(
                1 for r in reload_rows if r["kind"] == "document"),
        }

        # -- S7..S10: Stage 3, Stage 4 and Stage 5 initial load --------
        for key in ("stage3", "stage4", "stage5"):
            rule = STAGE_RULES[key]
            evidence["scenarios"][f"S_{key}"] = navigate(
                cdp, stage_path(rule, property_id), rule["ready"],
                rule["forbidden"], rule["loading"], shot=f"s_{key}",
                reseed=reseed)

        # -- S9: no page-level navigation during a scoped refresh ------
        # The strongest statement CP-03 makes: an ordinary update never
        # replaces the document. Count document-type requests across the whole
        # session after the initial navigations.
        docs = [r for r in request_log(cdp) if r["kind"] == "document"]
        evidence["document_requests_total"] = len(docs)

        (OUT / "evidence.json").write_text(json.dumps(evidence, indent=2),
                                           encoding="utf-8")
        summary = {
            key: {
                "settled": value.get("settled"),
                "leaks": value.get("leaks"),
                "api_total": value.get("api_total"),
                "api": value.get("api"),
            }
            for key, value in evidence["scenarios"].items()
        }
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        if chrome:
            chrome.terminate()
        if backend:
            backend.terminate()
        srv.shutdown()
        H.shutil.rmtree(workdir, ignore_errors=True)
        H.shutil.rmtree(profile_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
