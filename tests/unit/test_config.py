import json
import pathlib
import stat
from unittest.mock import MagicMock

import pytest

import config
from config import load_or_create_config


def test_malformed_config_handling(tmp_path, monkeypatch):
    config_path = tmp_path / ".conf"
    config_path.write_text("{ malformed_json: ", encoding="utf-8")
    monkeypatch.setattr("config.CONFIG_FILE_PATH", config_path)

    with pytest.warns(RuntimeWarning, match="Malformed or invalid configuration"):
        config = load_or_create_config()
    assert isinstance(config, dict)
    assert "models" in config


def test_debug_log_is_created_with_owner_only_permissions(tmp_path, monkeypatch):
    from utils import run_logging

    monkeypatch.setattr(run_logging, "DEBUG_LOG_ENABLED", True)
    monkeypatch.setattr(
        pathlib.Path,
        "home",
        classmethod(lambda cls: tmp_path),
    )
    try:
        log_path = run_logging.start_debug_logging()
        assert log_path is not None
        run_logging.RUN_LOGGER.info("trace marker")
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(log_path.parent.stat().st_mode) == 0o700
        run_logging.stop_debug_logging()
        assert "trace marker" in log_path.read_text(encoding="utf-8")
    finally:
        run_logging.stop_debug_logging()


def test_config_uses_per_user_home_path():
    import config

    assert (
        pathlib.Path.home() / ".config" / "private_agent" / "private_config.conf"
        == config.CONFIG_FILE_PATH
    )


def test_config_creates_private_default_file(tmp_path, monkeypatch):
    import config

    config_path = tmp_path / ".conf"
    monkeypatch.setattr(config, "CONFIG_FILE_PATH", config_path)

    settings = load_or_create_config()

    assert settings["paths"] == config.DEFAULT_CONFIG["paths"]
    assert settings["paths"]["rag_documents"] == "~/.config/private_agent/rag/"
    assert settings["paths"]["skills"] == "~/.config/private_agent/skills"
    assert settings["paths"]["rag_index"] == "~/.config/private_agent/rag/index"
    assert settings["agent"] == config.DEFAULT_CONFIG["agent"]
    assert settings["agent"]["streaming_output"] is True
    assert settings["agent"]["visible_reasoning"] is False
    assert settings["tools"]["override_tool_list"] == []
    assert settings["logging"]["debug_enabled"] == 0
    assert (
        config._parse_config_text(config_path.read_text(encoding="utf-8"))
        == config.DEFAULT_CONFIG
    )
    assert stat.S_IMODE(config_path.stat().st_mode) == 0o600


def test_default_system_prompt_is_loaded_from_packaged_resource_and_configured(
    tmp_path, monkeypatch
):
    import config

    config_path = tmp_path / ".conf"
    monkeypatch.setattr(config, "CONFIG_FILE_PATH", config_path)

    settings = load_or_create_config()

    assert settings["agent"]["system_prompt"] == config.DEFAULT_SYSTEM_PROMPT
    assert "privacy-first AI assistant" in settings["agent"]["system_prompt"]
    saved = config._parse_config_text(config_path.read_text(encoding="utf-8"))
    assert saved["agent"]["system_prompt"] == config.DEFAULT_SYSTEM_PROMPT


