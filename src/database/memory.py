"""SQLite-backed conversation history and episodic memory."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any
    import sqlite3
    import threading
    from contextlib import AbstractContextManager
    from collections.abc import Callable

from .connection import ConnectionMixin
from .conversations import ConversationMixin
from .episodes import EpisodeMixin
from .learning import LearningMixin
from .maintenance import MaintenanceMixin
from .missions import MissionMixin
from .provider_records import ProviderRecordMixin
from .skills import SkillMixin
from .task_actions import TaskActionMixin
from .tasks import TaskMixin


class PersistentMemory(
    ConnectionMixin,
    TaskMixin,
    TaskActionMixin,
    LearningMixin,
    ConversationMixin,
    EpisodeMixin,
    SkillMixin,
    MaintenanceMixin,
    MissionMixin,
    ProviderRecordMixin,
):
    """SQLite-backed store for conversations, tasks, learning and episodes."""

    SCHEMA_TABLE_ALLOWLIST = {
        "chat_history",
        "agent_tasks",
        "agent_plan_revisions",
        "agent_todo_steps",
        "agent_task_events",
        "agent_task_leases",
        "agent_task_actions",
        "agent_learned_items",
        "agent_learning_settings",
        "session_providers",
        "missions",
        "mission_events",
    }
