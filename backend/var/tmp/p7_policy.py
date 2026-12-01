import os, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
_ASSIGN=re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')
for line in (ROOT/'var'/'e2e'/'pg18'/'app_pg18.env').read_text(encoding='utf-8').splitlines():
    m=_ASSIGN.match(line.strip())
    if m: os.environ[m.group(1)]=m.group(2)
sys.path.insert(0,str(ROOT/'src'))
from sitewise.core import config as core_config
s=core_config.settings
print("env PROJECT1_BDJ_POLICY =", repr(os.environ.get('PROJECT1_BDJ_POLICY')))
print("hasattr project1_bdj_policy =", hasattr(s,'project1_bdj_policy'))
print("getattr =", repr(getattr(s,'project1_bdj_policy','<absent>')))
print("hasattr bdj_policy =", hasattr(s,'bdj_policy'), repr(getattr(s,'bdj_policy','<absent>')))
print("settings type =", type(s))
try:
    from sitewise.project1 import bdj_policy
    print("active() =", bdj_policy.active())
except Exception as exc:
    print("active() raised:", type(exc).__name__, exc)
