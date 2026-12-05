"""Browser acceptance check for the Stage 5 Review & Publish replacement.

Uses the local-JWKS identity and Chrome CDP plumbing from
``cp03f_e2e_browser.py``; no publication, fielding or paid execution is
performed. All probes are read-only except that Refresh Status only repeats the
existing publication-status GET.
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
from sitewise_refresh_verify import request_log, api_counts, clear_events  # noqa: E402

OUT = H.ROOT / "backend" / "var" / "sitewise_stage5_verify"
ORIGIN = f"http://127.0.0.1:{H.BACKEND_PORT}"

REQUIRED = [
    "Review & Publish Questionnaire",
    "Review your finalized customer questionnaire before publishing.",
    "Customer Questionnaire",
    "Publication Readiness",
    "Questionnaire Flow",
    "Included questions",
    "Permanent objectives represented",
    "Additional objectives represented",
]
FORBIDDEN = [
    "Research objective mapping",
    "Core questions",
    "Additional questions",
    "Adaptive questionnaire design",
    "Respondent Target",
    "Approve & Enable Customer Collection",
    "Review evidence requirements and EGD-CS policy",
    "Excluded questions",
    "Questionnaire requirements",
    "CUSTOMER VIEW · NOT FIELDED",
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    workdir = Path(H.tempfile.mkdtemp(prefix="sw_s5_jwks_"))
    profile = Path(H.tempfile.mkdtemp(prefix="sw_s5_chrome_"))
    sub, email, name = H.entrepreneur()
    priv = H.make_keypair(workdir)
    token = H.mint(priv, sub, email)
    srv = H.serve_jwks(workdir)
    backend = chrome = None
    evidence: dict = {"identity_source": "LOCAL_JWKS", "checks": {}}
    try:
        backend = H.start_backend()
        headers = {"Authorization": f"Bearer {token}"}
        listed = requests.get(
            f"{ORIGIN}/api/v1/assessments/me?limit=20&offset=0",
            headers=headers, timeout=20)
        rows = (listed.json().get("data") or []) if listed.ok else []
        property_id = next(
            (str(r["property_id"]) for r in rows if r.get("property_id")), "")
        evidence["property_id"] = property_id
        if not property_id:
            return 1

        chrome = H.launch_chrome(profile)
        cdp = H.CDP(H.page_ws())
        cdp.call("Page.enable")
        cdp.call("Network.enable")
        cdp.call("Runtime.enable")
        cdp.call("Network.emulateNetworkConditions", offline=False,
                 latency=250, downloadThroughput=-1, uploadThroughput=-1)

        for key, value in (
            ("sitewise_token", token),
            ("sitewise_session", H.session_cookie(
                {"role": "entrepreneur", "full_name": name, "email": email,
                 "user_id": sub, "account_status": "active"})),
        ):
            cdp.call("Network.setCookie", name=key, value=value,
                     domain="127.0.0.1", path="/", httpOnly=False,
                     secure=False, sameSite="Lax")

        project_ref = H.ISSUER.split("//")[1].split(".")[0]
        storage_key = f"sb-{project_ref}-auth-token"
        now = int(time.time())
        session = {
            "access_token": token, "refresh_token": "sw-s5-verify",
            "expires_at": now + 7200, "expires_in": 7200,
            "token_type": "bearer",
            "user": {"id": sub, "aud": H.AUDIENCE, "role": "authenticated",
                     "email": email, "email_confirmed_at": "2026-11-11T00:00:00Z",
                     "created_at": "2026-11-11T00:00:00Z",
                     "app_metadata": {"provider": "email",
                                      "providers": ["email"]},
                     "user_metadata": {"full_name": name}},
        }

        def seed():
            cdp.js(f"localStorage.setItem({json.dumps(storage_key)}, "
                   f"{json.dumps(json.dumps(session))})")

        cdp.call("Page.navigate", url=ORIGIN + "/")
        time.sleep(2)
        seed()
        clear_events(cdp)
        cdp.call("Page.navigate", url=ORIGIN +
                 f"/entrepreneur/assessments?stage=assessment_report&id={property_id}")
        deadline = time.time() + 30
        text = ""
        while time.time() < deadline:
            text = cdp.js("document.body ? document.body.innerText : ''") or ""
            if "Questionnaire Flow" in text or "could not be loaded" in text:
                break
            time.sleep(0.3)
        time.sleep(2)

        evidence["checks"]["required"] = {
            k: k.casefold() in text.casefold() for k in REQUIRED}
        evidence["checks"]["forbidden"] = {
            k: k.casefold() in text.casefold() for k in FORBIDDEN}
        evidence["checks"]["publish_button_count"] = cdp.js(
            "(() => [...document.querySelectorAll('button')]"
            ".filter(b => (b.textContent||'').includes('Publish Questionnaire')).length)()")
        evidence["checks"]["preview_button_count"] = cdp.js(
            "(() => [...document.querySelectorAll('button')]"
            ".filter(b => (b.textContent||'').includes('Preview as Respondent')).length)()")
        evidence["checks"]["back_button_count"] = cdp.js(
            "(() => [...document.querySelectorAll('button')]"
            ".filter(b => (b.textContent||'').includes('Back to Stage 4')).length)()")
        evidence["text"] = text[:4000]
        data = cdp.call("Page.captureScreenshot", format="png",
                        captureBeyondViewport=True)
        (OUT / "stage5_review_publish.png").write_bytes(
            base64.b64decode(data["data"]))

        # Preview wording and no real response write.
        clicked = cdp.js(
            "(() => { const b=[...document.querySelectorAll('button')]"
            ".find(e=>(e.textContent||'').includes('Preview as Respondent'));"
            " if(!b) return false; b.click(); return true; })()")
        time.sleep(0.6)
        preview_text = cdp.js("document.body.innerText") or ""
        evidence["checks"]["preview"] = {
            "opened": bool(clicked),
            "concise_notice": "Preview only. Your answers will not be submitted." in preview_text,
            "linear_label": "Linear reading preview" in preview_text,
            "continue_control": "Continue" in preview_text,
            "finish_control": "Finish Preview" in preview_text,
        }
        pdata = cdp.call("Page.captureScreenshot", format="png",
                         captureBeyondViewport=True)
        (OUT / "stage5_preview.png").write_bytes(
            base64.b64decode(pdata["data"]))
        cdp.js("(() => { const b=[...document.querySelectorAll('button')]"
               ".find(e=>e.getAttribute('aria-label')==='Close questionnaire preview');"
               " if(b) b.click(); })()")

        # Refresh Status must be a read-only publication GET.
        clear_events(cdp)
        refreshed = cdp.js(
            "(() => { const b=[...document.querySelectorAll('button')]"
            ".find(e=>(e.textContent||'').includes('Refresh Status'));"
            " if(!b) return false; b.click(); return true; })()")
        time.sleep(2.5)
        rows = request_log(cdp)
        evidence["checks"]["refresh"] = {
            "clicked": bool(refreshed),
            "api": api_counts(rows),
            "reloaded_composition": any("composed-questionnaire" in r["path"]
                                        for r in rows),
            "document_requests": sum(1 for r in rows if r["kind"] == "document"),
            "writes": [r["path"] for r in rows
                       if r["method"] in ("PUT", "POST", "PATCH")],
        }
        (OUT / "evidence.json").write_text(json.dumps(evidence, indent=2),
                                           encoding="utf-8")
        print(json.dumps(evidence["checks"], indent=2))
        return 0
    finally:
        if chrome:
            chrome.terminate()
        if backend:
            backend.terminate()
        srv.shutdown()
        H.shutil.rmtree(workdir, ignore_errors=True)
        H.shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
