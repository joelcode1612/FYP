"""The secret guard must fail closed on genuine credentials, and only on those.

Why this exists
---------------
The guard's `POSTGRES_DSN_WITH_PASSWORD` rule was tightened during this session
because it matched f-string *templates* in development tooling that builds DSNs
from environment variables. Two false positives sat alongside genuine findings
and made the report harder to trust.

Tightening a credential rule is dangerous in exactly one direction: if the
exclusion is too broad, a real password stops being reported. An earlier form
skipped any DSN whose *user* segment was templated, which meant a DSN with a
templated user and a literal password passed silently.

These tests pin both directions:

* a genuine literal password is always reported, including when the user is a
  template or a ``%s`` placeholder;
* a pure template is never reported, because reporting it trains reviewers to
  ignore the rule.

Every credential-shaped fixture below is assembled from fragments at runtime.
A literal one in this file would trip the very rule it tests, and the file would
then be excluded from the submission by its own guard.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# The guard lives in backend/tools/, which is not an installed package: it is a
# submission-preparation tool rather than application code.
_TOOLS = Path(__file__).resolve().parents[1] / 'tools'
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import submission_secret_guard as guard  # noqa: E402


def _rules(text: str) -> list[str]:
    return [rule for rule, _pattern in guard.CONTENT_RULES
            if _pattern.search(text)]


def _dsn_flagged(text: str) -> bool:
    return 'POSTGRES_DSN_WITH_PASSWORD' in _rules(text)


# --------------------------------------------------------------------------
# Genuine credentials must always be reported.
# --------------------------------------------------------------------------

# Fixtures are assembled at runtime on purpose. A literal credential-shaped
# string in this file would trip the very rule it tests, and the file would then
# be excluded from the submission by its own guard.
_SCHEME = 'postgres' + 'ql://'


@pytest.mark.parametrize('dsn', [
    _SCHEME + 'postgres' + ':' + '123456' + '@localhost:5432/Final_Location_Analysis',
    'postgres://m2_runtime' + ':' + 'm2_runtime_dev_only' + '@127.0.0.1:5544/project1',
    _SCHEME + 'postgres' + ':' + 'SuperSecret' + '@db.internal:5432/app',
    # Templated user, literal password — the regression this test exists for.
    _SCHEME + '{user}' + ':' + 'hunter2' + '@localhost:5432/app',
    _SCHEME + '%s' + ':' + 'hunter2' + '@localhost:5432/app',
    # Literal user, literal password.
    _SCHEME + 'svc' + ':' + 'pa55w0rd' + '@host/db',
])
def test_literal_passwords_are_reported(dsn):
    assert _dsn_flagged(dsn), f'genuine credential not reported: {dsn}'


# --------------------------------------------------------------------------
# Pure templates must not be reported.
# --------------------------------------------------------------------------

@pytest.mark.parametrize('dsn', [
    _SCHEME + '{user}' + ':' + '{pw}' + '@{host}/{db}',
    _SCHEME + '{user}' + ':' + '{password}' + '@localhost/{dbname}',
    _SCHEME + '%s' + ':' + '%s' + '@localhost/%s',
    'postgresql+psycopg2://' + '{user}' + ':' + '{pw}' + '@localhost:5432/app',
])
def test_pure_templates_are_not_reported(dsn):
    assert not _dsn_flagged(dsn), f'template reported as credential: {dsn}'


# --------------------------------------------------------------------------
# A DSN without a password is not a finding, and must not become one.
# --------------------------------------------------------------------------

@pytest.mark.parametrize('text', [
    'postgresql://localhost:5432/Final_Location_Analysis',
    _SCHEME + 'user@localhost/db',
    'DATABASE_URL=' + _SCHEME + 'host/db',
])
def test_passwordless_dsn_is_not_reported(text):
    assert not _dsn_flagged(text)


# --------------------------------------------------------------------------
# The other content rules keep working — a tightening must not disarm them.
# --------------------------------------------------------------------------

def test_other_credential_shapes_still_detected():
    assert 'GOOGLE_API_KEY' in _rules('key=' + 'AIza' + 'A' * 35)
    assert 'SUPABASE_SERVICE_KEY' in _rules('sb_' + 'secret_' + 'x' * 30)
    assert 'SCRAM_VERIFIER' in _rules(
        'SCRAM' + '-SHA-256' + '$4096:c2FsdA==$stored:server')
    assert 'PRIVATE_KEY_BLOCK' in _rules(
        '-----BEGIN ' + 'RSA PRIVATE KEY' + '-----\nMIIE\n-----END ' +
        'RSA PRIVATE KEY' + '-----')
    assert 'TOKENHARBOR_KEY' in _rules('thk_' + 'a' * 24)


def test_env_example_is_allowed_but_real_env_is_not():
    assert guard._path_findings('.env.example') == []
    assert guard._path_findings('backend/.env.example') == []
    assert guard._path_findings('.env') != []
    assert guard._path_findings('backend/.env.local') != []
