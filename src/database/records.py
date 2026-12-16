"""Shared row helpers for the SQLite mixins."""

from __future__ import annotations

import logging
from typing import Any

_LOGGER = logging.getLogger("private_agent.database.memory")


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


def assemble_task_record(
    memory: Any,
    task: tuple,
    plan: tuple | None,
    steps: list[tuple],
) -> dict:
    """Build a task dict from its row, current plan row and step rows."""
    task_id = task[0]
    revision = task[5]
    if plan is None:
        _LOGGER.warning(
            "Missing saved task plan id=%s revision=%s",
            task_id,
            revision,
        )
        raise ValueError(f"Saved task plan {task_id} revision {revision} is missing.")
    plan_data = memory._decode_task_plan(plan[1], task_id, revision)
    step_details = {item["step_id"]: item for item in plan_data.get("steps", [])}
    return {
        "task_id": task_id,
        "session_id": task[1],
        "goal": task[2],
        "task_type": task[3],
        "status": task[4],
        "revision": revision,
        "approved_revision": task[6],
        "approved_digest": task[7],
        "approved_scope": task[8],
        "created_at": task[9],
        "updated_at": task[10],
        "checkpoint_at": task[11],
        "user_rating": task[12],
        "resume_capsule": memory._decode_resume_capsule(task[13], task_id),
        "validation_revision": task[14],
        "validation_evidence": task[15],
        "digest": plan[0],
        "plan": plan_data,
        "plan_created_at": plan[2],
        "steps": [
            {
                "step_id": step[0],
                "position": step[1],
                "description": step[2],
                "status": step[3],
                "evidence": step[4],
                "updated_at": step[5],
                **{
                    key: value
                    for key, value in step_details.get(step[0], {}).items()
                    if key not in {"step_id", "description"}
                },
            }
            for step in steps
        ],
    }
