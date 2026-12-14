"""PTY smoke test for the production UI's ready surface."""

from __future__ import annotations

import re
import sys

import pytest
from pty_cli import PROMPT_MARKER, ansi_screen, plain_text, run_cli_in_pty
from rich.cells import cell_len

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="PTY tests require a POSIX terminal"
)


def _unwrapped(screen: str) -> str:
    """Remove panel borders and wrap whitespace so folded values can be read."""
    return re.sub(r"[│\s]", "", screen)


def _completion_row_shown(screen: str) -> bool:
    """True while the completion list shows the disabled ``/thinking`` entry."""
    return any(
        "/thinking" in line and "You ›" not in line and "Commands:" not in line
        for line in screen.splitlines()
    )


def _latest_frame(screen: str) -> str:
    """Drop earlier Rich fallback frames left behind by the alternate screen."""
    marker = screen.rfind("Conversation")
    if marker < 0:
        return screen
    return screen[screen.rfind("╭", 0, marker) :]


@pytest.mark.parametrize("width", [80, 100, 160])
def test_prod_ui_pty_smoke_captures_ready_header_user_prompt_and_input_pane(
    tmp_path, width
):
    snapshot = tmp_path / "prompt.raw"
    raw, _ = run_cli_in_pty(tmp_path, width=width, snapshot_path=snapshot)
    plain = plain_text(raw)
    screen = _latest_frame(
        ansi_screen(snapshot.read_text(encoding="utf-8", errors="replace"))
    )

    assert "READY · Local-first AI assistant" in plain, plain
    assert "Model & Runtime Info" in plain, plain
    assert "You ›" in screen, screen
    assert "caps:" in screen, screen


def _resize_run(tmp_path, size: tuple[int, int]) -> str:
    snapshot = tmp_path / "resized.raw"
    _raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        replies=((PROMPT_MARKER, b"exit\r"),),
        extra_env={"PA_REAL_PROMPT": "1"},
        resize=size,
        resize_delay=0.5,
        reply_delay=0.5,
        emulate_cpr=True,
        snapshot_path=snapshot,
    )
    return _latest_frame(
        ansi_screen(snapshot.read_text(encoding="utf-8", errors="replace"))
    )


def test_prod_ui_pty_refreshes_the_chat_layout_after_a_width_resize(tmp_path):
    screen = _resize_run(tmp_path, (34, 160))
    ribbon = [line for line in screen.splitlines() if "Status" in line]

    assert ribbon, screen
    assert len(ribbon) == 1, screen
    assert cell_len(ribbon[0]) in {159, 160}, screen
    assert "caps:" in screen, screen


def test_prod_ui_pty_refreshes_the_chat_layout_after_a_height_resize(tmp_path):
    screen = _resize_run(tmp_path, (40, 100))

    # The frame must be rebuilt after the resize instead of staying at 30 rows.
    assert screen.count("Conversation") == 1, screen
    assert screen.count("Status") == 1, screen
    assert screen.count("You ›") == 1, screen
    assert "caps:" in screen, screen
    assert (
        screen.index("Conversation") < screen.index("You ›") < screen.index("Status")
    ), screen


def test_prod_ui_pty_runs_real_configuration_and_reconfigure_gate(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        cwd=run_dir,
        replies=(
            (b"Select a number", b"c\r"),
            (b"Select a number", b"s\r"),
            (b"Enter chat window now?", b"r\r"),
            (b"Select a number", b"c\r"),
            (b"Select a number", b"s\r"),
            (b"Enter chat window now?", b"y\r"),
            (PROMPT_MARKER, b"exit\r"),
        ),
        extra_env={
            "PA_PTY_REAL_SETUP": "1",
            "PA_REAL_PROMPT": "1",
        },
    )
    plain = plain_text(raw)

    assert "Private Agent Setup" in plain, plain
    assert "✓ 1. Workspace" in plain, plain
    assert "✓ 2. RAG & Runtime" in plain, plain
    assert "✓ 3. Session & Permissions" in plain, plain
    assert "▸ 4. Provider & Model" in plain, plain
    # The permissions panel title also starts with these words, so match the
    # picker's own title line instead of a substring that both panels carry.
    assert plain.count("Select Workspace Directory ─") == 2, plain
    assert plain.count("Select RAG Documents Directory") == 2, plain
    assert plain.count("Configuration Complete — Ready for Chat") == 2, plain
    assert "Local (pty-local) · pty-model" in plain, plain
    assert re.search(r"Local RAG\s+disabled", plain), plain
    assert plain.count("Enter chat window now?") == 2, plain
    assert "READY · Local-first AI assistant" in plain, plain
    assert "Goodbye." in plain, plain


