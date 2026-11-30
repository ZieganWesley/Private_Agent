"""Startup framing: section rules, key/value summaries and the welcome panel.

Startup output used to be a run of ``[Label] text | text | text`` lines. Long
workspace paths made them wrap into an unreadable block, and interpolated
values were interpreted as rich markup. These renderables keep the same words
while giving each section a rule and each field a label/value split.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from rich.align import Align
from rich.columns import Columns
from rich.console import Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from .console import resolve_style

# Only commands the session loop actually handles belong here. Scrolling has
# both key bindings (PgUp/PgDn, Shift+arrows) and explicit slash commands.
COMMAND_FOOTER = (
    "Commands: /help · /status · /thinking on|off · /effort low|medium|high · "
    "/top · /bottom · switch · exit"
)
_ADVERTISED_COMMAND = re.compile(r"(?<![\w/-])(/[a-z][\w-]*|switch|exit)\b")

_RUNTIME_KEY_WIDTH = 13


def advertised_commands(text: str = COMMAND_FOOTER) -> tuple[str, ...]:
    """Return the command names advertised in a footer, without arguments."""
    return tuple(dict.fromkeys(_ADVERTISED_COMMAND.findall(text)))


def startup_rule(title: str) -> Rule:
    """Return a section separator that names the block it opens."""
    return Rule(
        Text(f" {title} ", style=resolve_style("muted")),
        style=resolve_style("border"),
    )


def field_text(label: str, value: Any) -> Text:
    """Return one ``label: value`` line as text (never parsed as markup).

    Long values fold rather than being ellipsized: a cropped workspace path in
    a startup summary is worse than a wrapped one.
    """
    text = Text(overflow="fold")
    text.append(f"{label}: ", style=resolve_style("key"))
    text.append(str(value), style=resolve_style("value"))
    return text


def key_value_columns(
    pairs: Sequence[tuple[str, Any]],
    *,
    padding: tuple[int, int] = (0, 2),
) -> Columns:
    """Lay key/value pairs out in as many columns as the width allows."""
    return Columns(
        [field_text(label, value) for label, value in pairs],
        padding=padding,
        expand=False,
    )


def startup_section(title: str, pairs: Sequence[tuple[str, Any]]) -> Group:
    """A named rule followed by its key/value summary."""
    return Group(startup_rule(title), key_value_columns(pairs))


def figlet_banner(
    title: str = "Private Agent",
    *,
    subtitle: str = "READY · Local-first AI assistant with repository intelligence, memory and tools",
    font: str = "slant",
    width: int | None = None,
) -> Panel:
    """Return the startup banner: ASCII-art title and a short subtitle.

    Falls back to a plain uppercase title when pyfiglet is unavailable or the
    ASCII art would not fit the terminal width.
    """
    art = ""
    try:
        import pyfiglet

        art = pyfiglet.figlet_format(title, font=font).rstrip("\n")
    except Exception:  # noqa: BLE001 - graceful fallback when pyfiglet missing/bad font
        art = ""

    art_width = max((len(line) for line in art.splitlines()), default=0)
    fits = bool(art) and (width is None or art_width + 6 <= width)
    heading = Text(
        art if fits else title.upper(),
        style=resolve_style("accent"),
        no_wrap=fits,
    )
    if subtitle:
        content = Text.assemble(heading, "\n", Text(subtitle, style="dim italic"))
    else:
        content = heading
    return Panel(
        Align.center(content),
        border_style=resolve_style("border.banner"),
        padding=(0, 2),
        expand=True,
        width=width,
    )


def bye_banner(
    *,
    subtitle: str = "No active local or online provider confirmed — exiting in 3s...",
    font: str = "slant",
    width: int | None = None,
) -> Panel:
    """Return the BYE banner matching PROD_UI._show_bye_and_exit."""
    return figlet_banner(title="BYE", subtitle=subtitle, font=font, width=width)


def welcome_panel(
    model: str,
    workspace: Any,
    *,
    title: str = "Welcome",
    heading: str = "Private Agent",
) -> Panel:
    """Return the welcome panel: a heading plus the two fields that matter."""
    body = Group(
        Text(heading, style=resolve_style("accent")),
        key_value_columns((("Model", model), ("Workspace", workspace))),
    )
    return Panel(body, title=Text(title), border_style=resolve_style("accent"))


# Capability flags rendered as one compact icon per capability: yes, unknown,
# unsupported. The order is fixed so two sessions compare at a glance.
CAPABILITY_ICONS: tuple[tuple[str, str, str, str], ...] = (
    ("tools", "🔧", "🛠️", "🚫"),
    ("function_calls", "⚡", "❓", "➖"),
    ("structured_output", "📐", "❔", "➖"),
    ("thinking", "🧠", "💭", "➖"),
    ("vision", "👁️", "🙈", "🙈"),
    ("audio", "🎙️", "🔇", "🔇"),
)


def capability_icons(capabilities: dict[str, Any] | None) -> str:
    """Render capability flags as the reference UI's compact icon row."""
    flags = capabilities or {}
    icons: list[str] = []
    for key, yes_icon, unknown_icon, no_icon in CAPABILITY_ICONS:
        value = str(flags.get(key, "no")).strip().lower()
        if value == "yes":
            icons.append(yes_icon)
        elif value == "unknown":
            icons.append(unknown_icon)
        else:
            icons.append(no_icon)
    return "".join(icons)


