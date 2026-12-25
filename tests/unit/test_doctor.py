import json

from diagnostics.doctor import (
    analyze_machine,
    check_config_file,
    check_dependencies,
    probe_endpoint,
    recommend_config,
)


def test_check_dependencies_structure():
    result = check_dependencies()
    assert "required" in result
    assert "optional" in result
    assert isinstance(result["required"], list)


def test_resolve_libraries_groups_by_purpose(monkeypatch):
    from diagnostics import doctor

    monkeypatch.setattr(doctor, "_module_present", lambda module: module == "httpx")

    result = doctor.resolve_libraries()

    assert set(result) == {"essential", "rag", "media", "ollama", "debug"}
    assert any(item.startswith("httpx ") for item in result["essential"]["available"])
    for purpose in ("rag", "media", "ollama", "debug"):
        assert result[purpose]["available"] == []
        assert result[purpose]["missing"]


def test_analyze_machine():
    info = analyze_machine()
    assert "platform" in info
    assert "cpu_count" in info
    assert info["cpu_count"] >= 1


def test_analyze_machine_reports_memory_without_psutil(monkeypatch):
    import sys

    # Simulate psutil being unavailable so the /proc/meminfo fallback is used.
    monkeypatch.setitem(sys.modules, "psutil", None)
    from diagnostics import doctor

    info = doctor.analyze_machine()
    assert isinstance(info["memory_gb"], (int, float))
    assert info["memory_gb"] > 0


def test_recommend_config():
    info = {"cpu_count": 8, "memory_gb": 16.0}
    rec = recommend_config(info)
    assert rec["profile"] in {"low", "medium", "high"}
    assert "settings" in rec