def test_custom_system_prompt_is_preserved_in_user_config(tmp_path, monkeypatch):
    import config

    config_path = tmp_path / ".conf"
    config_path.write_text(
        json.dumps({"agent": {"system_prompt": "Follow our project conventions."}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE_PATH", config_path)

    settings = load_or_create_config()

    assert settings["agent"]["system_prompt"] == "Follow our project conventions."
    assert (
        config._parse_config_text(config_path.read_text(encoding="utf-8"))["agent"][
            "system_prompt"
        ]
        == "Follow our project conventions."
    )


def test_empty_system_prompt_is_replaced_with_packaged_default():
    import config

    settings = config._merge_config({"agent": {"system_prompt": "  "}})

    assert settings["agent"]["system_prompt"] == config.DEFAULT_SYSTEM_PROMPT


def test_categorized_config_ignores_legacy_flat_keys():
    import config

    merged = config._merge_config(
        {
            "max_tool_output_chars": 4096,
            "agent": {"max_tool_output_chars": 2048},
            "max_read_file_bytes": 4096,
            "tools": {"max_read_file_bytes": 8192},
        }
    )

    assert merged["agent"]["max_tool_output_chars"] == 2048
    assert "max_tool_output_chars" not in merged
    assert merged["tools"]["max_read_file_bytes"] == 8192
    assert "max_read_file_bytes" not in merged


def test_categorized_config_ignores_legacy_flat_settings():
    import config

    merged = config._merge_config(
        {
            "max_tool_output_chars": 4096,
            "rag_max_file_bytes": 123456,
            "DEBUG_LOG_ENABLED": 1,
        }
    )

    assert merged["agent"]["max_tool_output_chars"] == 12000
    assert merged["rag"]["max_file_bytes"] == 5242880
    assert merged["logging"]["debug_enabled"] == 0


def test_categorized_online_api_key_has_no_legacy_runtime_alias():
    import config

    merged = config._merge_config({"models": {"online_api_key": "configured-test-key"}})

    assert merged["models"]["online_api_key"] == "configured-test-key"
    assert "online_api_key" not in merged


def test_merge_config_migrates_old_default_rag_and_skills_paths():
    import config

    merged = config._merge_config(
        {
            "paths": {
                "skills": "resources/skills",
                "rag_documents": None,
                "rag_index": "./.local_ai_chroma_db",
            }
        }
    )

    assert merged["paths"] == {
        "skills": "~/.config/private_agent/skills",
        "rag_documents": "~/.config/private_agent/rag/",
        "rag_index": "~/.config/private_agent/rag/index",
        "database": "~/.config/private_agent/memory/private_agent.db",
        "workspace": ".",
        "code_output": "~/.config/private_agent/projects",
    }


def test_override_tool_list_is_loaded_as_tool_names():
    import config

    assert (
        frozenset(config.APP_CONFIG["tools"]["override_tool_list"])
        == config.OVERRIDE_TOOL_LIST
    )


def test_config_paths_are_home_anchored_and_tilde_expanded(tmp_path, monkeypatch):
    import config

    monkeypatch.setenv("HOME", str(tmp_path))

    assert config._configured_path(
        "~/.config/private_agent/rag/",
        config.DEFAULT_CONFIG["paths"]["rag_documents"],
    ) == str(tmp_path / ".config" / "private_agent" / "rag")
    assert config._configured_path(
        "project/skills",
        config.DEFAULT_CONFIG["paths"]["skills"],
    ) == str(tmp_path / "project" / "skills")


def test_runtime_limits_read_categorized_config_and_validate_ranges(monkeypatch):
    import config

    monkeypatch.setattr(
        config,
        "APP_CONFIG",
        {"tools": {"max_read_file_bytes": 4096}, "media": {"jpeg_quality": 150}},
    )

    assert config._configured_int("tools", "max_read_file_bytes", 1024) == 4096
    assert config._configured_int_range("media", "jpeg_quality", 85, 1, 100) == 85


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), ("off", False), ("yes", True), ("unknown", True)],
)
def test_streaming_output_configuration_parses_boolean_values(
    monkeypatch, value, expected
):
    import config

    monkeypatch.setattr(config, "APP_CONFIG", {"agent": {"streaming_output": value}})

    assert config._configured_bool("agent", "streaming_output", True) is expected


def test_visible_reasoning_configuration_defaults_off_and_ignores_legacy_name():
    import config

    assert config.DEFAULT_CONFIG["agent"]["visible_reasoning"] is False
    assert (
        config._merge_config({"VISIBILE_REASONING": True})["agent"]["visible_reasoning"]
        is False
    )


