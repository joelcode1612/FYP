"""CP-01: effective runtime configuration inventory.

Reads the two configuration sources the deployment actually uses, compares every
declared Pydantic field against its source default, and prints one row per
setting. Secrets are redacted; nothing here writes to any database or file.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, 'src')

from sitewise.core.config import Settings

BACKEND = Path(__file__).resolve().parents[2]
SOURCES = [
    ('backend/.env', BACKEND / '.env'),
    ('pg18/app_pg18.env', BACKEND / 'var/e2e/pg18/app_pg18.env'),
]

SECRET_HINTS = ('KEY', 'SECRET', 'PASSWORD', 'TOKEN', 'DSN', 'URL')


def redact(name: str, value: str) -> str:
    upper = name.upper()
    if any(h in upper for h in ('API_KEY', 'SECRET', 'PASSWORD', 'JWT')):
        return f'<redacted len={len(value)}>' if value else '<empty>'
    if 'DATABASE_URL' in upper or upper.endswith('_DSN'):
        # Keep host/db so a wrong-database deployment is visible; drop creds.
        m = re.sub(r'://[^@/]*@', '://<redacted>@', value)
        return m
    return value


def parse(path: Path) -> dict:
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].strip()
        if '=' not in line:
            continue
        key, _, val = line.partition('=')
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def norm(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    return str(value)


sources = {label: {k.upper(): v for k, v in parse(path).items()}
           for label, path in SOURCES}
merged = {}
for label, _ in SOURCES:
    merged.update(sources[label])

print(f'{"SETTING":<46}{"SOURCE":<20}{"EFFECTIVE":<26}DEFAULT')
print('-' * 130)
rows = []
for name, field in Settings.model_fields.items():
    key = name.upper()
    default = field.default
    if default is None:
        default = '<required>' if field.is_required() else ''
    effective = merged.get(key)
    source = ''
    if effective is not None:
        for label, _ in SOURCES:
            if key in sources[label]:
                source = label
                break
    else:
        effective = norm(default) if default != '<required>' else '<MISSING>'
        source = '(default)'
    differs = effective != norm(default)
    rows.append((name, source, effective, norm(default), differs))

for name, source, effective, default, differs in rows:
    mark = '*' if differs else ' '
    print(f'{mark}{name:<45}{source:<20}{redact(name, effective)[:25]:<26}{default[:40]}')

print()
print('* = effective value differs from the source default')
print(f'declared={len(rows)} from-env={sum(1 for r in rows if r[1] != "(default)")}')
print()
print('--- keys present in env but NOT declared (ignored by Settings) ---')
declared = {n.upper() for n in Settings.model_fields}
for key in sorted(merged):
    if key not in declared:
        print(f'  {key} = {redact(key, merged[key])[:60]}')
