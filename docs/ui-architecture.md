# UI Architecture

The terminal UI for the Private Agent CLI lives in `src/ui/`.
It is the **single owner** of all terminal chrome: the full-screen layout,
status ribbons, spinners, turn summaries, and labelled notices. Business modules
(in particular `agent/runtime.py` and `agent/turn_executor.py`) must not call
`console.print` for chrome; they go through `SessionUI` (or the leaf helpers in
this package).

User-facing behaviour and accessibility live in [ui.md](ui.md).

## Surfaces

| Surface | Module | Purpose |
|---|---|---|
| Shared console | `ui/console.py` | Re-exports the one `Console` + palettes/builders. |
| Theme tokens | `ui/theme.py` | Glyphs (`GAUGE_FILLED`/`GAUGE_EMPTY`), widths, separators, `TURN_LABEL`, `NO_COLOR_ENV`. |
| Context math | `ui/state.py` | `StatusState` (immutable snapshot), `context_percent`, `context_bar`, `context_style`, `context_state_line`. |
| Ribbon | `ui/ribbon.py` | `status_ribbon(state, width=)` — the canonical `model=… \| context=… \| …` line. |
| Spinner | `ui/spinner.py` | `StatusIndicator` + phase messages + reasoning extraction. |
| Status footer | `ui/status_bar.py` | `StatusBar`: Mode A (live TTY footer) / Mode B (reprint ribbon as final line). |
| Turn report | `ui/turn.py` | `TurnReport`, `GenerationStats` → the single `[Turn]` summary line. |
| Full screen | `ui/chat_screen.py` | `ChatScreenUI`: ready header, line-scrolled conversation pane, input pane, sleek `Status` ribbon; owns raw cbreak input. |
| Terminal shell | `ui/terminal_shell.py` | `TerminalShell`: owns the alternate screen (`\x1b[?1049h`/`l`) for interactive sessions so pre-existing scrollback is preserved and exit is clean. |
| Completion | `ui/completion.py` | `CommandCompleter`/`Suggestion`: slash commands, arguments, skills, `@` files. |
| Transcript model | `ui/transcript_model.py` | Bounded history and the one streaming block. |
| Facade | `ui/session_ui.py` | `SessionUI`: the only object the runtime talks to for chrome; starts the surface. |

`agent/status.py` is a backward-compat shim that re-exports the above; new code
should import from `ui`.

## Session surface startup

`ui/chat_screen.start_session_screen` builds the full-screen `ChatScreenUI`
when the terminal is a real TTY, suspends the plain status bar while it runs,
and returns `None` otherwise so the session falls back to the line prompt.
`agent/session/session_orchestration.py` calls
`ui/session_ui.start_session_surface`, which owns the console, ribbon and
completion catalogue (the same `CommandCompleter` the line prompt uses).

For interactive TTY runs, `turn_executor.py::run_agent_cli_async` enters
`ui/terminal_shell.TerminalShell` once at startup (restored in `finally` and
via `atexit`), so the readiness gate, 4-step configuration flow, directory
picker, and `ChatScreenUI` all run inside the alternate screen without wiping
pre-existing terminal scrollback or leaving stale entries on exit.

The input pane reads keys directly in cbreak mode on the pane's own file
descriptor, so a submit or `Ctrl+C` never leaves and re-enters the alternate
screen. `SIGWINCH` sets a `_resize_pending` flag flushed outside the signal
handler under a re-entrant `RLock`. `Escape` sequences are decoded in
`_read_ansi_escape` (with a short timeout so a lone `Escape` is not
swallowed), and the pane repaints itself before announcing
`pa-app-ready`/`pa-live`. Commands that prompt via `console.input` (`/tasks`,
`/doctor`, tool approvals) suspend `ChatScreenUI` through `console_prompt()`,
while `/maintenance` routes sub-prompts through the pane's async reader.

## SessionUI contract

`SessionUI(console=..., status_bar=..., verbose_timings=...)` is constructed once
per session and bound before the main loop:

```python
session_ui = SessionUI(
    console=console, status_bar=STATUS_BAR, verbose_timings=VERBOSE_TIMINGS
)
session_ui.bind(model=selected_model, permission=permission_mode)
```

Methods the runtime uses:

| Method | When |
|---|---|
| `bind(model=, permission=, output_tokens=)` | Once at startup. |
| `set_context(used, maximum)` | After each context estimate. |
| `turn_started(user_input)` → `TurnReport` | Start of a turn (starts footer). |
| `turn_finished(report)` | End of a turn (prints `[Turn]`, stops footer). |
| `set_generation(stats)` | After a generation completes. |
| `rule()` | Print the dim separator before the prompt. |
| `ribbon_text(width=)` | Full ribbon for the prompt's `bottom_toolbar`. |
| `print(*args, **kwargs)` / `print_markup(text)` | Passthrough chrome output. |

