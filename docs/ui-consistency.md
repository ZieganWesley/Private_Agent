# UI Consistency Audit

## Scope
Reviewed the terminal UI surfaces: startup banner, command help/completion, chat
transcript, status overlay, tool output panels, doctor output, and JSON event
output.

## Findings
- Shared chat rendering uses one `ChatTranscript` helper with incremental writes,
  avoiding full-screen redraws.
- The status overlay has a single empty state (`Thinking...`), clamps context
  usage to 0-100%, and the ribbon owns the turn summary line.
- Tool result panels consistently use red for errors and blue for successful
  output.
- Command help groups are de-duplicated before printing.
- Disabled commands are handled consistently: thinking commands stay visible in
  the completion list, struck through and dimmed, with argument completion
  suppressed and Tab skipping them; every other disabled command is omitted from
  slash suggestions, and help strikes it through with the reason.
- Startup output and the JSON event writer share the same model/permission
  ribbon values.

## Fixes
- Removed the duplicate `[Generation]`/`[Completed]`/`[Latency]` lines; one
  `[Turn]` summary per turn, with the ribbon last in non-TTY mode.
- Locked the overlay empty state and one-ribbon-per-turn behaviour with
  regression tests.
- Added PTY smoke coverage for disabled-command strikethrough and Tab-skip
  behavior.

## Settings and tests
- See [UI.md](UI.md) for settings and accessible-mode behavior, and
  [UI-ARCHITECTURE.md](UI-ARCHITECTURE.md) for module ownership.
- Guard tests: `tests/unit/test_ui_boundaries.py`, `tests/unit/test_status.py`,
  `tests/unit/test_thinking_availability.py`, and
  `tests/integration/test_prod_ui_pty_smoke.py`.

## Follow-ups
- Broader visual polish of long help output.
- A shared progress-bar style across all status surfaces.
