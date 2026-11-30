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

# Width of the key column in the runtime panel, matching the reference UI's
# right-hand grid (``key_width=13``). "Skills / Caps" is one cell wider, which
# is why it keeps a single space before its value.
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

    The reference UI falls back to a plain uppercase title when the ASCII art
    would not fit the terminal. Keeping the fallback here avoids a broken,
    wrapped figlet drawing in narrow windows.
    """
    import pyfiglet

    art = pyfiglet.figlet_format(title, font=font).rstrip("\n")
    art_width = max((len(line) for line in art.splitlines()), default=0)
    fits = width is None or art_width + 6 <= width
    heading = Text(
        art if fits else title.upper(),
        style=resolve_style("accent_alt" if fits else "accent"),
    )
    caption = Text(subtitle, style="dim italic")
    return Panel(
        Align.center(Text.assemble(heading, "\n", caption)),
        border_style=resolve_style("border.banner"),
        padding=(0, 2),
        expand=True,
    )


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

    This is the reference UI's ``Model & Runtime Info`` panel: one aligned
    key/value row per fact. The reference keeps a value on one line unless it
    is wider than the panel itself, so the panel must not split its width in
    two: at 100 columns the four-column split left each value cell narrow
    enough to fold ``Available — bubblewrap + prlimit`` across two rows.

    The banner/footer is persisted across the application's operation time by
    receiving the command footer here and rendering it as a panel footer area
    rather than by scattering it across unrelated prints. The footer text
    travels with the ready screen through ``ready_header`` so the session
    always has one authoritative command line available at session end.
    """
    footer_text = command_footer if command_footer is not None else COMMAND_FOOTER
    caps_text = (
        ", ".join(f"{key}={value}" for key, value in (capabilities or {}).items())
        or "—"
    )
    caps = Text(f"{skills} · ")
    caps.append(caps_text, style=resolve_style("muted"))

    left_rows: list[tuple[str, Any]] = [
        ("Model", model),
        ("Provider", provider),
        ("Permission", permission),
        ("Isolation", isolation),
    ]
    right_rows: list[tuple[str, Any]] = [
        ("Workspace", str(workspace)),
        ("RAG Dir", str(rag)),
        ("Local RAG", _rag_status(rag, rag_active, rag_detail, rag_enabled)),
        ("Skills / Caps", caps),
    ]

    body = Table.grid(padding=(0, 1), expand=True)
    body.add_column(style=resolve_style("key"), width=_RUNTIME_KEY_WIDTH, no_wrap=True)
    body.add_column(style=resolve_style("value"), ratio=1, overflow="fold")
    for label, value in (*left_rows, *right_rows):
        body.add_row(Text(label), _runtime_cell(value))

    # A persistent footer area keeps the command footer attached to the runtime
    # panel for the full session, matching the fixture's intent that banner/
    # footer content stays present across application operation time.
    return Panel(
        body,
        title=Text("Model & Runtime Info", style=resolve_style("border.runtime")),
        subtitle=Text(footer_text, style=resolve_style("muted")),
        border_style=resolve_style("border.runtime"),
        padding=(0, 1),
        width=width,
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
    """Return the combined production ready screen.

    The reference UI does not print the banner and runtime facts as separate
    blocks. Keeping them in one renderable also lets the command footer travel
    with the runtime panel instead of being rediscovered from scattered prints.
    """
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
    "capability_icons",
    "figlet_banner",
    "field_text",
    "key_value_columns",
    "runtime_info_panel",
    "startup_rule",
    "startup_section",
    "ready_header",
    "welcome_panel",
]