def _runtime_cell(value: Any) -> Text:
    """Return a runtime value as literal text so markup never eats it."""
    return value if isinstance(value, Text) else Text(str(value))


def _rag_status(
    rag: Any, rag_active: bool, rag_detail: str, rag_enabled: bool = True
) -> Text:
    """Return the reference UI's three-state local-RAG label."""
    if not rag_enabled:
        return Text("disabled", style=resolve_style("muted"))
    label = str(rag).strip().lower()
    if label in {"", "disabled", "none", "off"}:
        return Text("disabled", style=resolve_style("muted"))
    if rag_active:
        return Text("active", style=resolve_style("border.success"))
    detail = f" ({rag_detail})" if rag_detail else ""
    return Text(f"inactive{detail}", style=resolve_style("border.warning"))


def _build_kv_grid(
    rows: Sequence[tuple[str, Any]],
    *,
    key_width: int = _RUNTIME_KEY_WIDTH,
    padding: tuple[int, int] = (0, 1),
) -> Table:
    grid = Table.grid(padding=padding, expand=True)
    grid.add_column(style=resolve_style("key"), width=key_width, no_wrap=True)
    grid.add_column(style=resolve_style("value"), ratio=1, overflow="fold")
    for label, value in rows:
        grid.add_row(Text(label), _runtime_cell(value))
    return grid


def runtime_info_panel(
    *,
    model: str,
    provider: str,
    permission: str,
    isolation: str,
    workspace: Any,
    rag: Any,
    rag_active: bool,
    skills: int,
    rag_enabled: bool = True,
    capabilities: dict[str, Any] | None = None,
    rag_detail: str = "",
    command_footer: str | None = None,
    width: int | None = None,
) -> Panel:
    """Return the production startup panel: runtime facts and capability badges.

    Mirrors PROD_UI.build_ready_header's two-column layout on wide terminals and
    stacks into one grid below 105 columns so narrow windows stay readable.
    """
    footer_text = command_footer if command_footer is not None else COMMAND_FOOTER
    caps_text = (
        ", ".join(f"{key}={value}" for key, value in (capabilities or {}).items())
        or "—"
    )
    caps = Text(f"{skills} · ")
    caps.append(caps_text, style=resolve_style("muted"))

    left_rows: list[tuple[str, Any]] = [
        ("Model", Text(str(model), style="bold")),
        ("Provider", Text(str(provider), style=resolve_style("accent"))),
        ("Permission", Text(str(permission), style=resolve_style("border.warning"))),
        ("Isolation", Text(str(isolation), style=resolve_style("border.success"))),
    ]
    right_rows: list[tuple[str, Any]] = [
        ("Workspace", Text(str(workspace), style=resolve_style("muted"))),
        ("RAG Dir", Text(str(rag), style=resolve_style("muted"))),
        ("Local RAG", _rag_status(rag, rag_active, rag_detail, rag_enabled)),
        ("Skills / Caps", caps),
    ]

    if width is None or width >= 105:
        body: Any = Columns(
            [
                _build_kv_grid(left_rows, key_width=12),
                _build_kv_grid(right_rows, key_width=_RUNTIME_KEY_WIDTH),
            ],
            padding=(0, 2),
            expand=True,
        )
    else:
        body = _build_kv_grid((*left_rows, *right_rows), key_width=_RUNTIME_KEY_WIDTH)

    return Panel(
        body,
        title=Text("Model & Runtime Info", style=resolve_style("border.runtime")),
        subtitle=Text(footer_text, style=resolve_style("muted")),
        border_style=resolve_style("border.runtime"),
        padding=(0, 1),
        width=width,
        expand=True,
    )


def ready_header(
    *,
    model: str,
    provider: str,
    permission: str,
    isolation: str,
    workspace: Any,
    rag: Any,
    rag_active: bool,
    skills: int,
    rag_enabled: bool = True,
    capabilities: dict[str, Any] | None = None,
    rag_detail: str = "",
    title: str = "Private Agent",
    subtitle: str = "READY · Local-first AI assistant with repository intelligence, memory and tools",
    font: str = "slant",
    width: int | None = None,
    command_footer: str = COMMAND_FOOTER,
) -> Group:
    """Return the combined production ready screen."""
    return Group(
        figlet_banner(title=title, subtitle=subtitle, font=font, width=width),
        runtime_info_panel(
            model=model,
            provider=provider,
            permission=permission,
            isolation=isolation,
            workspace=workspace,
            rag=rag,
            rag_active=rag_active,
            skills=skills,
            rag_enabled=rag_enabled,
            capabilities=capabilities,
            rag_detail=rag_detail,
            command_footer=command_footer,
            width=width,
        ),
    )


__all__ = [
    "CAPABILITY_ICONS",
    "COMMAND_FOOTER",
    "advertised_commands",
    "bye_banner",
    "capability_icons",
    "figlet_banner",
    "field_text",
    "key_value_columns",
    "ready_header",
    "runtime_info_panel",
    "startup_rule",
    "startup_section",
    "welcome_panel",
]
