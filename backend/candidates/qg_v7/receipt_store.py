"""Isolated SQLite rehearsal only, never wired to the shared application DB."""
import json
import sqlite3
import uuid

from sitewise.project1.contracts import WorkflowHeld, canonical, digest


class ReceiptStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS receipts (id TEXT PRIMARY KEY, body TEXT NOT NULL, hash TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS decisions (receipt_id TEXT NOT NULL, temp_key TEXT NOT NULL, decision TEXT NOT NULL, PRIMARY KEY(receipt_id,temp_key))')
        self.db.commit()

    def append(self, receipt):
        key = str(uuid.uuid4())
        with self.db:
            self.db.execute('INSERT INTO receipts VALUES (?,?,?)', (key, canonical(receipt), digest(receipt)))
        return key

    def read(self, key, binding):
        row = self.db.execute('SELECT body,hash FROM receipts WHERE id=?', (key,)).fetchone()
        if row is None:
            raise WorkflowHeld('QG_V7_RECEIPT_NOT_FOUND')
        body = json.loads(row[0])
        if digest(body) != row[1] or body['binding'] != binding.model_dump():
            raise WorkflowHeld('QG_V7_RECEIPT_BINDING_OR_DIGEST')
        decisions = dict(self.db.execute('SELECT temp_key,decision FROM decisions WHERE receipt_id=?', (key,)))
        return {'receipt': body, 'decisions': decisions}

    def decide(self, key, temp_key, decision, binding):
        saved = self.read(key, binding)
        if decision not in ('APPROVED', 'REJECTED') or temp_key not in {q['temp_key'] for q in saved['receipt']['output']['generated_questions']}:
            raise WorkflowHeld('QG_V7_DECISION_INVALID')
        if temp_key in saved['decisions']:
            raise WorkflowHeld('QG_V7_DECISION_IMMUTABLE')
        with self.db:
            self.db.execute('INSERT INTO decisions VALUES (?,?,?)', (key, temp_key, decision))
        return self.read(key, binding)
