"""Optional synthetic receipt ledger; not part of the Loom application."""
import sqlite3
from contextlib import closing


class SimulatedBeforeCommit(Exception):
    """A proof-only fault, raised after inserts and before committing."""


def reconcile(read_reviewer_page, ledger, *, fail_before_commit=False):
    """Accept a fresh role-checked page and commit only approved application IDs."""
    rows = read_reviewer_page()
    if not isinstance(rows, list):
        raise ValueError("Expected a page of applications")
    approved = set()
    for row in rows:
        if type(row.get("docstatus")) is int and row["docstatus"] == 1:
            identity = row["id"]
            if not isinstance(identity, str) or not identity or len(identity) > 200:
                raise ValueError("Expected a stable application ID")
            approved.add(identity)

    with closing(sqlite3.connect(ledger, timeout=3)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS receipt (application_id TEXT PRIMARY KEY NOT NULL)")
        before = db.total_changes
        db.executemany("INSERT OR IGNORE INTO receipt VALUES (?)", ((key,) for key in sorted(approved)))
        added = db.total_changes - before
        if fail_before_commit:
            raise SimulatedBeforeCommit()
        return added


def receipt_ids(ledger):
    """Inspect the private synthetic test ledger, not the app database."""
    with closing(sqlite3.connect(ledger)) as db:
        return {key for key, in db.execute("SELECT application_id FROM receipt")}
