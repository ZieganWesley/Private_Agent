from agent import task_orchestrator


def test_build_plan_and_summary():
    plan = task_orchestrator.build_plan("goal", ["step1", "step2"])
    assert len(plan.steps) == 2
    plan.mark(0, "done")
    assert not plan.is_complete()
    plan.mark(1, "done")
    assert plan.is_complete()


def test_verify_step_accepts_checked_evidence():
    assert task_orchestrator.verify_step(
        {"type": "test", "ref": "pytest -q", "result": "0"}
    )
    assert task_orchestrator.verify_step({"type": "file", "ref": "src/app.py"})
    assert task_orchestrator.verify_step(
        {"type": "url", "ref": "https://example.test/report"}
    )
    assert task_orchestrator.verify_step(
        {"type": "manual", "ref": "checked by hand", "confirmed": True}
    )


def test_verify_step_rejects_weak_evidence():
    assert not task_orchestrator.verify_step(
        {"type": "test", "ref": "pytest -q", "result": "1"}
    )
    assert not task_orchestrator.verify_step({"type": "file", "ref": ""})
    assert not task_orchestrator.verify_step({"type": "url", "ref": "example"})
    assert not task_orchestrator.verify_step({"type": "guess", "ref": "x"})
    assert not task_orchestrator.verify_step(
        {"type": "manual", "ref": "checked by hand", "confirmed": False}
    )
    assert not task_orchestrator.verify_step("")
    assert not task_orchestrator.verify_step("   ")


def test_legacy_text_evidence_is_manual():
    record = task_orchestrator.normalize_evidence("ran the tests by hand")

    assert record is not None
    assert record.type == "manual"
    assert record.confirmed is True
    assert task_orchestrator.verify_step("ran the tests by hand")
