"""Owner-authenticated HTTP execution of the prepared synthetic CQ cohort.

Default: validate the prepared plan without contacting the backend.
--check-auth: read-only authorization check; --execute: synthetic writes only.
Uses the existing local synthetic endpoints; never creates accounts or grants.
"""
import argparse
import base64
import getpass
import json
import os
import re
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env', override=False)
PLAN = ROOT / 'var/stage5_ar_20261203/synthetic_sixty_eleven/PREPARED_RUNTIME.json'
BASE_URL = 'http://127.0.0.1:8090'
TOTAL = 60
QUESTION_COUNT = 11


def normalize_token(raw):
    """Check local token shape only; the server verifies actual authenticity."""
    token = raw.strip()
    if token.startswith('{'):
        try:
            session=json.loads(token)
            for key in ('currentSession','session'):
                if isinstance(session.get(key),dict):session=session[key]
            token=session.get('access_token','').strip()
        except (ValueError,AttributeError,TypeError):
            raise ValueError('Copy the complete Supabase session VALUE, not its storage key.') from None
    if token.lower().startswith('bearer '):
        token = token[7:].strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token):
        raise ValueError('Invalid JWT format. Use your signed-in owner Supabase access_token, not an API key, password or user ID.')
    # This is only a local sanity check, not a signature or authority check.
    try:
        segment = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(segment + '=' * (-len(segment) % 4)))
    except (ValueError, UnicodeError) as exc:
        raise ValueError('The JWT payload is malformed. Obtain a fresh owner access token.') from exc
    if not isinstance(claims, dict) or claims.get('role') != 'authenticated' or not claims.get('sub'):
        raise ValueError('An authenticated user access token is required. Do not use an anon or service-role key.')
    return token


def browser_login():
    """Reuse a real Google-backed SiteWise session, without password/refresh access."""
    import webbrowser
    if not sys.stdin.isatty():
        raise ValueError('Browser sign-in requires an interactive local terminal. Run the launcher in PowerShell.')
    webbrowser.open(BASE_URL)
    print('Use your normal SiteWise Google sign-in in the browser.')
    print('In SiteWise DevTools > Application > Local Storage, open sb-...-auth-token and copy its access_token VALUE.')
    print('Paste that full value below (usually starts eyJ). Do NOT paste the storage key name or type READ.')
    print('Input is hidden and is not saved. A single-line session JSON value is also supported.')
    try:
        raw=getpass.getpass('Paste access_token VALUE here (hidden), then press Enter: ')
    except (EOFError,KeyboardInterrupt):
        raise ValueError('Local sign-in cancelled. No answers submitted.') from None
    if raw.strip().startswith('sb-') or raw.strip()=='READ':
        raise ValueError('That is the storage key name or old confirmation word. Copy the access_token VALUE inside the session entry instead.')
    return normalize_token(raw)


