"""Argument schemas for built-in tool calls."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from config import (
    DEFAULT_HISTORY_READ_LIMIT,
    MAX_SKILL_DESCRIPTION_CHARS,
    MAX_SKILL_INSTRUCTION_CHARS,
    MAX_SKILL_NAME_CHARS,
)
from plan_limits import (
    PLAN_MAX_CITATION_CHARS,
    PLAN_MAX_CITATIONS,
    PLAN_MAX_GOAL_CHARS,
    PLAN_MAX_REFERENCE_CHARS,
    PLAN_MAX_STEP_DEPENDENCIES,
    PLAN_MAX_STEP_DESCRIPTION_CHARS,
    PLAN_MAX_STEP_ID_CHARS,
    PLAN_MAX_STEPS,
    PLAN_MAX_TEXT_ITEMS,
)


class ReadFileInput(BaseModel):
    file_path: str = Field(
        ..., description="Path to the file to read relative to workspace."
    )
    offset: int = Field(
        0,
        ge=0,
        description="Zero-based starting line number for paged reads.",
    )
    limit: int | None = Field(
        None,
        ge=1,
        description="Maximum number of lines to return (omit for all).",
    )


class EditFileInput(BaseModel):
    file_path: str = Field(..., description="Path to the file to create or overwrite.")
    content: str = Field(..., description="Full text content to write into the file.")


class RunSubagentInput(BaseModel):
    task: str = Field(
        ..., min_length=1, description="Task for the subagent to complete."
    )
    allowed_tools: list[str] | None = Field(
        default=None,
        description="Optional allowlist of tool names the subagent may use.",
    )
    max_iterations: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of agent loop iterations for the subagent.",
    )


class RunShellInput(BaseModel):
    command: str = Field(..., description="Shell command string to execute.")
    timeout: int | None = Field(
        None,
        ge=1,
        description="Per-call timeout in seconds (clamped to the configured maximum).",
    )


class StartBackgroundProcessInput(BaseModel):
    command: str = Field(..., description="Shell command to run in the background.")
    timeout: int | None = Field(
        None,
        ge=1,
        description=(
            "Maximum run time in seconds before the process is stopped "
            "(capped at 3600; defaults to the configured shell timeout)."
        ),
    )


class BackgroundProcessIdInput(BaseModel):
    process_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Identifier of the background process.",
    )


class ListBackgroundProcessesInput(BaseModel):
    pass


class WebSearchInput(BaseModel):
    query: str = Field(..., description="Search query string.")


class GetWeatherInput(BaseModel):
    location: str | None = Field(
        default=None,
        max_length=200,
        description=(
            "Place name such as 'Paris' or 'Chennai, India'. Omit to use the "
            "current location (Local sessions only)."
        ),
    )
    date: str | None = Field(
        default=None,
        description=(
            "First day as YYYY-MM-DD; defaults to today. Past dates return "
            "history; up to 16 days ahead returns a forecast."
        ),
    )
    time: str | None = Field(
        default=None,
        description="Optional 24-hour HH:MM to also report that hour's conditions.",
    )
    days: int = Field(
        default=1,
        ge=1,
        le=16,
        description="Number of consecutive days from date (1-16); use 7 for a week.",
    )


class ListDirInput(BaseModel):
    dir_path: str = Field(default=".", description="Directory path to list files from.")


class SearchWorkspaceFilesInput(BaseModel):
    pattern: str = Field(
        ...,
        min_length=1,
        max_length=256,
        description="Workspace-relative glob pattern such as '**/*.py' or '*.toml'.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Directory to start the search from."
    )
    limit: int = Field(
        default=100,
        ge=1,
        le=200,
        description="Maximum number of matching paths to return.",
    )


class SearchWorkspaceTextInput(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Literal text to search for in file contents.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Directory to start the search from."
    )
    pattern: str = Field(
        default="*",
        min_length=1,
        max_length=256,
        description="Glob pattern to filter which files are searched.",
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=100,
        description="Maximum number of matching lines to return.",
    )


class SearchWorkspaceSymbolsInput(BaseModel):
    symbol: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Exact case-insensitive symbol name to locate in source declarations.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Directory to start the search from."
    )
    pattern: str = Field(
        default="*",
        min_length=1,
        max_length=256,
        description="Workspace-relative glob, for example '**/*.py'.",
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=200,
        description="Maximum number of matching symbols to return.",
    )


class PreviewWorkspacePatchInput(BaseModel):
    file_path: str = Field(
        ..., max_length=1024, description="Path to the file to patch."
    )
    old_text: str = Field(
        ...,
        min_length=1,
        max_length=50_000,
        description="Exact text to find and replace.",
    )
    new_text: str = Field(..., max_length=50_000, description="Replacement text.")


class ApplyWorkspacePatchInput(PreviewWorkspacePatchInput):
    pass


class RenameWorkspaceFileInput(BaseModel):
    source_path: str = Field(
        ...,
        min_length=1,
        max_length=1024,
        description="Existing file path to rename or move.",
    )
    destination_path: str = Field(
        ..., min_length=1, max_length=1024, description="New file path."
    )


class DeleteWorkspaceFileInput(BaseModel):
    file_path: str = Field(
        ..., min_length=1, max_length=1024, description="Path to the file to delete."
    )


class CreateGitBranchInput(BaseModel):
    branch_name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Name of the new branch to create.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Repository directory."
    )


class StageGitChangesInput(BaseModel):
    paths: list[str] = Field(
        default_factory=lambda: ["."],
        description="File paths to stage; defaults to the whole workspace.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Repository directory."
    )


class CommitGitChangesInput(BaseModel):
    message: str = Field(
        ..., min_length=1, max_length=4096, description="Commit message."
    )
    directory: str = Field(
        default=".", max_length=1024, description="Repository directory."
    )


class CreatePullRequestInput(BaseModel):
    title: str = Field(
        ..., min_length=1, max_length=255, description="Pull request title."
    )
    body: str = Field(
        default="", max_length=10000, description="Pull request description body."
    )
    base: str | None = Field(
        default=None,
        max_length=255,
        description="Base branch to merge into; defaults to the repository default.",
    )
    directory: str = Field(
        default=".", max_length=1024, description="Repository directory."
    )


class InspectWorkspaceGitInput(BaseModel):
    action: Literal["status", "diff", "log", "branches"] = Field(
        ..., description="Git inspection action to perform."
    )
    directory: str = Field(
        default=".", max_length=1024, description="Repository directory."
    )


class FetchWebpageInput(BaseModel):
    url: str = Field(..., description="HTTP or HTTPS URL to fetch content from.")
    offset: int = Field(
        0,
        ge=0,
        description="Zero-based character offset into the cleaned page text.",
    )
    length: int | None = Field(
        None,
        ge=1,
        description="Maximum number of characters to return (omit for all).",
    )


class DownloadWebFileInput(BaseModel):
    url: str = Field(..., description="URL of file to download.")
    save_path: str = Field(
        ..., description="Destination file path inside the workspace."
    )


class ReadSqliteHistoryInput(BaseModel):
    limit: int = Field(
        default=DEFAULT_HISTORY_READ_LIMIT,
        ge=1,
        le=500,
        description="Number of recent chat history messages to read (1-500).",
    )


class DeleteSqliteHistoryInput(BaseModel):
    session_id: str | None = Field(
        default=None,
        description="Specific session ID to delete, or leave empty/all to wipe.",
    )


class SearchSqliteHistoryInput(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description="Literal text to search in locally stored messages and summaries.",
    )
    session_id: str | None = Field(
        default=None,
        max_length=200,
        description="Optionally restrict results to one session.",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of matching messages to return.",
    )


class DeleteSqliteHistoryEntryInput(BaseModel):
    entry_id: int = Field(
        ..., ge=1, description="Entry ID returned by local history search."
    )
    session_id: str = Field(
        ..., min_length=1, max_length=200, description="Session containing the entry."
    )


ResearchReference = Annotated[
    str, StringConstraints(min_length=1, max_length=PLAN_MAX_REFERENCE_CHARS)
]


class TaskPlanStepInput(BaseModel):
    step_id: str = Field(
        ...,
        min_length=1,
        max_length=PLAN_MAX_STEP_ID_CHARS,
        description="Unique identifier for the step.",
    )
    description: str = Field(
        ...,
        min_length=1,
        max_length=PLAN_MAX_STEP_DESCRIPTION_CHARS,
        description="What the step accomplishes.",
    )
    dependencies: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_STEP_DEPENDENCIES,
        description="IDs of steps that must complete first.",
    )
    validation: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Checks that confirm the step.",
    )
    proof: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Evidence or artifacts produced.",
    )
    risks: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Known risks for the step.",
    )
    edge_cases: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Edge cases to handle.",
    )


class TaskPlanInput(BaseModel):
    """Fields shared by plan creation and revision; limits live in plan_limits."""

    goal: str = Field(
        ...,
        min_length=1,
        max_length=PLAN_MAX_GOAL_CHARS,
        description="Overall objective of the task.",
    )
    task_type: Literal["research", "coding", "other"] = Field(
        ..., description="Category of the task."
    )
    steps: list[TaskPlanStepInput] = Field(
        ...,
        min_length=1,
        max_length=PLAN_MAX_STEPS,
        description="Ordered steps to complete the task.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Assumptions the plan relies on.",
    )
    constraints: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Constraints the plan must respect.",
    )
    research_questions: list[str] = Field(
        default_factory=list,
        max_length=PLAN_MAX_TEXT_ITEMS,
        description="Open questions to investigate.",
    )
    research_references: list[ResearchReference] = Field(
        default_factory=list,
        max_length=PLAN_MAX_CITATIONS,
        description="Runtime-injected citations from consented planning searches; do not invent.",
    )

    @field_validator("research_references")
    @classmethod
    def _check_citation_budget(cls, references: list[str]) -> list[str]:
        if sum(len(reference) for reference in references) > PLAN_MAX_CITATION_CHARS:
            raise ValueError(
                "Research citations exceed the "
                f"{PLAN_MAX_CITATION_CHARS}-character plan budget."
            )
        return references


class CreateTaskPlanInput(TaskPlanInput):
    pass


class ReadTableSchemaInput(BaseModel):
    table_name: Literal[
        "agent_tasks",
        "agent_plan_revisions",
        "agent_todo_steps",
        "agent_task_events",
        "chat_history",
        "agent_learned_items",
        "agent_learning_settings",
    ]


class InspectTaskPlanInput(BaseModel):
    task_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Omit to inspect the active task plan.",
    )


class UpdateTodoStepInput(BaseModel):
    step_id: str = Field(
        ..., min_length=1, max_length=64, description="ID of the step to update."
    )
    status: Literal["pending", "in_progress", "blocked", "reported_done"] = Field(
        ..., description="New status for the step."
    )
    evidence: str = Field(
        default="",
        max_length=2000,
        description="Supporting evidence for the status change.",
    )


class ReviseTaskPlanInput(TaskPlanInput):
    expected_revision: int = Field(
        ..., ge=1, description="Revision number the revision is based on."
    )


class CreateSkillInput(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=MAX_SKILL_NAME_CHARS,
        description="Short skill title or slug, for example 'Python testing'.",
    )
    description: str = Field(
        ...,
        min_length=1,
        max_length=MAX_SKILL_DESCRIPTION_CHARS,
        description="When this skill should be used and what it specializes in.",
    )
    instructions: str = Field(
        ...,
        min_length=1,
        max_length=MAX_SKILL_INSTRUCTION_CHARS,
        description="Markdown instructions for the skill, based only on the user's request and relevant context.",
    )


class AskUserInput(BaseModel):
    question: str = Field(
        ..., min_length=1, max_length=2000, description="Question to ask the user."
    )
    options: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Optional predefined answer choices.",
    )


_ISO_EXAMPLE = "Use ISO 8601, for example 2026-12-20 or 2026-12-20T09:00."


class CreatePersonalTodoInput(BaseModel):
    title: str = Field(
        ..., min_length=1, max_length=200, description="Short todo title."
    )
    due_date: str | None = Field(
        default=None, max_length=40, description="Optional due date. " + _ISO_EXAMPLE
    )
    notes: str = Field(default="", max_length=2000, description="Optional details.")


class ListPersonalTodosInput(BaseModel):
    status: Literal["open", "done", "all"] = Field(
        default="open", description="Which todos to list."
    )
    limit: int = Field(default=50, ge=1, le=200, description="Maximum rows to return.")


class UpdatePersonalTodoInput(BaseModel):
    todo_id: int = Field(..., ge=1, description="ID returned when the todo was saved.")
    title: str | None = Field(default=None, max_length=200, description="New title.")
    due_date: str | None = Field(
        default=None, max_length=40, description="New due date. " + _ISO_EXAMPLE
    )
    notes: str | None = Field(default=None, max_length=2000, description="New notes.")
    status: Literal["open", "done"] | None = Field(
        default=None, description="Mark the todo done or open again."
    )


class DeletePersonalTodoInput(BaseModel):
    todo_id: int = Field(..., ge=1, description="ID of the todo to delete.")


class CreateCalendarEventInput(BaseModel):
    title: str = Field(
        ..., min_length=1, max_length=200, description="Short event title."
    )
    starts_at: str = Field(
        ..., max_length=40, description="Event start. " + _ISO_EXAMPLE
    )
    ends_at: str | None = Field(
        default=None,
        max_length=40,
        description="Optional end; one hour after the start by default. "
        + _ISO_EXAMPLE,
    )
    location: str = Field(default="", max_length=200, description="Optional place.")
    notes: str = Field(default="", max_length=2000, description="Optional details.")


class ListCalendarEventsInput(BaseModel):
    start_date: str | None = Field(
        default=None,
        max_length=40,
        description="Optional range start. " + _ISO_EXAMPLE,
    )
    end_date: str | None = Field(
        default=None, max_length=40, description="Optional range end. " + _ISO_EXAMPLE
    )
    limit: int = Field(default=50, ge=1, le=200, description="Maximum rows to return.")


class UpdateCalendarEventInput(BaseModel):
    event_id: int = Field(
        ..., ge=1, description="ID returned when the event was saved."
    )
    title: str | None = Field(default=None, max_length=200, description="New title.")
    starts_at: str | None = Field(
        default=None, max_length=40, description="New start. " + _ISO_EXAMPLE
    )
    ends_at: str | None = Field(
        default=None, max_length=40, description="New end. " + _ISO_EXAMPLE
    )
    location: str | None = Field(default=None, max_length=200, description="New place.")
    notes: str | None = Field(default=None, max_length=2000, description="New notes.")


class DeleteCalendarEventInput(BaseModel):
    event_id: int = Field(..., ge=1, description="ID of the event to delete.")


class CreateEmailDraftInput(BaseModel):
    to: str = Field(..., min_length=3, max_length=320, description="Recipient address.")
    subject: str = Field(..., min_length=1, max_length=200, description="Subject line.")
    body: str = Field(
        ..., min_length=1, max_length=10000, description="Plain text body."
    )


class ListEmailDraftsInput(BaseModel):
    limit: int = Field(default=20, ge=1, le=100, description="Maximum drafts to list.")


class SendEmailInput(BaseModel):
    draft_id: int = Field(..., ge=1, description="ID of the saved draft to send.")