`SessionUI.footer_text()` (compact `model · permission`) was removed; use
`ribbon_text()`. (`ui/startup.py` has an unrelated banner `footer_text`
local for the title subtitle.)

## Footer modes (StatusBar)

- **Mode A** (interactive TTY, colour on): a one-line `rich.live.Live` footer
  repainted on `update()`. `start()` opens it, `stop()` closes it.
- **Mode B** (non-TTY / `NO_COLOR` / dumb terminal): no live region;
  `turn_finished()` prints the canonical ribbon as the final line of the turn,
  carrying that turn's context numbers.
- **Disabled** (`status_bar=False`): `start`/`stop`/`update` are no-ops.

Call sites never branch on the mode; the mode is an internal detail of
`StatusBar`. The full-screen surface owns the ribbon itself instead of using the
footer while an interactive session is running.

## Ownership rules

1. **One owner.** All terminal chrome goes through `SessionUI` (or, for leaf
   rendering, through the `ui/` helpers). `agent/runtime.py` and
   `agent/turn_executor.py` must not call `console.print` for chrome.
   Passthroughs are `SessionUI.print` / `SessionUI.print_markup`.
2. **One gauge.** `context_bar`, `GAUGE_FILLED`/`GAUGE_EMPTY`, `▰`/`▱` may
   appear only under `src/ui/` (enforced by
   `tests/unit/test_ui_boundaries.py`).
3. **One summary.** Each turn prints exactly one `[Turn]` line
   (`TURN_LABEL`), no `[Generation]`/`[Completed]`/`[Latency]`, no `Working`
   panel, no `ETA`.
4. **Ribbon last.** In Mode B the ribbon is the final line of the turn.
5. **Verbose timings.** Per-call `[Generation]`/`[Completed]` lines are gated
   behind `VERBOSE_TIMINGS`.
6. **One completion catalogue.** The input pane and the line prompt complete
   the same commands from `ui/completion.py`; neither keeps its own list.

## Where to change

| To change… | Edit |
|---|---|
| Glyphs, widths, separators, labels | `ui/theme.py` |
| Context rounding / gauge math | `ui/state.py` (`_context_use`, `context_bar`, `context_percent`) |
| Ribbon segment order / dropping | `ui/state.py` (`StatusState.segments`) + `ui/ribbon.py` |
| Footer mode behaviour | `ui/status_bar.py` |
| Turn summary wording | `ui/turn.py` (`TurnReport.summary_line`) |
| Spinner phases / messages | `ui/spinner.py` |
| Layout, panes, line scroll, sleek `Status` ribbon, key handling | `ui/chat_screen.py` |
| Alternate-screen shell lifecycle | `ui/terminal_shell.py` |
| Completion rules and disabled entries | `ui/completion.py` |
| Facade API / state holders | `ui/session_ui.py` |
| Chrome call sites in the agent | `agent/turn_executor.py` via `session_ui.*` |
| Backward-compat re-exports | `agent/status.py` (shim) |

## Guard tests

- `tests/unit/test_ui_boundaries.py` — gauge tokens only under `ui/`, no old
  chrome labels in `runtime.py`, one `[Turn]` line per scripted turn with the
  ribbon last.
- `tests/unit/test_status.py` — ribbon/context math.
- `tests/unit/test_chat_screen_input.py` — completion navigation, `Enter`
  autofill, `Tab` acceptance, disabled entries, `Escape`, live steering.
- `tests/integration/test_prod_ui_pty_smoke.py` — real-terminal smoke:
  layout, resize, real configuration flow, and disabled-command
  strikethrough/Tab-skip.
- `tests/integration/test_prod_ui_pty_menus.py`,
  `tests/integration/test_prod_ui_pty_live_input.py` — menus and live input.

## Adaptive Power & Mode Ownership

- **`ui/power_profile.py` (`AdaptivePowerManager`)**: Tracks active modules (`turn`, `streaming`, `picker`, `steering`, `status_spinner`) and recent user/stream activity to scale between `performance`, `balanced`, and `powersave` duty cycles.
- **Event-Driven Live Surfaces**: `ChatScreenUI` and `directory_picker` run Rich `Live(..., auto_refresh=False)` and repaint synchronously via `refresh=True` on state, scroll, keystroke, or throttled streaming updates.
- **Session Mode Lifecycle**: `StatusState` and `SessionUI` default to `chat` without RAG, switch to `rag` when a RAG KB is active/pending, and elevate to `agentic` during mission-based turn loops.
