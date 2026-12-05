"""Shared row helpers for the SQLite mixins."""

from __future__ import annotations


def require_record(record: dict | None, *, kind: str, key: str) -> dict:
    """Return a row that was just written, or fail loudly if it vanished.

    Each writer below inserts or updates a row and then reads it back through a
    getter that returns ``None`` for a missing row.  The callers index the
    returned record straight away, so ``None`` there is already a crash: raise a
    named error instead of returning ``None`` from a method declared to return a
    record.
    """
    if record is None:
        raise RuntimeError(f"{kind} {key!r} is missing right after it was written")
    return record
