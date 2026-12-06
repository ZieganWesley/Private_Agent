"""Theme tokens for the CLI UI.

Every glyph, width, separator and label used by the status ribbon, the spinner
and the turn summary lives here, so a visual tweak is a one-line edit in a
single file. Every colour used by a rich renderable (panels, tables, trees,
spans) is a named style below, so no module hardcodes a colour name.
"""

from __future__ import annotations

import os

from rich.theme import Theme

# Separators used between ribbon segments and toolbar segments.
SEGMENT_SEPARATOR = " | "

# Prefix used for the per-turn summary line.
TURN_LABEL = "[Turn]"

# Human-readable names for the status-ribbon segments.
SEGMENT_LABELS: dict[str, str] = {
    "model": "Model",
    "context": "Context",
    "permission": "Permission",
    "mode": "Mode",
    "window": "Window",
    "output": "Output",
    "background": "Background",
}

# Environment variable that disables colour.
NO_COLOR_ENV = "NO_COLOR"

# Environment variable that requests screen-reader-friendly, text-only gauges.
ACCESSIBLE_ENV = "PRIVATE_AGENT_ACCESSIBLE"

# Environment variable that requests no animated status indicators.
REDUCED_MOTION_ENV = "PRIVATE_AGENT_REDUCED_MOTION"

# Environment variable set by ``--light``.
LIGHT_ENV = "PRIVATE_AGENT_LIGHT"

_TRUTHY = frozenset({"1", "true", "yes", "on"})

# Named message levels: one colour and one symbol each.
MESSAGE_LEVELS: dict[str, tuple[str, str]] = {
    "info": ("bright_cyan", "ℹ"),
    "success": ("bright_green", "✓"),
    "warning": ("yellow", "⚠"),
    "error": ("bright_red", "✗"),
}

# Backwards/alternate friendly aliases for the symbols.
MESSAGE_SYMBOLS: dict[str, str] = {
    level: symbol for level, (_colour, symbol) in MESSAGE_LEVELS.items()
}

THEME_NAME = "private_agent"

# Semantic styles shared by every renderable. Keep these names stable: modules
# refer to them by string (for example ``border_style="border.error"``).
DARK_STYLES: dict[str, str] = {
    # Contrast floor: text keeps WCAG AA 4.5:1 and borders/gauges keep 3:1
    # against a black terminal. The standard ANSI palette drops red, green,
    # blue and magenta below that floor on black, so text uses bright hues.
    "accent": "bright_cyan",
    "accent_alt": "bright_magenta",
    "muted": "bright_black",
    "border": "bright_black",
    "border.info": "bright_cyan",
    "border.error": "bright_red",
    "border.warning": "yellow",
    "border.success": "green",
    "border.banner": "bright_cyan",
    "border.runtime": "bright_green",
    "border.ribbon.busy": "bright_yellow",
    "border.ribbon.ready": "bright_cyan",
    "ribbon.status.busy": "bold black on bright_yellow",
    "ribbon.status.ready": "bold black on bright_green",
    "ribbon.bg.busy": "on #1b2432",
    "ribbon.bg.ready": "on #17283b",
    "ribbon.val.busy": "bright_white",
    "ribbon.val.ready": "bold bright_white",
    "ribbon.accent.busy": "bright_cyan",
    "ribbon.accent.ready": "bold bright_cyan",
    "ribbon.group.busy": "bright_magenta",
    "ribbon.group.ready": "bold bright_magenta",
    "history.user": "bold bright_white",
    "history.assistant": "bold bright_green",
    "input.prompt": "bold bright_cyan",
    "input.text": "bold bright_white",
    "input.cursor": "bold bright_cyan",
    "input.waiting": "bright_black italic",
    "key": "bright_cyan",
    "value": "bright_white",
    "ribbon.model": "bright_cyan",
    "ribbon.context.ok": "bright_green",
    "ribbon.context.warn": "bright_yellow",
    "ribbon.context.high": "bright_red",
    "ribbon.permission.readonly": "bright_green",
    "ribbon.permission.ask": "bright_cyan",
    "ribbon.permission.auto": "bright_yellow",
    "ribbon.permission.full": "bright_red",
    "ribbon.meta": "bright_black",
    "ribbon.dim": "bright_black",
    "context.bar.back": "bright_black",
    "context.bar.fill": "bright_cyan",
    "context.bar.over": "bright_red",
    "prompt": "bold bright_cyan",
}