def test_loading_legacy_config_does_not_migrate_flat_keys(tmp_path, monkeypatch):
    config_path = tmp_path / ".conf"
    config_path.write_text(
        json.dumps(
            {
                "max_tool_output_chars": 4096,
                "rag_max_file_bytes": 123456,
                "DEBUG_LOG_ENABLED": 1,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("config.CONFIG_FILE_PATH", config_path)

    load_or_create_config()
    saved_config = config._parse_config_text(config_path.read_text(encoding="utf-8"))

    assert "agent" in saved_config
    assert saved_config["agent"]["max_tool_output_chars"] == 12000


def test_debug_log_config_defaults_off(tmp_path, monkeypatch):
    import config

    monkeypatch.setattr(config, "CONFIG_FILE_PATH", tmp_path / ".conf")
    assert load_or_create_config()["logging"]["debug_enabled"] == 0


def test_logging_console_adapter_installs_and_restores_module_consoles():
    import code_tasks
    import rag.indexing as rag_indexing
    import rag.retrieval as rag_retrieval
    import skills.loader as skill_loader
    import tools
    from agent import runtime
    from tools import mcp, media, network, shell
    from utils import run_logging

    modules = (
        runtime,
        code_tasks,
        rag_indexing,
        rag_retrieval,
        skill_loader,
        tools,
        media,
        mcp,
        network,
        shell,
    )
    original_consoles = {module: module.console for module in modules}
    adapter = run_logging.LoggingConsoleAdapter()

    saved_consoles = run_logging.install_logging_console_adapter(adapter)
    try:
        assert saved_consoles == list(original_consoles.items())
        assert all(module.console is adapter for module in modules)
    finally:
        run_logging.restore_logging_consoles(saved_consoles)

    assert all(module.console is original_consoles[module] for module in modules)


def test_debug_log_records_are_structured_and_console_content_is_not_logged(
    tmp_path,
    monkeypatch,
):
    import json
    import logging

    from utils import run_logging

    monkeypatch.setattr(run_logging, "DEBUG_LOG_ENABLED", True)
    monkeypatch.setattr(run_logging, "DEBUG_LOG_LEVEL", "DEBUG")
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))
    try:
        log_path = run_logging.start_debug_logging()
        logging.getLogger("private_agent.database.memory").warning("module marker")
        run_logging.RUN_LOGGER.debug("debug marker")
        run_logging.log_event(
            run_logging.RUN_LOGGER,
            "timing.sample",
            first_token_seconds=0.25,
            input_tokens=32,
        )
        adapter = run_logging.LoggingConsoleAdapter(MagicMock())
        adapter.print("shown to user")
        adapter._base.input.return_value = "private response"
        assert adapter.input("private prompt") == "private response"
        with run_logging.logging_context(task_id="task-42", operation="test"):
            try:
                raise ValueError("invalid password=hunter2")
            except ValueError:
                run_logging.RUN_LOGGER.exception("operation failed")
        run_logging.stop_debug_logging()
        records = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
        ]
    finally:
        run_logging.stop_debug_logging()
    warning = next(record for record in records if record["message"] == "module marker")
    assert warning["timestamp"].endswith("+00:00")
    assert warning["level"] == "WARNING"
    assert warning["logger"] == "private_agent.database.memory"
    assert warning["source"]["file"] == "test_config.py"
    assert isinstance(warning["source"]["line"], int)
    assert warning["run_id"]
    assert any(record["message"] == "debug marker" for record in records)
    timing = next(record for record in records if record["event"] == "timing.sample")
    assert timing["fields"] == {"first_token_seconds": 0.25, "input_tokens": 32}

    failure = next(
        record for record in records if record["message"] == "operation failed"
    )
    assert failure["event"] == "log"
    assert failure["context"] == {"task_id": "task-42", "operation": "test"}
    assert failure["exception"]["type"] == "ValueError"
    assert (
        "ValueError: invalid password=[REDACTED]" in failure["exception"]["traceback"]
    )
    assert "hunter2" not in json.dumps(records)
    assert "shown to user" not in json.dumps(records)
    assert "private prompt" not in json.dumps(records)
    assert "private response" not in json.dumps(records)
    assert any(record["event"] == "console.output" for record in records)
    assert any(record["event"] == "console.input_received" for record in records)
    adapter._base.print.assert_called_once_with("shown to user")
    adapter._base.input.assert_called_once_with("private prompt")


def test_debug_log_level_filters_and_terminal_stays_clean(
    tmp_path, monkeypatch, capsys
):
    import logging

    from utils import run_logging

    monkeypatch.setattr(run_logging, "DEBUG_LOG_ENABLED", True)
    monkeypatch.setattr(run_logging, "DEBUG_LOG_LEVEL", "WARNING")
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))
    try:
        log_path = run_logging.start_debug_logging()
        run_logging.RUN_LOGGER.info("hidden info")
        logging.getLogger("private_agent.x").error("kept error")
        run_logging.stop_debug_logging()
        text = log_path.read_text(encoding="utf-8")
    finally:
        run_logging.stop_debug_logging()
    assert "hidden info" not in text and "kept error" in text
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == ""


def test_debug_log_file_and_directory_permissions_are_private(tmp_path, monkeypatch):
    import stat

    from utils import run_logging

    monkeypatch.setattr(run_logging, "DEBUG_LOG_ENABLED", True)
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))
    try:
        log_path = run_logging.start_debug_logging()
        log_directory = log_path.parent
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(log_directory.stat().st_mode) == 0o700
    finally:
        run_logging.stop_debug_logging()


def test_structured_exception_traceback_redacts_sensitive_tool_values():
    import json
    import logging
    import sys

    from utils.run_logging import JsonLineFormatter

    secret = "private-tool-credential-value"
    try:
        raise RuntimeError(f"upstream service echoed {secret}")
    except RuntimeError:
        record = logging.LogRecord(
            name="tools",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="tool failed",
            args=(),
            exc_info=sys.exc_info(),
        )
        record.private_redactions = (secret,)

    serialized = JsonLineFormatter().format(record)
    parsed = json.loads(serialized)
    assert secret not in serialized
    assert "[REDACTED]" in parsed["exception"]["message"]
    assert "[REDACTED]" in parsed["exception"]["traceback"]


