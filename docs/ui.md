# UI and Accessibility

The terminal UI is a single full-screen surface: a ready header, a conversation
pane, an input pane and a live status ribbon. Module ownership and footer modes
live in [ui-architecture.md](ui-architecture.md).

## Surface

- Ready header: model/provider, permission, isolation, workspace, RAG, skills and
  capability icons (`ui/startup.py`).
- Conversation pane: bounded history, streaming block, scroll subtitle and
  line-accurate rendering (`ui/chat_screen.py`, `ui/transcript_model.py`).
- Input pane: `You ›` prompt, live steering hint, and the completion list.
- Live status ribbon: `[Model & Mode]`, `[Safety & Execution]` and
  `[Context & Caps]` groups, packed to the terminal width (`ui/ribbon.py`).
- One `[Turn]` summary per turn (`ui/turn.py`); no separate
  `[Generation]`/`[Completed]`/`[Latency]` lines.

## Input and completion

- `/` opens a scrollable completion list of the slash commands the session
  dispatches, capped at five rows.
- `↑`/`↓` move the highlight in the order the list is drawn: up toward the
  first entry, down toward the last.
- `Enter` fills the highlighted entry into the input line; the next `Enter`
  submits the completed command. A command typed in full submits at once.
- `Tab` accepts the selected completion, cycles on repeated presses, and never
  re-echoes the current line.
- `Escape` closes the list and keeps the typed line; `Ctrl+U` clears it;
  `Backspace` edits it and refreshes the list.
- `@` completes workspace files, `/add ` completes directories, and
  `/skills `/`/thinking `/`/think `/`/effort ` complete their arguments.
- During a turn the pane becomes a steering prompt: `Enter` sends the steering
  text, `/stop` stops the turn, and an empty `Enter` is ignored.
- Raw cbreak input is read inside the pane, so the alternate screen never
  hands off and the layout does not flicker on submit or `Ctrl+C`.

## Accessibility

- Accessible mode: `PRIVATE_AGENT_ACCESSIBLE=1` (`--accessible`) switches to a
  plain transcript without live chrome.
- `NO_COLOR` disables colour entirely; no escape sequence is emitted.
- Palette contrast: text clears WCAG AA 4.5:1 and borders/gauges 3:1 against
  the assumed terminal background (black for the dark palette, white for the
  light one), at truecolor and 16-colour fidelity. `--light` selects the light
  theme, and `python scripts/ui_check.py` re-audits every token and reports
  the minima and any missing help entries.
- The UI-only check is a development script and is not shipped.

## Disabled commands

- Disabled commands never offer argument completions, and `Tab` never inserts
  them.
- The thinking commands (`/thinking`, `/think`, `/effort`) stay visible in the
  input pane's completion list when disabled, drawn struck through and dimmed so
  the capability is discoverable but clearly unsupported. `Tab` skips over them
  and leaves the typed text unchanged.
- Every other disabled command is left out of the slash suggestions entirely.
  Help renders every disabled command struck through with the reason
  ("disabled: the API endpoint does not support this"), and invoking one returns
  that reason.
- `THINKING_OVERRIDE` (`models.thinking_override` or
  `agent.runtime.THINKING_OVERRIDE`) re-enables the thinking commands for a
  provider without native thinking support.

## Consistency

- One transcript helper (`ui/transcript_model.py` + `ui/chat_screen.py`) with
  incremental writes instead of full redraws.
- One empty state (`Thinking...`), context usage clamped to 0-100%, and one
  ribbon owning the turn summary.
- Tool result panels use red for errors and blue for successful output.
- Help groups are de-duplicated before printing.
- Startup output and the JSON event writer share the same model/permission
  ribbon values.
- Every JSON event line carries `schema_version` (`ui/json_output.py`); a
  headless reader must refuse an unknown version, and new keys stay additive.
- Guard tests: `tests/unit/test_ui_boundaries.py`,
  `tests/unit/test_status.py`, `tests/unit/test_thinking_availability.py`,
  `tests/unit/test_chat_screen_input.py`, and the PTY smoke tests
  `tests/integration/test_prod_ui_pty_smoke.py`,
  `tests/integration/test_prod_ui_pty_menus.py`,
  `tests/integration/test_prod_ui_pty_live_input.py`.

## Follow-ups

- Broader visual polish of long help output.
- A shared progress-bar style across all status surfaces.
