"""The steering channel that reads through the full-screen chat pane."""

from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

from agent.input_channel import InputChannel
from agent.turn_control import TurnController


class _FakeScreen:
    """Stand-in for ChatScreenUI's live input half."""

    def __init__(self, lines: list[str] | None = None) -> None:
        self.lines = list(lines or [])
        self.begun: list[str] = []
        self.ended = 0

    def begin_live_input(self, hint: str = "") -> None:
        self.begun.append(hint)

    def end_live_input(self) -> None:
        self.ended += 1

    def read_live_line(self, *, should_stop, is_paused) -> str | None:
        if self.lines:
            return self.lines.pop(0)
        time.sleep(0.01)
        return None


def _wait(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not reached before the timeout")


def _channel(lines: list[str] | None = None):
    controller = TurnController()
    controller.begin_turn()
    screen = _FakeScreen(lines)
    channel = InputChannel(controller, is_tty=True, screen=screen)
    return channel, controller, screen


def test_screen_channel_opens_and_closes_the_live_pane():
    channel, _controller, screen = _channel()
    channel.start()
    try:
        _wait(lambda: screen.begun)
        assert "Enter steers" in screen.begun[0]
    finally:
        channel.stop()

    assert screen.ended == 1


def test_screen_channel_queues_plain_text_for_the_running_turn():
    channel, controller, _screen = _channel(["focus on the failing test"])
    channel.start()
    try:
        _wait(lambda: controller.queued_count > 0)
    finally:
        channel.stop()

    messages = controller.drain()
    assert [message.text for message in messages] == ["focus on the failing test"]
    assert messages[0].mode == "queue"


def test_screen_channel_routes_stop_from_the_pane():
    channel, controller, _screen = _channel(["/stop"])
    channel.start()
    try:
        _wait(lambda: controller.stop_requested)
    finally:
        channel.stop()

    assert controller.stop_requested


def test_screen_channel_routes_steer_as_an_interrupt():
    channel, controller, _screen = _channel(["/steer use the other file"])
    channel.start()
    try:
        _wait(lambda: controller.queued_count > 0)
    finally:
        channel.stop()

    messages = controller.drain()
    assert messages[0].mode == "interrupt"
    assert messages[0].text == "use the other file"


def test_screen_channel_pauses_reading_without_stopping_the_pane():
    channel, controller, screen = _channel()
    channel.start()
    try:
        channel.pause()
        assert channel._paused.is_set()
        channel.resume()
        assert not channel._paused.is_set()
        assert screen.ended == 0
    finally:
        channel.stop()


def test_screen_channel_is_disabled_without_a_tty():
    controller = TurnController()
    controller.begin_turn()
    screen = _FakeScreen()
    channel = InputChannel(controller, is_tty=False, screen=screen)

    channel.start()

    assert not channel.running
    assert screen.begun == []


def test_start_steering_channel_uses_the_active_chat_screen(monkeypatch):
    import agent.steering_session as steering

    screen = _FakeScreen()
    monkeypatch.setattr(
        "ui.chat_screen.active_chat_screen", lambda: screen, raising=True
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    controller = TurnController()
    controller.begin_turn()

    channel = steering.start_steering_channel(
        controller, interactive=True, session_ui=None
    )
    try:
        assert channel is not None
        _wait(lambda: screen.begun)
        assert screen.begun
    finally:
        channel.stop()

    assert screen.ended == 1


def test_start_steering_channel_skips_a_screen_without_live_input(monkeypatch):
    import agent.steering_session as steering

    monkeypatch.setattr(
        "ui.chat_screen.active_chat_screen", lambda: SimpleNamespace(), raising=True
    )
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    controller = TurnController()
    controller.begin_turn()

    assert (
        steering.start_steering_channel(controller, interactive=True, session_ui=None)
        is None
    )


def test_start_steering_channel_stays_inert_when_not_interactive(monkeypatch):
    import agent.steering_session as steering

    screen = _FakeScreen()
    monkeypatch.setattr(
        "ui.chat_screen.active_chat_screen", lambda: screen, raising=True
    )
    controller = TurnController()
    controller.begin_turn()

    assert (
        steering.start_steering_channel(controller, interactive=False, session_ui=None)
        is None
    )
    assert screen.begun == []


def test_thread_is_released_after_stop():
    channel, _controller, _screen = _channel()
    channel.start()
    _wait(lambda: channel.running)

    channel.stop()

    assert not channel.running
    assert channel._thread is None
    assert threading.active_count() >= 1
