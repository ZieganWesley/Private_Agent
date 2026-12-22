# UI and Accessibility

The terminal UI is a single full-screen surface: a ready header, a conversation
pane, an input pane and a live status ribbon. Module ownership and footer modes
live in [ui-architecture.md](ui-architecture.md).

## Surface

- Ready header: model/provider, permission, isolation, workspace, RAG, skills and
  monospace capability indicators (`T/F/S/R/V/A` in `ui/startup.py`), sanitized
  against terminal escape sequences.
- Conversation pane: bounded history, line-sliced streaming tail (zero layout
  jitter), smooth line-level scrolling (`↑`/`↓`, `PgUp`/`PgDn`, `Home`/`End`,
  `/up`, `/down`, `/top`, `/bottom`), and scroll position subtitle
  (`ui/chat_screen.py`, `ui/transcript_model.py`).
- Input pane: `You ›` prompt, live steering hint, and the completion list.
- Responsive, emoji-free `Status` ribbon (`● READY` / `▸ BUSY`, provider/model,
  mode, think, perm, net, context %, tools, bg, ws, rag, skills, and
  `T/F/S/R/V/A` caps), packed to one line on wide terminals, two lines at
  medium widths, and a compact primary line below 80 columns.
- Exit statistics: grouped `Session Statistics` table (`Session & Environment`,
  `Timing & Tokens`, `Model, Tools & Memory`) printed after `TerminalShell`
  restores the primary screen.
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
  `/skills `/`/thinking `/`/effort ` complete their arguments.
- During a turn the pane becomes a steering prompt: `Enter` sends the steering
  text, `/stop` stops the turn, and an empty `Enter` is ignored.
- Raw cbreak input is read inside the pane, so the alternate screen never
  hands off and the layout does not flicker on submit or `Ctrl+C`.

## Accessibility

- Accessible mode: `PRIVATE_AGENT_ACCESSIBLE=1` (`--accessible`) switches to
  plain text gauges, `[READY]`/`[BUSY]` badges, key=value capability labels,
  and hides the block cursor in `ChatScreenUI`.
- Reduced motion: `PRIVATE_AGENT_REDUCED_MOTION=1` lowers `Live` refresh rate
  to 2 Hz and disables animated spinner frames.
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
- The thinking commands (`/thinking`, `/effort`) stay visible in the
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
  Headless JSON mode keeps stdout JSON-only and sends human output to stderr.
- Guard tests: `tests/unit/test_ui_boundaries.py`,
  `tests/unit/test_status.py`, `tests/unit/test_thinking_availability.py`,
  `tests/unit/test_chat_screen_input.py`, and the PTY smoke tests
  `tests/integration/test_prod_ui_pty_smoke.py`,
  `tests/integration/test_prod_ui_pty_menus.py`,
  `tests/integration/test_prod_ui_pty_live_input.py`.

## Follow-ups

- Broader visual polish of long help output. (Open follow-up.)
- A shared progress-bar style across all status surfaces. (Completed via `src/ui/progress.py`.)
- Reduced-motion support in animated status surfaces (completed).

## Status Ribbon, Input & Mode Updates

- **Grouped Status Ribbon & High-Contrast Status Pill**: The bottom `Status` panel groups items with `│` dividers, adapts between 1 line (wide), 2 lines (medium), and 1 compact primary status line (`< 80` cols), shows `pwr:perf|bal|save`, `think:off(none)` / `think:on(<effort>)`, and live `tools:<N>`, and highlights `● READY` / `[READY]` and `▸ BUSY` / `[BUSY]` with WCAG AA-compliant background fills.
- **Dynamic Session Mode**: Displays `chat` without RAG, `rag` when a RAG KB is active/pending, and `agentic` during mission-based turn loops.
- **Input History & Tab Completion**: Up/Down arrows cycle user input history when the completion list is closed; `Tab` on `/effort` cycles all three levels (`low → medium → high`) with unsupported values struck through; `Enter` submits completed `/thinking` and `/effort` arguments directly.
- **Terminal Copy/Paste Safety**: Raw input enables bracketed paste (`ESC[?2004h`), `modifyOtherKeys`, and Kitty CSI-u disambiguation so `Ctrl+Shift+C` and `Ctrl+Shift+V` never trigger `KeyboardInterrupt` or `/stop`.
- **Mid-Turn `/expand` & Canonical `/thinking`**: `/expand` and `/last [N]` print uncompacted tool output immediately mid-turn; `/thinking on|off` is the single canonical toggle (`/think` removed; `/think-status` preserved).
- **Unified Prompts & Tabular Views**: Runtime confirmations use `confirm_prompt_text()` (`[y/N]` / `[Y/n]`), and `/maintenance` + `/tasks` share `rich.table.Table` layouts.