def test_debug_logging_repeated_start_does_not_duplicate_handlers(
    tmp_path, monkeypatch
):
    import json

    from utils import run_logging

    monkeypatch.setattr(run_logging, "DEBUG_LOG_ENABLED", True)
    monkeypatch.setattr(run_logging, "DEBUG_LOG_LEVEL", "INFO")
    monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))
    try:
        first_path = run_logging.start_debug_logging()
        second_path = run_logging.start_debug_logging()
        run_logging.log_event(run_logging.RUN_LOGGER, "test.single_record")
        run_logging.stop_debug_logging()
        first_records = first_path.read_text(encoding="utf-8").splitlines()
        second_records = [
            json.loads(line)
            for line in second_path.read_text(encoding="utf-8").splitlines()
        ]
    finally:
        run_logging.stop_debug_logging()
    assert first_path != second_path
    assert len(first_records) == 1
    assert (
        sum(record["event"] == "test.single_record" for record in second_records) == 1
    )


def test_media_limits_are_in_defaults_and_match_runtime_values():
    import config

    media = config.DEFAULT_CONFIG["media"]
    assert media["max_decoded_image_pixels"] == 20_000_000
    assert media["max_media_file_bytes"] == 25 * 1024 * 1024
    assert media["max_video_seconds"] == 120


def test_config_path_honours_environment_variable(tmp_path):
    import config

    custom = tmp_path / "custom.conf"
    assert config.resolve_config_path({"PRIVATE_AGENT_CONFIG": str(custom)}) == custom
    default = pathlib.Path.home() / ".config" / "private_agent" / "private_config.conf"
    assert config.resolve_config_path({"PRIVATE_AGENT_CONFIG": "  "}) == default
    assert config.resolve_config_path({}) == default


def test_config_file_can_be_loaded_from_another_path(tmp_path, monkeypatch):
    import config

    custom = tmp_path / "elsewhere.conf"
    monkeypatch.setattr(
        config,
        "CONFIG_FILE_PATH",
        config.resolve_config_path({"PRIVATE_AGENT_CONFIG": str(custom)}),
    )

    settings = load_or_create_config()

    assert custom.exists()
    assert settings["agent"] == config.DEFAULT_CONFIG["agent"]


def test_merged_config_mirrors_ollama_base_url_into_local_endpoints():
    merged = config._merge_config(
        {"models": {"ollama_base_url": "http://127.0.0.1:11500"}}
    )

    entries = merged["models"]["local_openai_compatible_endpoints"]
    ollama = [
        entry
        for entry in entries
        if entry["base_url"].rstrip("/") == "http://127.0.0.1:11500/v1"
    ]
    assert ollama == [
        {
            "name": "Ollama",
            "base_url": "http://127.0.0.1:11500/v1",
            "roles": ["chat", "embedding", "rerank", "native"],
        }
    ]


def test_merged_config_does_not_duplicate_a_listed_ollama_endpoint():
    merged = config._merge_config(
        {
            "models": {
                "ollama_base_url": "http://127.0.0.1:11434",
                "local_openai_compatible_endpoints": [
                    {"name": "Local Ollama", "base_url": "http://127.0.0.1:11434/v1"}
                ],
            }
        }
    )

    names = [
        entry["name"]
        for entry in merged["models"]["local_openai_compatible_endpoints"]
        if entry["base_url"].rstrip("/") == "http://127.0.0.1:11434/v1"
    ]
    assert names == ["Local Ollama"]


def test_merged_config_folds_legacy_context_cache_into_agent():
    merged = config._merge_config(
        {"context_cache": {"kv_cache_enabled": True, "kv_cache_min_prefix_tokens": 7}}
    )

    assert merged["agent"]["kv_cache_enabled"] is True
    assert merged["agent"]["kv_cache_min_prefix_tokens"] == 7


def test_merged_config_keeps_agent_context_cache_values_over_the_legacy_section():
    merged = config._merge_config(
        {
            "agent": {"kv_cache_enabled": False},
            "context_cache": {"kv_cache_enabled": True},
        }
    )

    assert merged["agent"]["kv_cache_enabled"] is False


def test_online_endpoints_default_is_empty_and_legacy_key_is_kept():
    merged = config._merge_config({})

    assert merged["models"]["online_endpoints"] == []
    assert merged["models"]["preferred_online_endpoint"] == ""
    assert merged["models"]["online_base_url"] == "https://api.openai.com/v1"


def test_conf_serialization_has_sections_and_inline_type_value_comments(tmp_path):
    import config

    conf_path = tmp_path / "private_config.conf"
    rendered = config.serialize_config(config.DEFAULT_CONFIG, target_path=conf_path)
    assert "[models]" in rendered
    assert "[permissions]" in rendered
    assert "# type: str | values: low, medium, high" in rendered
    parsed = config._parse_config_text(rendered)
    assert (
        parsed["models"]["thinking_effort"]
        == config.DEFAULT_CONFIG["models"]["thinking_effort"]
    )
    assert parsed["models"]["thinking_enabled_by_default"] is False