# Light terminals: same names, darker hues that stay legible on white.
LIGHT_STYLES: dict[str, str] = {
    # The same floor on a white terminal: dark hues for text and a gauge
    # track that stays above the 3:1 non-text minimum. Every text hue is
    # named in the 16-colour ANSI set, so a 16-colour terminal shows it
    # without approximating a 256-colour value into a lighter colour.
    "accent": "blue",
    "accent_alt": "magenta",
    "muted": "black",
    "border": "blue",
    "border.info": "blue",
    "border.error": "dark_red",
    "border.warning": "dark_orange3",
    "border.success": "dark_green",
    "border.banner": "blue",
    "border.runtime": "dark_green",
    "border.ribbon.busy": "dark_orange3",
    "border.ribbon.ready": "blue",
    "ribbon.status.busy": "bold black on yellow",
    "ribbon.status.ready": "bold black on bright_green",
    "ribbon.bg.busy": "on grey89",
    "ribbon.bg.ready": "on grey93",
    "ribbon.val.busy": "black",
    "ribbon.val.ready": "bold black",
    "ribbon.accent.busy": "black",
    "ribbon.accent.ready": "bold blue",
    "ribbon.group.busy": "magenta",
    "ribbon.group.ready": "bold magenta",
    "history.user": "bold black",
    "history.assistant": "bold dark_green",
    "input.prompt": "bold blue",
    "input.text": "bold black",
    "input.cursor": "bold blue",
    "input.waiting": "black italic",
    "key": "blue",
    "value": "black",
    "ribbon.model": "blue",
    "ribbon.context.ok": "dark_green",
    "ribbon.context.warn": "magenta",
    "ribbon.context.high": "dark_red",
    "ribbon.permission.readonly": "dark_green",
    "ribbon.permission.ask": "blue",
    "ribbon.permission.auto": "magenta",
    "ribbon.permission.full": "dark_red",
    "ribbon.meta": "black",
    "ribbon.dim": "black",
    "context.bar.back": "bright_black",
    "context.bar.fill": "blue",
    "context.bar.over": "dark_red",
    "prompt": "bold blue",
}

LIGHT_MESSAGE_LEVELS: dict[str, str] = {
    "info": "blue",
    "success": "dark_green",
    # No 16-colour amber clears 4.5:1 on white (olive yellow is 4.2:1 and a
    # 256-colour orange approximates to it), and the reds are already the
    # error level's hue. Magenta is a named 16-colour hue at about 9.5:1, so
    # warning stays distinct from error (dark red) without dimming. The
    # lighter amber stays on border.warning, where 3:1 applies.
    "warning": "magenta",
    "error": "dark_red",
}


def fallback_style(name: str) -> str:
    """Return a concrete style for a semantic name, for consoles without a theme.

    Renderables are occasionally printed by a console the application does not
    own (tests, embedded tools). Those consoles do not know the theme names, and
    rich raises ``MissingStyle`` for an unknown name, so every lookup carries
    this dark-palette fallback.
    """
    if name in DARK_STYLES:
        return DARK_STYLES[name]
    level = MESSAGE_LEVELS.get(name)
    if level is not None:
        return level[0]
    return "default"


def light_requested(light: bool | None = None) -> bool:
    """Return whether the light palette should be used.

    An explicit argument wins; otherwise ``PRIVATE_AGENT_LIGHT`` decides.
    """
    if light is not None:
        return bool(light)
    return os.environ.get(LIGHT_ENV, "").strip().lower() in _TRUTHY


def build_theme(light: bool | None = None) -> Theme:
    """Build the named theme, dark by default and light on request."""
    styles = dict(LIGHT_STYLES) if light_requested(light) else dict(DARK_STYLES)
    levels = LIGHT_MESSAGE_LEVELS if light_requested(light) else {}
    for level, (colour, _symbol) in MESSAGE_LEVELS.items():
        styles[level] = levels.get(level, colour)
    return Theme(styles, inherit=True)


THEME = build_theme()
