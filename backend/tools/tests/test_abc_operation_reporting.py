"""Local safety checks; no database, subprocess or provider execution."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import cp_abc_infrastructure as runner


def test_stream_hash_never_reads_whole_file(tmp_path,monkeypatch):
    path=tmp_path/'dump';data=b'01234567'*300000;path.write_bytes(data)
    def refused(*args):raise AssertionError('Whole-file read is forbidden')
    monkeypatch.setattr(Path,'read_bytes',refused)
    assert runner.file_sha256(path)==hashlib.sha256(data).hexdigest()


def test_checkpoint_is_durable_and_visible(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(runner,'REPORTS',tmp_path)
    result={'applied_scopes':['A']}
    runner.checkpoint(result,'APPLY_A','COMMITTED')
    saved=json.loads((tmp_path/'ABC_INFRASTRUCTURE_RESULT.json').read_text())
    assert saved['applied_scopes']==['A']
    assert saved['operation_state']=='COMMITTED'
    assert 'APPLY_A: COMMITTED' in capsys.readouterr().out


def test_reviewed_sql_unchanged():
    assert set(runner.check_hashes())=={'A','B','C','C_ROLLBACK'}