def test_prod_ui_pty_resize_keeps_the_full_transcript_after_tool_output(tmp_path):
    snapshot = tmp_path / "transcript-resized.raw"
    raw, _ = run_cli_in_pty(
        tmp_path,
        width=100,
        replies=(
            (PROMPT_MARKER, b"run the transcript probe\r"),
            (PROMPT_MARKER, b"exit\r"),
        ),
        extra_env={
            "PA_PTY_TRANSCRIPT_OUTPUT": "1",
            "PA_REAL_PROMPT": "1",
        },
        resize=(80, 72),
        resize_delay=1.0,
        reply_delay=0.5,
        emulate_cpr=True,
        snapshot_path=snapshot,
    )
    plain = plain_text(raw)
    screen = _latest_frame(
        ansi_screen(snapshot.read_text(encoding="utf-8", errors="replace"))
    )
    folded = _unwrapped(screen)

    assert "run the transcript probe" in plain, plain
    assert "Final answer survives the resize reflow with its full text." in plain, plain
    # The resize must rebuild the whole conversation, not just the banner and
    # the live frame: every block written before the resize is still there.
    for expected in (
        "Model&RuntimeInfo",
        "User:runthetranscriptprobe",
        "Calling'pty_probe'",
        "PTYCitation:resizereflowsourcehttps://example.test/source",
        "[PTYWarning]warningoutputsurvivesresizereflow",
        "tooloutput:probecompletedandmustsurviveresizereflow",
        "Finalanswersurvivestheresizereflowwithitsfulltext.",
    ):
        assert expected in folded, screen
    history = re.search(r"History: (\d+) block\(s\)", screen)
    assert history is not None, screen
    assert int(history.group(1)) >= 7, screen
    assert screen.count("Conversation") == 1, screen
    assert screen.count("Status") == 1, screen


def test_prod_ui_pty_refreshes_the_chat_layout_after_a_height_shrink(tmp_path):
    screen = _resize_run(tmp_path, (24, 100))

    # A shrink must replace the 30-row frame rather than leave fragments of it.
    assert screen.count("Conversation") == 1, screen
    assert screen.count("Status") == 1, screen
    assert screen.count("caps:") == 1, screen
    assert screen.count("You ›") == 1, screen
    assert (
        screen.index("Conversation") < screen.index("You ›") < screen.index("Status")
    ), screen


def test_prod_ui_pty_disabled_command_completion_is_struck_through_and_tab_skipped(
    tmp_path,
):
    """Disabled thinking commands stay visible but struck through; Tab skips them."""

    def drive(driver):
        driver.pump(2.0)
        driver.write(b"/th")
        assert driver.wait_until(_completion_row_shown)
        driver.snapshot("disabled-command-completion.raw")
        driver.write(b"\t")
        assert driver.wait_until(lambda screen: not _completion_row_shown(screen))
        driver.snapshot("disabled-command-tab.raw")
        driver.write(b"\x15exit\r")
        driver.pump(1.0)

    raw, _ = run_cli_in_pty(
        tmp_path,
        replies=((PROMPT_MARKER, drive),),
        extra_env={"PA_REAL_PROMPT": "1"},
        script_dir=tmp_path,
    )
    completed_raw = (tmp_path / "disabled-command-completion.raw").read_text(
        encoding="utf-8", errors="replace"
    )
    tabbed = ansi_screen(
        (tmp_path / "disabled-command-tab.raw").read_text(
            encoding="utf-8", errors="replace"
        )
    )

    assert "\x1b[1;2;9;" in completed_raw, completed_raw
    assert "thinking" in completed_raw.lower(), completed_raw
    tabbed_input = [line for line in tabbed.splitlines() if "You ›" in line]
    assert tabbed_input and "/th" in tabbed_input[0], tabbed
    assert "/thinking" not in tabbed_input[0], tabbed


def test_prod_ui_pty_completion_enter_autofills_highlighted_command(tmp_path):
    """Enter fills the highlighted completion instead of submitting it."""

    def _completion_row(screen: str) -> bool:
        return any(
            "/help" in line and "You ›" not in line and "Commands:" not in line
            for line in screen.splitlines()
        )

    def drive(driver):
        driver.pump(2.0)
        driver.write(b"/he")
        assert driver.wait_until(_completion_row)
        driver.snapshot("completion-enter-before.raw")
        driver.write(b"\r")
        driver.pump(1.0)
        driver.snapshot("completion-enter-after.raw")
        assert driver.wait_until(
            lambda screen: any(
                "You ›" in line and "/help" in line
                for line in screen.splitlines()
            )
        )
        driver.write(b"\x15exit\r")
        driver.pump(1.0)

    raw, _ = run_cli_in_pty(
        tmp_path,
        replies=((PROMPT_MARKER, drive),),
        extra_env={"PA_REAL_PROMPT": "1"},
        script_dir=tmp_path,
    )
    after = ansi_screen(
        (tmp_path / "completion-enter-after.raw").read_text(
            encoding="utf-8", errors="replace"
        )
    )

    after_input = [line for line in after.splitlines() if "You ›" in line]
    assert after_input and "/help" in after_input[0], after
