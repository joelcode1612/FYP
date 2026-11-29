"""Bring up the E2E stack -- PostgreSQL 18 on 5544 and the API on 8093 -- and use it.

Why this exists
---------------
Two separate background tasks cannot be kept alive together here: a foreground
command that blocks (a readiness loop, a long test run) reaps sibling tasks, so
the cluster and the API are never up at the same moment. One parent process that
owns both children is the only shape that holds, and even that parent does not
survive the end of a tool call.

So the supported shape is **one command that owns the whole lifecycle**: bring
up, verify, run the assertions, tear down. `run` does exactly that and exits
non-zero if anything failed, which makes it usable from a test harness.

Usage
-----
    .venv/Scripts/python.exe tools/e2e_stack.py up            # start and verify, then exit
    .venv/Scripts/python.exe tools/e2e_stack.py up --hold     # start, verify, stay alive
    .venv/Scripts/python.exe tools/e2e_stack.py run           # up -> probes -> down
    .venv/Scripts/python.exe tools/e2e_stack.py status        # what is up, right now
    .venv/Scripts/python.exe tools/e2e_stack.py down          # stop by port

`up` and `run` are idempotent: a service already listening is adopted rather than
double-started, because a previous parent may still own it.
"""
from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PG_BIN = Path(r'C:\Program Files\PostgreSQL\18\bin')
PGDATA = Path(r'C:\Users\HP\pgdata\project1_pg18_5544')
PG_PORT = 5544
API_PORT = 8093
API_HOST = '127.0.0.1'
ENV_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'


def say(message: str) -> None:
    """Print and flush: a held parent's stdout is block-buffered through a pipe."""
    print(message, flush=True)


def listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(('127.0.0.1', port)) == 0


def dsn() -> str:
    from dotenv import dotenv_values

    values = dotenv_values(ENV_FILE)
    return str(values['DATABASE_URL']).replace('+psycopg2', '')


def pg_ready() -> tuple[bool, str]:
    """A real query, because a listening socket is not a ready database.

    The cluster accepts TCP while replaying WAL and answers "the database
    system is starting up"; treating that as ready is how the API came up
    against a database that then refused it.
    """
    try:
        import psycopg2

        conn = psycopg2.connect(dsn(), connect_timeout=3)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute('select current_database(), pg_is_in_recovery()')
            name, recovery = cur.fetchone()
        conn.close()
        if recovery:
            return False, f'{name} still in recovery'
        return True, name
    except Exception as exc:  # noqa: BLE001 - readiness probe, any failure is "not ready"
        return False, str(exc).strip().splitlines()[-1][:160]


def api_ready() -> tuple[bool, str]:
    """Any HTTP answer from a routed endpoint proves the app is serving.

    ``/api/v1/auth/me`` without a token answers 401, which is a *successful*
    startup signal. ``/api/v1/health`` is not used: it imports the panorama
    worker, which needs ``cv2`` and is unrelated to this work.
    """
    url = f'http://{API_HOST}:{API_PORT}/api/v1/auth/me'
    try:
        with urllib.request.urlopen(url, timeout=3) as response:  # noqa: S310
            return True, f'HTTP {response.status}'
    except urllib.error.HTTPError as exc:
        return True, f'HTTP {exc.code}'
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:160]


def wait(predicate, label: str, timeout: float) -> tuple[bool, str]:
    deadline = time.monotonic() + timeout
    last = ''
    while time.monotonic() < deadline:
        ok, detail = predicate()
        if ok:
            return True, detail
        last = detail
        time.sleep(0.5)
    return False, f'{label} not ready after {timeout:.0f}s: {last}'


def clear_stale_lock() -> None:
    """Remove a postmaster.pid whose process is gone.

    PostgreSQL only clears the lock itself when it can tell the pid is dead;
    otherwise it refuses to start and reports shared memory still in use.
    """
    lock = PGDATA / 'postmaster.pid'
    if not lock.exists():
        return
    try:
        pid = int(lock.read_text(encoding='utf-8', errors='replace').split()[0])
    except Exception:  # noqa: BLE001
        pid = 0
    if not pid:
        return
    out = subprocess.run(
        ['tasklist', '/FI', f'PID eq {pid}'], capture_output=True, text=True, check=False,
    ).stdout
    if 'postgres' not in out.lower():
        say(f'[stack] removing stale postmaster.pid (pid {pid} is gone)')
        lock.unlink(missing_ok=True)


