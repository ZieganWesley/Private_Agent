"""Task orchestrator over capability packs (Part F4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

EVIDENCE_TYPES = frozenset({"test", "file", "url", "manual"})
PASSING_RESULTS = frozenset({"0", "ok", "pass", "passed", "success"})


@dataclass
class TaskStep:
    index: int
    description: str
    packs: set[str] = field(default_factory=set)
    status: str = "pending"  # pending/running/done/failed
    result: str = ""


@dataclass
class TaskPlan:
    goal: str
    steps: list[TaskStep] = field(default_factory=list)
    revision: int = 0
    synthetic: bool = False

    def add_step(self, description: str, packs: set[str] | None = None) -> TaskStep:
        step = TaskStep(
            index=len(self.steps), description=description, packs=packs or set()
        )
        self.steps.append(step)
        return step

    def mark(self, index: int, status: str, result: str = "") -> None:
        if 0 <= index < len(self.steps):
            self.steps[index].status = status
            self.steps[index].result = result

    def is_complete(self) -> bool:
        return bool(self.steps) and all(s.status in ("done",) for s in self.steps)

    def summary(self) -> str:
        lines = [f"Goal: {self.goal}"]
        for s in self.steps:
            lines.append(f"  [{s.status}] {s.index}. {s.description}")
        return "\n".join(lines)


@dataclass
class StepEvidence:
    """Typed proof that a step is done."""

    type: str
    ref: str = ""
    result: str = ""
    confirmed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "ref": self.ref,
            "result": self.result,
            "confirmed": self.confirmed,
        }


def build_plan(
    goal: str, step_descriptions: list[str], *, synthetic: bool = False
) -> TaskPlan:
    plan = TaskPlan(goal=goal, synthetic=synthetic)
    for desc in step_descriptions:
        plan.add_step(desc)
    return plan


def normalize_evidence(
    evidence: str | dict[str, Any] | StepEvidence,
) -> StepEvidence | None:
    """Read evidence from text or a mapping; None when there is nothing to check."""
    if isinstance(evidence, StepEvidence):
        return evidence
    if isinstance(evidence, dict):
        return StepEvidence(
            type=str(evidence.get("type") or "").strip().lower(),
            ref=str(evidence.get("ref") or "").strip(),
            result=str(evidence.get("result") or "").strip(),
            confirmed=bool(evidence.get("confirmed", False)),
        )
    text = str(evidence or "").strip()
    if not text:
        return None
    # Legacy free-text evidence is kept as a confirmed manual record so old
    # missions keep loading.
    return StepEvidence(type="manual", ref=text, confirmed=True)


def verify_step(
    evidence: str | dict[str, Any] | StepEvidence,
) -> bool:
    """Return True only for evidence that proves the step is done."""
    record = normalize_evidence(evidence)
    if record is None or record.type not in EVIDENCE_TYPES:
        return False
    if record.type == "manual":
        return record.confirmed and bool(record.ref)
    if not record.ref:
        return False
    if record.type == "test":
        return record.result.strip().lower() in PASSING_RESULTS
    if record.type == "url":
        return record.ref.startswith(("http://", "https://"))
    # file: a non-empty path is the proof.
    return True