def interactive_login():
    """Use the same Supabase password sign-in as SiteWise; keep secrets in RAM."""
    from dotenv import dotenv_values
    from urllib.parse import urlparse
    config={**dotenv_values(ROOT/'.env'),**os.environ}
    url=(config.get('SUPABASE_URL') or '').rstrip('/')
    public_key=config.get('SUPABASE_PUBLISHABLE_KEY') or config.get('SUPABASE_ANON_KEY') or ''
    parsed=urlparse(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Existing SUPABASE_URL must be an HTTPS identity-provider URL.')
    if not public_key or public_key.startswith('sb_secret_'):
        raise ValueError('Existing Supabase publishable/anon configuration is required; secret keys are prohibited.')
    if public_key.count('.')==2:
        try:
            part=public_key.split('.')[1]
            role=json.loads(base64.urlsafe_b64decode(part+'='*(-len(part)%4))).get('role')
        except (ValueError,UnicodeError):raise ValueError('Invalid public Supabase configuration.') from None
        if role!='anon':raise ValueError('Only the existing public anon/publishable key may be used for login.')
    if not sys.stdin.isatty():
        raise ValueError('Interactive login requires a local terminal. Run with --login; never send passwords in chat or command arguments.')
    print('Sign in using your existing SiteWise owner account. Password is hidden; credentials and tokens are not saved.')
    email=input('SiteWise owner email: ').strip()
    password=getpass.getpass('SiteWise password (hidden): ')
    try:
        with httpx.Client(timeout=30,follow_redirects=False,trust_env=False) as auth:
            response=auth.post(url+'/auth/v1/token',params={'grant_type':'password'},
                headers={'apikey':public_key,'Content-Type':'application/json'},
                json={'email':email,'password':password})
        if response.status_code!=200:
            try:
                failure=response.json()
                code=failure.get('error_code') or failure.get('error') or 'unknown_auth_error'
            except ValueError:
                code='non_json_auth_error'
            # Provider error codes only: never print the response body, entered
            # credentials, request headers, access token or refresh token.
            code=code if isinstance(code,str) and re.fullmatch(r'[a-zA-Z0-9_]{1,80}',code) else 'unknown_auth_error'
            guidance={
                'invalid_credentials':'Email/password was not accepted. If you normally use Google, sign in through the existing SiteWise Google button; a Google password cannot be used as a Supabase email/password.',
                'email_not_confirmed':'Confirm the existing account email through SiteWise before continuing.',
                'captcha_failed':'Complete the normal SiteWise browser sign-in; this program does not bypass CAPTCHA.',
                'over_request_rate_limit':'The identity provider rate limit was reached. No automatic retry is performed.',
                'email_provider_disabled':'Password sign-in is disabled for this project. Use the existing SiteWise browser login.',
            }.get(code,'Use the normal SiteWise login to check this account. No answers submitted; no automatic retry.')
            raise ValueError(f'Supabase sign-in refused (HTTP {response.status_code}, code={code}). {guidance}')
        return normalize_token(response.json().get('access_token',''))
    finally:
        password=None


def get_token(token_file,login=False,method='browser'):
    sign_in=browser_login if method=='browser' else interactive_login
    if login:return sign_in()
    if token_file is not None:
        raw = token_file.read_text(encoding='utf-8-sig')
    else:
        raw = os.environ.get('SITEWISE_ACCESS_TOKEN', '')
        if not raw.strip():return sign_in()
    try:return normalize_token(raw)
    except ValueError:
        if token_file is not None:raise
        print('The configured access token is unusable. Switching to the supported interactive SiteWise login.')
        return sign_in()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('run-id', 'campaign-id', 'release-id', 'manifest-hash'):
        p.add_argument('--' + k, required=True)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--execute', action='store_true')
    modes.add_argument('--check-auth', action='store_true', help='Read-only check of exact synthetic case grants.')
    p.add_argument('--target', type=int, choices=range(1, TOTAL + 1), default=TOTAL,
                   metavar='1..60', help='Cumulative number of completed cases, from the prepared cohort of 60.')
    p.add_argument('--workers', type=int, choices=range(1, 6), default=5)
    p.add_argument('--token-file', type=Path)
    p.add_argument('--login',action='store_true',help='Interactive owner sign-in; ignores stale token environment values.')
    p.add_argument('--login-method',choices=('browser','password'),default='browser',help='Browser reuses the normal SiteWise Google session; password is only for a separate SiteWise email/password account.')
    args = p.parse_args()
    if not PLAN.is_file():
        p.error(f'Prepared runtime plan not found: {PLAN}')
    plan = json.loads(PLAN.read_text(encoding='utf-8-sig'))
    for k in ('run_id', 'campaign_id', 'release_id', 'manifest_hash'):
        if getattr(args, k) != plan.get(k):
            p.error('Prepared synthetic binding mismatch: ' + k)
    cases = plan['cases']
    if (len(cases) != TOTAL or len({x['respondent_user_id'] for x in cases}) != TOTAL
            or len({x['session_id'] for x in cases}) != TOTAL
            or len({x['case_key'] for x in cases}) != TOTAL):
        p.error('Exactly 60 distinct prepared accounts, sessions and case keys required.')
    if plan.get('origin') != 'SYNTHETIC_TEST' or plan.get('real_reportable') is not False:
        p.error('Synthetic scope required.')
    questions = plan['manifest']['questions']
    if len(questions) != QUESTION_COUNT or len({q['id'] for q in questions}) != QUESTION_COUNT:
        p.error('Exactly 11 distinct prepared questions required.')
    if any(not re.fullmatch(r'[A-Za-z0-9_-]+', x['case_key']) for x in cases):
        p.error('Unsafe prepared case key.')
    if not args.execute and not args.check_auth:
        print('PREPARED: 60 synthetic accounts; 11 questions; no API writes.')
        return

    try:
        token = get_token(args.token_file,args.login,args.login_method)
    except (ValueError, OSError) as exc:
        p.error(str(exc))

    base = '/api/v1/cq/developer-imports/' + args.run_id
    # No redirects, ambient proxy credentials, or alternate remote hosts.
    with httpx.Client(base_url=BASE_URL, headers={'Authorization': 'Bearer ' + token},
                      timeout=120, follow_redirects=False, trust_env=False) as client:
        def request(path, body=None):
            r = client.get(path) if body is None else client.post(path, json=body)
            if not r.is_success:
                try:
                    detail = r.json().get('detail', {})
                    code = detail.get('code', 'UNKNOWN') if isinstance(detail, dict) else str(detail)[:180]
                except (ValueError, AttributeError):
                    code = 'NON_JSON_RESPONSE'
                raise RuntimeError(f'API refused {r.status_code} at {path}: {code}')
            return r.json()

        identity=request('/api/v1/auth/me')
        if (identity.get('user_id')!=plan['owner_user_id'] or identity.get('account_status')!='active'):
            raise RuntimeError('The authenticated account is not the active owner of this prepared synthetic run. No answers submitted.')
        print('AUTHENTICATED: active prepared-run owner verified through /api/v1/auth/me. Token is not displayed or saved.')
        grant_data = request(base + '/cases')
        if grant_data.get('origin') != 'SYNTHETIC_TEST' or grant_data.get('real_reportable') is not False:
            raise RuntimeError('Synthetic case grant scope mismatch.')
        granted = {x['session_id'] for x in grant_data['cases']}
        if any(x['session_id'] not in granted for x in cases):
            raise RuntimeError('Exact synthetic case grant missing.')
        if args.check_auth:
            print('AUTH OK: all 60 prepared synthetic sessions are granted. No API writes.')
            return

        out = PLAN.parent / 'http_execution'
        out.mkdir(exist_ok=True)

        def verify_view(view, case):
            if (view.get('session_id'), view.get('campaign_id'), view.get('release_id'), view.get('manifest_hash')) != (
                    case['session_id'], args.campaign_id, args.release_id, args.manifest_hash):
                raise RuntimeError('Session binding mismatch.')
            if (view.get('origin') != 'SYNTHETIC_TEST' or view.get('real_reportable') is not False
                    or view.get('production_fielding_authorized') is not False):
                raise RuntimeError('Synthetic scope mismatch.')
            current_questions = view['manifest']['questions']
            if len(current_questions) != QUESTION_COUNT or {q['id'] for q in current_questions} != {q['id'] for q in questions}:
                raise RuntimeError('Question pool differs from the prepared 11 questions.')
            if view['status'] == 'SUBMITTED' and not view.get('receipt'):
                raise RuntimeError('Submission receipt missing.')
            return view

        def read_case(case):
            return verify_view(request(base + '/sessions/' + case['session_id']), case)

        def checkpoint(count):
            cutoff = datetime.now(timezone.utc).isoformat()
            results = []
            for q in questions:
                # These two routes are retained from the supplied local script.
                s = request(base + '/measurements', {
                    'campaign_id': args.campaign_id, 'assessment_id': plan['assessment_id'],
                    'question_id': q['id'], 'cutoff': cutoff})
                chart = request('/api/v1/cq/assessments/' + plan['assessment_id'] + '/campaigns/'
                                + args.campaign_id + '/measurements/' + s['id'] + '/chart')
                results.append({'snapshot': s, 'chart': chart})
            (out / f'checkpoint_{count:02}.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
            print(f'Checkpoint {count}: {len(results)} measurements/charts retrieved.', flush=True)

        def drive(case):
            path = base + '/sessions/' + case['session_id']
            view = read_case(case)

            def op(name, **extra):
                nonlocal view
                view = verify_view(request(path + '/' + name, {
                    'expected_revision': view['revision'], 'manifest_hash': args.manifest_hash, **extra}), case)

            if view['status'] != 'SUBMITTED':
                if view['status'] != 'ACTIVE':
                    raise RuntimeError(f"Unexpected session status: {view['status']}")
                if not view['consented']:
                    op('consent', request_id=str(uuid4()), consented=True,
                       consent_version=view['manifest']['consent_version'])
                for _ in range(QUESTION_COUNT + 1):
                    if view['can_submit']:
                        break
                    slot = view.get('next_slot_id')
                    if not slot:
                        raise RuntimeError('Unexpected routing stall or stimulus requirement.')
                    if slot not in case['answers']:
                        raise RuntimeError('Prepared answer missing for current slot: ' + slot)
                    op('presentations')
                    presentation = view['presentation']
                    if presentation.get('slot_id') != slot:
                        raise RuntimeError('Unexpected presentation slot.')
                    display = presentation['display_id']
                    op('rendered', display_id=display)
                    op('answers', request_id=str(uuid4()), display_id=display, slot_id=slot,
                       value=case['answers'][slot])
                if not view['can_submit']:
                    raise RuntimeError('Questionnaire did not terminate.')
                op('submit', request_id=str(uuid4()))
            if view['status'] != 'SUBMITTED' or not view.get('receipt'):
                raise RuntimeError('Submission receipt missing.')
            (out / (case['case_key'] + '.json')).write_text(json.dumps(view, indent=2), encoding='utf-8')
            print(case['case_key'] + ' SUBMITTED', flush=True)

        # Read actual session identities instead of assuming the first N cases completed.
        pending = []
        for case in cases:
            if read_case(case)['status'] != 'SUBMITTED':
                pending.append(case)
        completed = TOTAL - len(pending)
        print(f'Already completed: {completed}/{TOTAL}; requested cumulative target: {args.target}', flush=True)
        if completed > args.target:
            raise RuntimeError('Existing completions exceed requested target; no sessions will be reset.')
        if completed == 0 and not (out / 'checkpoint_00.json').exists():
            checkpoint(0)
        if completed == args.target:
            checkpoint(completed)
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                while completed < args.target:
                    next_count = min(args.target, ((completed // 20) + 1) * 20)
                    batch = pending[:next_count - completed]
                    list(pool.map(drive, batch))
                    # Confirm actual backend state before reporting any progress.
                    pending = [case for case in cases if read_case(case)['status'] != 'SUBMITTED']
                    completed = TOTAL - len(pending)
                    if completed != next_count:
                        raise RuntimeError('Actual completion count differs from the checkpoint target.')
                    checkpoint(completed)
        print(f'{completed} synthetic submissions verified. Production report admission remains held.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f'STOPPED: {exc}', file=sys.stderr)
        sys.exit(1)