def test_check_config_file_accepts_a_valid_file(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text(
        json.dumps({"agent": {"max_tool_iterations": 5}, "models": {"endpoints": []}}),
        encoding="utf-8",
    )

    assert check_config_file(path) == []


def test_check_config_file_reports_malformed_json(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text('{"agent": {', encoding="utf-8")

    problems = check_config_file(path)

    assert len(problems) == 1
    assert problems[0].severity == "error"
    assert "not valid JSON" in problems[0].message
    assert "line 1" in problems[0].message


def test_check_config_file_accepts_section_based_conf(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text(
        "[agent]\nmax_tool_iterations = 5\n\n[models]\nendpoints = []\n",
        encoding="utf-8",
    )

    assert check_config_file(path) == []


def test_check_config_file_reports_malformed_conf(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text("[agent\nmax_tool_iterations = 5\n", encoding="utf-8")

    problems = check_config_file(path)

    assert [problem.severity for problem in problems] == ["error"]
    assert "not valid configuration" in problems[0].message
    assert "JSON" not in problems[0].message


def test_check_config_file_reports_a_non_object_root(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text("[]", encoding="utf-8")

    problems = check_config_file(path)

    assert [problem.severity for problem in problems] == ["error"]
    assert "not valid configuration" in problems[0].message


def test_check_config_file_reports_wrong_section_and_value_types(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text(
        json.dumps(
            {
                "agent": ["not", "a", "table"],
                "models": {"endpoints": {}, "temperature": "hot"},
            }
        ),
        encoding="utf-8",
    )

    messages = [problem.message for problem in check_config_file(path)]

    assert "agent must be a JSON object, found list." in messages
    assert "models.endpoints must be list, found dict." in messages
    assert "models.temperature must be float, found str." in messages


def test_check_config_file_accepts_textual_booleans(tmp_path):
    path = tmp_path / "private_config.conf"
    path.write_text(
        json.dumps({"models": {"raw_completions_enabled": "yes"}}), encoding="utf-8"
    )

    assert check_config_file(path) == []


def test_check_config_file_warns_when_the_file_is_missing(tmp_path):
    problems = check_config_file(tmp_path / "missing.json")

    assert [problem.severity for problem in problems] == ["warning"]
    assert "does not exist" in problems[0].message


class _FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class _FakeClient:
    def __init__(self, status_code=None, error=None):
        self.status_code = status_code
        self.error = error
        self.closed = False

    def get(self, url):
        if self.error is not None:
            raise self.error
        return _FakeResponse(self.status_code)

    def close(self):
        self.closed = True


def test_probe_endpoint_reports_reachability_and_closes_the_client():
    client = _FakeClient(status_code=200)

    assert probe_endpoint("http://127.0.0.1:1234/v1", client_factory=lambda **_: client)
    assert client.closed is True


def test_probe_endpoint_reports_http_status_and_failures():
    assert (
        probe_endpoint(
            "http://127.0.0.1:1234/v1", client_factory=lambda **_: _FakeClient(503)
        )
        == "HTTP 503"
    )
    assert (
        probe_endpoint(
            "http://127.0.0.1:1234/v1",
            client_factory=lambda **_: _FakeClient(error=OSError("refused")),
        )
        == "unreachable (OSError)"
    )


class _FakeConsole:
    def __init__(self, answer):
        self.answer = answer
        self.output = []

    def print(self, *args, **kwargs):
        self.output.append(" ".join(str(a) for a in args))

    def input(self, prompt=""):
        self.output.append(prompt)
        if isinstance(self.answer, list):
            return self.answer.pop(0) if self.answer else ""
        return self.answer


def _doctor_setup(monkeypatch, answer):
    from diagnostics import doctor

    fake = _FakeConsole(answer)
    monkeypatch.setattr(doctor, "console", fake)
    monkeypatch.setattr(doctor, "probe_endpoint", lambda base_url: "reachable")
    monkeypatch.setattr(doctor, "check_config_file", lambda path=None: [])
    monkeypatch.setattr(
        doctor,
        "analyze_machine",
        lambda: {
            "cpu_count": 8,
            "memory_gb": 16.0,
            "platform": "x",
            "python": "3",
            "disk_free_gb": 10.0,
            "home": "/tmp",
        },
    )
    return doctor, fake


def test_doctor_interactive_recommends_on_confirmation(monkeypatch, tmp_path):
    doctor, fake = _doctor_setup(monkeypatch, "y")
    config_path = tmp_path / "private_config.conf"
    monkeypatch.setattr(doctor, "_config_path", lambda: config_path)

    assert doctor.doctor_interactive() == 0
    joined = "\n".join(fake.output)
    assert "Recommended profile" in joined
    assert config_path.exists()
    assert "Applied recommended profile" in joined


def test_doctor_interactive_manual_fallback_on_decline(monkeypatch, tmp_path):
    doctor, fake = _doctor_setup(monkeypatch, "n")
    config_path = tmp_path / "private_config.conf"
    monkeypatch.setattr(doctor, "_config_path", lambda: config_path)

    assert doctor.doctor_interactive() == 0
    joined = "\n".join(fake.output)
    assert "Manual config changes" in joined
    assert "private_config.conf" in joined
    assert not config_path.exists()


def test_doctor_interactive_applies_with_backup(monkeypatch, tmp_path):
    doctor, fake = _doctor_setup(monkeypatch, ["y", "y"])
    config_path = tmp_path / "private_config.conf"
    original = "[agent]\nmax_tool_iterations = 5\n"
    config_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(doctor, "_config_path", lambda: config_path)

    assert doctor.doctor_interactive() == 0

    assert config_path.read_text(encoding="utf-8") != original
    assert (tmp_path / "private_config.conf.bak").read_text(
        encoding="utf-8"
    ) == original
    joined = "\n".join(fake.output)
    assert "Applied recommended profile" in joined
    assert "Previous configuration saved to" in joined


def test_doctor_interactive_declining_apply_keeps_the_file(monkeypatch, tmp_path):
    doctor, fake = _doctor_setup(monkeypatch, ["y", "n"])
    config_path = tmp_path / "private_config.conf"
    original = "[agent]\nmax_tool_iterations = 5\n"
    config_path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(doctor, "_config_path", lambda: config_path)

    assert doctor.doctor_interactive() == 0

    assert config_path.read_text(encoding="utf-8") == original
    assert not (tmp_path / "private_config.conf.bak").exists()
    joined = "\n".join(fake.output)
    assert "Apply these values" in joined


def test_doctor_interactive_yes_flag_applies_without_a_second_prompt(
    monkeypatch, tmp_path
):
    doctor, fake = _doctor_setup(monkeypatch, ["y"])
    config_path = tmp_path / "private_config.conf"
    monkeypatch.setattr(doctor, "_config_path", lambda: config_path)

    assert doctor.doctor_interactive(assume_yes=True) == 0

    prompts = [entry for entry in fake.output if "Apply this profile" in entry]
    assert prompts == []
    assert config_path.exists()
    assert not (tmp_path / "private_config.conf.bak").exists()


def test_apply_recommended_config_replaces_atomically(tmp_path, monkeypatch):
    from diagnostics import doctor

    monkeypatch.setattr(
        doctor,
        "analyze_machine",
        lambda: {"cpu_count": 8, "memory_gb": 16.0},
    )
    path = tmp_path / "private_config.conf"
    path.write_text("[agent]\nmax_tool_iterations = 5\n", encoding="utf-8")

    target, backup = doctor.apply_recommended_config(path)

    assert target == path
    assert backup == tmp_path / "private_config.conf.bak"
    assert backup.read_text(encoding="utf-8").startswith("[agent]")
    assert "max_context_tokens" in path.read_text(encoding="utf-8")
    assert [entry.name for entry in tmp_path.iterdir() if entry.suffix == ".tmp"] == []


def test_run_doctor_fails_when_the_configuration_has_errors(monkeypatch):
    from diagnostics import doctor
    from diagnostics.doctor import ConfigProblem

    fake = _FakeConsole("n")
    monkeypatch.setattr(doctor, "console", fake)
    monkeypatch.setattr(doctor, "probe_endpoint", lambda base_url: "reachable")
    monkeypatch.setattr(
        doctor,
        "check_config_file",
        lambda path=None: [ConfigProblem("error", "broken")],
    )

    assert doctor.run_doctor() == 1
    assert "Fix the configuration errors" in "\n".join(fake.output)


def test_run_doctor_reports_the_context_budget_plan(monkeypatch):
    from diagnostics import doctor

    fake = _FakeConsole("n")
    monkeypatch.setattr(doctor, "console", fake)
    monkeypatch.setattr(doctor, "probe_endpoint", lambda base_url: "reachable")
    monkeypatch.setattr(doctor, "check_config_file", lambda path=None: [])
    monkeypatch.setattr(
        doctor, "check_dependencies", lambda: {"required": [], "optional": []}
    )

    assert doctor.run_doctor() == 0
    joined = "\n".join(fake.output)
    assert "Context usage" in joined
    assert "history: requested=" in joined
    assert "allocated=" in joined


def test_doctor_module_uses_shared_console():
    import diagnostics.doctor as doctor_mod
    from ui.console import console as shared

    assert doctor_mod.console is shared


def test_doctor_interactive_returns_zero_on_no(monkeypatch):
    import diagnostics.doctor as doctor_mod
    from ui.console import console as shared

    monkeypatch.setattr(shared, "input", lambda prompt="": "n")
    assert doctor_mod.doctor_interactive() == 0


def test_runtime_suspends_footer_around_doctor():
    import inspect

    import agent.runtime as runtime_mod
    from agent.session import session_turn_commands as _commands

    session_source = inspect.getsource(_commands.handle_turn_commands)
    assert "_run_doctor_command(" in session_source
    block = inspect.getsource(runtime_mod._run_doctor_command)
    assert "doctor_interactive()" in block
    # stop must come before the call, start after it.
    assert block.index("session_ui._footer.stop()") < block.index(
        "doctor_interactive()"
    )
    assert block.index("session_ui._footer.start()") > block.index(
        "doctor_interactive()"
    )


def test_doctor_dry_run_prints_diff_without_writing(tmp_path, monkeypatch):
    from diagnostics import doctor

    path = tmp_path / "private_config.conf"
    path.write_text(
        json.dumps({"agent": {"max_context_tokens": 9999}, "memory": {}}),
        encoding="utf-8",
    )

    fake = _FakeConsole("n")
    monkeypatch.setattr(doctor, "console", fake)
    monkeypatch.setattr(
        doctor,
        "analyze_machine",
        lambda: {
            "cpu_count": 8,
            "memory_gb": 16.0,
            "platform": "x",
            "python": "3",
            "disk_free_gb": 10.0,
            "home": "/tmp",
        },
    )

    before = path.read_text()
    assert doctor.doctor_dry_run(path) == 0
    assert path.read_text() == before
    joined = "\n".join(fake.output)
    assert "max_context_tokens" in joined


def test_doctor_dry_run_keeps_the_conf_format(tmp_path, monkeypatch):
    from diagnostics import doctor

    path = tmp_path / "private_config.conf"
    path.write_text(
        "[agent]\nmax_context_tokens = 9999  # type: int\n", encoding="utf-8"
    )

    fake = _FakeConsole("n")
    monkeypatch.setattr(doctor, "console", fake)
    monkeypatch.setattr(
        doctor,
        "analyze_machine",
        lambda: {
            "cpu_count": 8,
            "memory_gb": 16.0,
            "platform": "x",
            "python": "3",
            "disk_free_gb": 10.0,
            "home": "/tmp",
        },
    )

    before = path.read_text()
    assert doctor.doctor_dry_run(path) == 0
    assert path.read_text() == before
    joined = "\n".join(fake.output)
    assert "[agent]" in joined
    assert "max_context_tokens = 9999" in joined
    assert '"agent":' not in joined
