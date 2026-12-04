# UI and Accessibility

- Rich terminal UI with live status bar.
- Accessible mode via `PRIVATE_AGENT_ACCESSIBLE=1`.
- NO_COLOR support.
- Palette contrast: text clears WCAG AA 4.5:1 and borders/gauges 3:1
  against the assumed terminal background (black for the dark palette, white
  for the light one), at both truecolor and 16-colour fidelity.
  `python scripts/ui_check.py` re-audits every token and reports the minima.
- UI-only check: `python scripts/ui_check.py` (development script, not shipped).
- PTY smoke coverage: `tests/integration/test_prod_ui_pty_smoke.py`,
  `test_prod_ui_pty_menus.py`, and `test_prod_ui_pty_live_input.py`.
- See [docs/UI-ARCHITECTURE.md](UI-ARCHITECTURE.md) for module ownership and surfaces.
- See [docs/ui-consistency.md](ui-consistency.md).

## Disabled commands
- Disabled commands never offer argument completions, and Tab never inserts them.
- The thinking commands (`/thinking`, `/think`, `/effort`) stay visible in the
  input pane's completion list when disabled, drawn struck through and dimmed so
  the capability is discoverable but clearly unsupported. Tab skips over them
  and leaves the typed text unchanged.
- Every other disabled command is left out of the slash suggestions entirely.
  Help renders every disabled command struck through with the reason
  ("disabled: the API endpoint does not support this").
- `THINKING_OVERRIDE` (config or `agent.runtime.THINKING_OVERRIDE`) re-enables thinking commands for providers without native thinking support.
