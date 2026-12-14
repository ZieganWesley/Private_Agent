import io

from rich.console import Console

from ui.spinner import StatusIndicator


def test_reduced_motion_surfaces_loading_state(monkeypatch):
    monkeypatch.setenv("PRIVATE_AGENT_REDUCED_MOTION", "1")
    buf = io.StringIO()
    console = Console(file=buf, width=80, no_color=True)
    # ensure no active chat screen / footer
    monkeypatch.setattr("ui.spinner.active_chat_screen", lambda: None, raising=False)
    try:
        import ui.status_bar as sb

        monkeypatch.setattr(sb, "get_active_footer", lambda _c: None, raising=False)
    except Exception:
        pass
    indicator = StatusIndicator("waiting", console=console)
    indicator.start()
    rendered = buf.getvalue()
    assert "Loading" in rendered
    assert "waiting" in rendered
