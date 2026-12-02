# UI and Accessibility

- Rich terminal UI with live status bar.
- Accessible mode via `PRIVATE_AGENT_ACCESSIBLE=1`.
- NO_COLOR support.
- Palette contrast: text clears WCAG AA 4.5:1 and borders/gauges 3:1
  against the assumed terminal background (black for the dark palette, white
  for the light one), at both truecolor and 16-colour fidelity.
  `python scripts/ui_check.py` re-audits every token and reports the minima.
- UI-only check: `python scripts/ui_check.py` (development script, not shipped).
- See [docs/UI-ARCHITECTURE.md](UI-ARCHITECTURE.md) for module ownership and surfaces.
- See [docs/ui-consistency.md](ui-consistency.md).

## Disabled commands
- Disabled slash commands are excluded from completion suggestions and rendered with strikethrough in help output; Tab skips over them.
- `THINKING_OVERRIDE` (config or `agent.runtime.THINKING_OVERRIDE`) re-enables thinking commands for providers without native thinking support.
