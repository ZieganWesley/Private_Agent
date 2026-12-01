"""Completion catalogue shared by the CLI prompt and the chat input pane."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from ui.completion import CommandCompleter, Suggestion


def _completer(tmp_path, **kwargs):
    return CommandCompleter(
        tmp_path,
        commands={"/help": "Show help.", "/plan": "Plan a task.", "/status": "Status."},
        session_commands={"exit": "End the session.", "switch": "Pick a model."},
        **kwargs,
    )


def _applied(text: str, suggestion: Suggestion) -> str:
    return text[: suggestion.start] + suggestion.replacement + text[suggestion.end :]


def test_slash_prefix_lists_matching_commands_with_descriptions(tmp_path):
    completer = _completer(tmp_path)

    suggestions = completer.suggestions("/pl")

    assert [item.display for item in suggestions] == ["/plan"]
    assert suggestions[0].meta == "Plan a task."
    assert _applied("/pl", suggestions[0]) == "/plan"


def test_slash_completion_includes_custom_workspace_commands(tmp_path):
    completer = _completer(tmp_path, custom_commands={"/ship": "release steps"})

    suggestions = completer.suggestions("/sh")

    assert [item.display for item in suggestions] == ["/ship"]
    assert suggestions[0].meta == "custom command"
    assert _applied("/sh", suggestions[0]) == "/ship"


def test_session_commands_complete_only_as_a_bare_word(tmp_path):
    completer = _completer(tmp_path)

    assert [item.display for item in completer.suggestions("sw")] == ["switch"]
    assert completer.suggestions("please switch") == ()
    assert completer.suggestions("/sw") == ()


def test_skills_argument_suggests_loaded_skill_keys(tmp_path):
    skills = {
        "python_expert": SimpleNamespace(name="Python Expert"),
        "research_helper": SimpleNamespace(name="Research Helper"),
    }
    completer = _completer(tmp_path, skills=skills)

    suggestions = completer.suggestions("/skills py")

    assert [item.display for item in suggestions] == ["/skills python_expert"]
    assert suggestions[0].insertion == "thon_expert"
    assert suggestions[0].meta == "Python Expert"
    assert _applied("/skills py", suggestions[0]) == "/skills python_expert"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/thinking o", ["/thinking on", "/thinking off"]),
        ("/think o", ["/think on", "/think off"]),
        ("/effort h", ["/effort high"]),
        ("/effort ", ["/effort low", "/effort medium", "/effort high"]),
    ],
)
def test_command_arguments_complete_to_the_full_line(tmp_path, text, expected):
    completer = _completer(tmp_path)

    suggestions = completer.suggestions(text)

    assert [item.display for item in suggestions] == expected
    lane = next(
        item for item in suggestions if "on" in item.display or "high" in item.display
    )
    assert _applied(text, lane).startswith(("/thinking", "/think", "/effort"))


def test_at_reference_lists_workspace_files_and_directories(tmp_path):
    (tmp_path / "app.py").write_text("print('inside')", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("", encoding="utf-8")
    completer = _completer(tmp_path)

    root = completer.suggestions("explain @")
    nested = completer.suggestions("explain @src/")

    assert {"@app.py", "@src/"} <= {item.display for item in root}
    assert [item.display for item in nested] == ["@src/main.py"]
    partial = "explain @src/ma"
    suggestion = completer.suggestions(partial)[0]
    assert _applied(partial, suggestion) == "explain @src/main.py"


def test_at_reference_completion_stays_inside_the_workspace(tmp_path):
    outside = tmp_path.parent / "outside-secret.py"
    outside.write_text("secret", encoding="utf-8")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    try:
        (workspace / "escape.py").symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks are unavailable")
    completer = _completer(workspace)

    displays = {item.display for item in completer.suggestions("@")}

    assert "@escape.py" not in displays
    assert completer.suggestions("@../") == ()


def test_add_completes_directories_only(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "nested").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("", encoding="utf-8")
    completer = _completer(tmp_path)

    suggestions = completer.suggestions("/add docs/")

    assert [item.display for item in suggestions] == ["docs/nested/"]
    assert suggestions[0].meta == "directory"
    assert _applied("/add docs/", suggestions[0]) == "/add docs/nested/"


def test_prose_without_a_reference_offers_nothing(tmp_path):
    completer = _completer(tmp_path)

    assert completer.suggestions("summarize the release notes") == ()
    assert completer.suggestions("") == ()


def test_unknown_slash_prefix_offers_nothing(tmp_path):
    completer = _completer(tmp_path)

    assert completer.suggestions("/zzz") == ()


def test_disabled_commands_are_excluded_from_slash_suggestions(tmp_path):
    completer = _completer(tmp_path, disabled_commands={"/plan"})
    suggestions = completer.suggestions("/pl")
    assert suggestions == ()


def test_disabled_commands_are_excluded_from_argument_suggestions(tmp_path):
    completer = _completer(tmp_path, disabled_commands={"/thinking"})
    suggestions = completer.suggestions("/thinking o")
    assert suggestions == ()


def test_enabled_commands_are_suggested_normally(tmp_path):
    completer = _completer(tmp_path)
    suggestions = completer.suggestions("/pl")
    assert suggestions[0].display == "/plan"
    assert suggestions[0].disabled is False


def test_suggestions_are_frozen_slotted_values(tmp_path):
    suggestion = _completer(tmp_path).suggestions("/he")[0]

    assert Suggestion.__slots__ == (
        "display",
        "start",
        "end",
        "replacement",
        "insertion",
        "meta",
        "disabled",
    )
    with pytest.raises(FrozenInstanceError):
        suggestion.display = "changed"