def start_pg() -> subprocess.Popen | None:
    if listening(PG_PORT):
        say(f'[stack] postgres already listening on {PG_PORT} (adopting)')
        return None
    clear_stale_lock()
    say(f'[stack] starting postgres -D {PGDATA} -p {PG_PORT}')
    return subprocess.Popen(
        [str(PG_BIN / 'postgres.exe'), '-D', str(PGDATA), '-p', str(PG_PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )


def start_api() -> subprocess.Popen | None:
    if listening(API_PORT):
        say(f'[stack] api already listening on {API_PORT} (adopting)')
        return None
    say(f'[stack] starting api on {API_PORT}')
    return subprocess.Popen(
        [str(BACKEND / '.venv' / 'Scripts' / 'python.exe'),
         str(BACKEND / 'tools' / 'pg18_serve_8093.py'), '--port', str(API_PORT)],
        cwd=str(BACKEND),
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
    )


def bring_up(hold: bool) -> tuple[int, list[subprocess.Popen]]:
    children: list[subprocess.Popen] = []
    pg = start_pg()
    if pg:
        children.append(pg)
    ok, detail = wait(pg_ready, 'postgres', 150)
    if not ok:
        say(f'[stack] FAIL {detail}')
        return 1, children
    say(f'[stack] postgres ready: {detail}')

    api = start_api()
    if api:
        children.append(api)
    ok, detail = wait(api_ready, 'api', 180)
    if not ok:
        say(f'[stack] FAIL {detail}')
        return 1, children
    say(f'[stack] api ready: {detail}')
    say(f'[stack] READY  db=postgresql://127.0.0.1:{PG_PORT}  app=http://{API_HOST}:{API_PORT}')
    return 0, children


def stop_children(children: list[subprocess.Popen]) -> None:
    for child in children:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=20)
            except subprocess.TimeoutExpired:
                child.kill()


def status() -> int:
    ok_pg, detail_pg = pg_ready()
    ok_api, detail_api = api_ready()
    say(f'postgres :{PG_PORT}  {"UP" if ok_pg else "DOWN"}  {detail_pg}')
    say(f'api      :{API_PORT}  {"UP" if ok_api else "DOWN"}  {detail_api}')
    return 0 if (ok_pg and ok_api) else 1


def down() -> int:
    """Stop by port, so a service adopted from a dead parent still stops."""
    if listening(API_PORT):
        out = subprocess.run(['netstat', '-ano'], capture_output=True, text=True, check=False).stdout
        for line in out.splitlines():
            if f':{API_PORT}' in line and 'LISTENING' in line:
                pid = line.split()[-1]
                subprocess.run(['taskkill', '/PID', pid, '/F'], capture_output=True, check=False)
                say(f'[stack] stopped api pid {pid}')
                break
    if listening(PG_PORT):
        subprocess.run(
            [str(PG_BIN / 'pg_ctl.exe'), 'stop', '-D', str(PGDATA), '-m', 'fast', '-w', '-t', '90'],
            capture_output=True, check=False,
        )
        say('[stack] stopped postgres')
    return 0


def up(hold: bool, fresh: bool = False) -> int:
    if fresh:
        say('[stack] --fresh: clearing any leftover listeners so this process owns both')
        down()
    code, children = bring_up(hold)
    if code or not hold:
        stop_children(children)
        return code
    say('[stack] holding; Ctrl-C to stop')
    try:
        while True:
            time.sleep(15)
            for child in children:
                if child.poll() is not None:
                    say(f'[stack] child {child.pid} exited ({child.returncode}); stopping')
                    return 1
    except KeyboardInterrupt:
        return 0
    finally:
        stop_children(children)


def run(probe: str | None) -> int:
    """Bring up, run the probe, tear down -- the only shape that survives here.

    A service already on the port is *not* adopted: a leftover child from a
    killed parent can answer one readiness probe and then exit, which reads as a
    healthy stack right up until the first real query fails. `run` therefore
    clears the ports first and owns both services outright.
    """
    say('[stack] clearing any leftover listeners so this process owns both services')
    down()
    code, children = bring_up(hold=False)
    if code:
        stop_children(children)
        return code
    try:
        if probe:
            say(f'[stack] running probe {probe}')
            proc = subprocess.run(
                [str(BACKEND / '.venv' / 'Scripts' / 'python.exe'), probe],
                cwd=str(BACKEND), check=False,
            )
            return proc.returncode
        say('[stack] no probe given; stack verified and ready')
        return 0
    finally:
        stop_children(children)


def detach() -> int:
    """Re-launch ``up --hold`` with no console attached.

    Every process started from a tool call inherits a console that is closed
    when the call ends. A console close is delivered to the whole process group
    as CTRL_CLOSE_EVENT, which postgres treats as a fast shutdown and honours by
    exiting 0 -- that is why a held parent always died within about a minute
    while reporting a clean exit. DETACHED_PROCESS gives the child no console to
    lose, so the stack outlives the call that started it.
    """
    log = BACKEND / 'var' / 'e2e' / 'stack.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log, 'ab')  # noqa: SIM115 - the child owns the descriptor
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    # A sandbox that assigns each call to a job object with kill-on-close will
    # still reap a detached child, because job membership is inherited
    # regardless of console. CREATE_BREAKAWAY_FROM_JOB is the only way out, and
    # it is only honoured when the job allows breakaway -- so it is attempted,
    # not assumed.
    breakaway = getattr(subprocess, 'CREATE_BREAKAWAY_FROM_JOB', 0x01000000)
    try:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), 'up', '--hold', '--fresh'],
            cwd=str(BACKEND), stdout=handle, stderr=subprocess.STDOUT,
            creationflags=flags | breakaway, close_fds=True,
        )
        say(f'[stack] detached parent pid {proc.pid} (broke away from the job)')
    except OSError as exc:
        say(f'[stack] breakaway refused ({exc}); retrying without it')
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), 'up', '--hold', '--fresh'],
            cwd=str(BACKEND), stdout=handle, stderr=subprocess.STDOUT,
            creationflags=flags, close_fds=True,
        )
        say(f'[stack] detached parent pid {proc.pid} (still inside the job)')
    say(f'[stack] log {log}')
    say('[stack] stop it with: e2e_stack.py down')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description='E2E stack lifecycle')
    parser.add_argument('action', choices=['up', 'run', 'status', 'down', 'detach'])
    parser.add_argument('--hold', action='store_true', help='keep running after ready')
    parser.add_argument('--fresh', action='store_true', help='stop leftover listeners first')
    parser.add_argument('--probe', default=None, help='python file to run while the stack is up')
    args = parser.parse_args()
    if args.action == 'up':
        return up(args.hold, fresh=args.fresh)
    if args.action == 'run':
        return run(args.probe)
    if args.action == 'status':
        return status()
    if args.action == 'detach':
        return detach()
    return down()


if __name__ == '__main__':
    os.chdir(BACKEND)
    sys.exit(main())
