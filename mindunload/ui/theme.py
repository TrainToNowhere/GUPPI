"""Nocturne — the design system this UI is built from.

Nocturne is a quiet, compact dark interface: a near-neutral blue-grey ground,
Inter at medium weight, soft 8px radii, and an accent used as a line and a glow
rather than a flood. Everything below is a translation of the design system's
token sheet into Flet; take colors, spacing and radii from here rather than
hard-coding a hex or a px value a token already carries.

Two rules from the system are easy to break by accident:

* the accent is never a fill on a large surface — primary actions are an accent
  *outline* on transparent (`primary_button`), never a filled button;
* headings stop at weight 500 — hierarchy comes from size and space, not bold.
"""

from __future__ import annotations

from typing import Callable

import flet as ft

# --- color roles ---------------------------------------------------------

BG = "#161826"
SURFACE = "#232532"
TEXT = "#e9e9ed"
ACCENT = "#9184d9"
ACCENT_2 = "#a7a1db"
DIVIDER = "#383946"  # 16% text over the ground

# Chrome grounds, sampled from the design mockups: the title bar and sidebar
# sit one step above the page ground, and a current sidebar entry one above
# that. These are the only values not already in the token sheet.
CHROME = "#1b1e2b"
NAV_ACTIVE = "#282b3f"

# Tonal ramps, generated in OKLCH on one shared lightness scale: the same step
# of any role carries the same visual weight. On this dark ground use 700-900
# for tinted fills and subtle borders, 500 as the base, 100-300 for text on
# those tints. Prefer a ramp step over an ad-hoc opacity.
NEUTRAL_100 = "#f3f5fe"
NEUTRAL_200 = "#e4e7f5"
NEUTRAL_300 = "#cfd3e5"
NEUTRAL_400 = "#b2b6ca"
NEUTRAL_500 = "#9397ab"
NEUTRAL_600 = "#75798c"
NEUTRAL_700 = "#595d6c"
NEUTRAL_800 = "#3f424d"
NEUTRAL_900 = "#292b31"

ACCENT_100 = "#f5f4ff"
ACCENT_200 = "#e7e5fe"
ACCENT_300 = "#d2cefd"
ACCENT_400 = "#b5abfc"
ACCENT_500 = "#968ae0"
ACCENT_600 = "#796cbf"
ACCENT_700 = "#5d5294"
ACCENT_800 = "#423a6a"
ACCENT_900 = "#2b2741"

# Muted copy: the neutral ramp rather than a translucent text color, so it
# keeps its value over both the ground and a surface.
TEXT_MUTED = NEUTRAL_500
TEXT_FAINT = NEUTRAL_600

# The system is mono and carries no status hues; these are the smallest
# additions that keep failures and priorities legible without raising the
# chroma of the interface. Each is a ramp-style pair: a light step for text on
# the ground, a deep step for tinted fills.
ERROR = "#e0929c"
ERROR_DEEP = "#4a2b33"
WARNING = "#e0bd92"
WARNING_DEEP = "#4a3b2b"
SUCCESS = "#92c8b0"

# --- spacing, radius, type ------------------------------------------------

# Density 0.70x — this system is dense on purpose.
SPACE_1 = 3
SPACE_2 = 6
SPACE_3 = 8
SPACE_4 = 11
SPACE_6 = 17
SPACE_8 = 22

RADIUS_SM = 4
RADIUS_MD = 8
RADIUS_LG = 14

FONT_BODY = "Inter"
FONT_HEADING = "Inter Medium"

# The type scale, at interface sizes. Headings use FONT_HEADING (weight 500 by
# virtue of the family) and never a heavier weight.
SIZE_H3 = 25
SIZE_H4 = 20
SIZE_H5 = 16
SIZE_H6 = 13  # the uppercase, letter-spaced section rule
SIZE_TITLE = 17  # card title
SIZE_BODY = 15
SIZE_SMALL = 13
SIZE_META = 11
SIZE_KICKER = 10

# Line heights and tracking from the system's base type: headings are tight and
# very slightly negative-tracked, body copy is airy.
LINE_HEADING = 1.12
LINE_BODY = 1.55
TRACK_HEADING = -0.015  # em; multiplied by the size at use
TRACK_UPPER = 0.08  # em, for the h6 rule
TRACK_KICKER = 0.10  # em

FONTS = {
    FONT_BODY: "/fonts/Inter-Regular.ttf",
    FONT_HEADING: "/fonts/Inter-Medium.ttf",
}


def _tint(color: str, amount: float) -> str:
    """A translucent wash of `color` — hovers, pressed states, backdrops."""
    return ft.Colors.with_opacity(amount, color)


# --- the Flet theme --------------------------------------------------------


def build() -> ft.Theme:
    return ft.Theme(
        font_family=FONT_BODY,
        use_material3=True,
        visual_density=ft.VisualDensity.COMPACT,
        color_scheme=ft.ColorScheme(
            primary=ACCENT,
            on_primary=BG,
            primary_container=ACCENT_800,
            on_primary_container=ACCENT_100,
            secondary=ACCENT_2,
            on_secondary=BG,
            secondary_container=ACCENT_900,
            on_secondary_container=ACCENT_200,
            tertiary=NEUTRAL_400,
            on_tertiary=BG,
            tertiary_container=NEUTRAL_800,
            on_tertiary_container=NEUTRAL_100,
            error=ERROR,
            on_error=BG,
            error_container=ERROR_DEEP,
            on_error_container=NEUTRAL_100,
            background=BG,
            on_background=TEXT,
            surface=BG,
            on_surface=TEXT,
            surface_variant=SURFACE,
            on_surface_variant=NEUTRAL_400,
            surface_container_lowest=BG,
            surface_container_low=SURFACE,
            surface_container=SURFACE,
            surface_container_high=NEUTRAL_900,
            surface_bright=NEUTRAL_800,
            surface_dim=BG,
            outline=NEUTRAL_700,
            outline_variant=NEUTRAL_800,
            shadow="#000000",
            scrim=_tint(NEUTRAL_900, 0.6),
            inverse_surface=NEUTRAL_200,
            on_inverse_surface=NEUTRAL_900,
            surface_tint=ft.Colors.TRANSPARENT,
        ),
        # Elevation on a dark ground is an edge plus ambient darkness, never a
        # tinted overlay — so surfaces stay flat and `card()` draws the edge.
        scaffold_bgcolor=BG,
        canvas_color=BG,
        card_color=SURFACE,
        divider_color=DIVIDER,
        hint_color=TEXT_FAINT,
        shadow_color="#000000",
        focus_color=ACCENT,
        hover_color=_tint(TEXT, 0.06),
        splash_color=_tint(ACCENT, 0.14),
        highlight_color=_tint(ACCENT, 0.10),
        card_theme=ft.CardTheme(
            color=SURFACE,
            elevation=0,
            surface_tint_color=ft.Colors.TRANSPARENT,
            margin=0,
            shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        ),
        divider_theme=ft.DividerTheme(color=DIVIDER, thickness=1, space=SPACE_4),
        # The rail stands in for the system's `.nav`: no indicator pill and no
        # edge — a destination is current because it is accent, exactly as
        # `.nav a[aria-current='page']` is.
        navigation_rail_theme=ft.NavigationRailTheme(
            bgcolor=BG,
            elevation=0,
            use_indicator=False,
            selected_label_text_style=ft.TextStyle(
                size=SIZE_SMALL, color=ACCENT, font_family=FONT_HEADING
            ),
            unselected_label_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT_MUTED),
        ),
        list_tile_theme=ft.ListTileTheme(
            icon_color=NEUTRAL_400,
            text_color=TEXT,
            shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
            content_padding=ft.padding.symmetric(SPACE_1, SPACE_3),
            min_vertical_padding=SPACE_2,
            title_text_style=ft.TextStyle(size=SIZE_BODY, color=TEXT, height=1.3),
            subtitle_text_style=ft.TextStyle(size=SIZE_META, color=TEXT_MUTED),
        ),
        dialog_theme=ft.DialogTheme(
            bgcolor=SURFACE,
            surface_tint_color=ft.Colors.TRANSPARENT,
            elevation=0,
            barrier_color=_tint(NEUTRAL_900, 0.6),
            shape=ft.RoundedRectangleBorder(radius=RADIUS_LG),
            title_text_style=ft.TextStyle(
                size=SIZE_H4, color=TEXT, font_family=FONT_HEADING
            ),
            content_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT),
        ),
        snackbar_theme=ft.SnackBarTheme(
            bgcolor=NEUTRAL_800,
            elevation=0,
            behavior=ft.SnackBarBehavior.FLOATING,
            action_text_color=ACCENT,
            content_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT),
            shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        ),
        progress_indicator_theme=ft.ProgressIndicatorTheme(
            color=ACCENT, circular_track_color=NEUTRAL_800, linear_track_color=NEUTRAL_800
        ),
        scrollbar_theme=ft.ScrollbarTheme(
            thumb_color=NEUTRAL_800,
            thickness=6,
            radius=RADIUS_SM,
            interactive=True,
        ),
        tooltip_theme=ft.TooltipTheme(
            text_style=ft.TextStyle(size=SIZE_META, color=TEXT),
            padding=ft.padding.symmetric(SPACE_1, SPACE_2),
            decoration=ft.BoxDecoration(
                bgcolor=NEUTRAL_800,
                border_radius=ft.border_radius.all(RADIUS_SM),
            ),
        ),
        floating_action_button_theme=ft.FloatingActionButtonTheme(
            # Small enough not to count as flooding, but it still takes the
            # outline treatment: an accent line on the surface, not a fill.
            bgcolor=SURFACE,
            foreground_color=ACCENT,
            splash_color=_tint(ACCENT, 0.18),
            hover_color=_tint(ACCENT, 0.12),
            elevation=0,
            hover_elevation=0,
            focus_elevation=0,
            highlight_elevation=0,
            shape=ft.RoundedRectangleBorder(radius=RADIUS_LG),
            enable_feedback=True,
        ),
        # Every button variant lands on the outline treatment, so a filled
        # button reached for by habit still cannot flood the accent.
        outlined_button_theme=ft.OutlinedButtonTheme(**_outline_button_theme()),
        filled_button_theme=ft.FilledButtonTheme(**_outline_button_theme()),
        elevated_button_theme=ft.ElevatedButtonTheme(**_outline_button_theme()),
        text_button_theme=ft.TextButtonTheme(**_ghost_button_theme()),
        icon_button_theme=ft.IconButtonTheme(
            foreground_color=NEUTRAL_400,
            hover_color=_tint(TEXT, 0.07),
            highlight_color=_tint(ACCENT, 0.18),
            focus_color=_tint(ACCENT, 0.12),
        ),
        checkbox_theme=ft.CheckboxTheme(
            check_color=BG,
            fill_color={
                ft.ControlState.SELECTED: ACCENT,
                ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
            },
            border_side=ft.BorderSide(1.5, NEUTRAL_600),
            shape=ft.RoundedRectangleBorder(radius=RADIUS_SM),
            overlay_color=_tint(ACCENT, 0.12),
        ),
        radio_theme=ft.RadioTheme(
            fill_color={
                ft.ControlState.SELECTED: ACCENT,
                ft.ControlState.DEFAULT: NEUTRAL_600,
            },
            overlay_color=_tint(ACCENT, 0.12),
        ),
        switch_theme=ft.SwitchTheme(
            thumb_color={
                ft.ControlState.SELECTED: ACCENT,
                ft.ControlState.DEFAULT: NEUTRAL_500,
            },
            track_color={
                ft.ControlState.SELECTED: ACCENT_800,
                ft.ControlState.DEFAULT: NEUTRAL_900,
            },
        ),
        data_table_theme=ft.DataTableTheme(
            divider_thickness=1,
            heading_text_style=ft.TextStyle(
                size=SIZE_META,
                color=TEXT_MUTED,
                letter_spacing=0.9,
                font_family=FONT_HEADING,
            ),
            data_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT),
            heading_row_color=ft.Colors.TRANSPARENT,
            data_row_color={ft.ControlState.HOVERED: _tint(TEXT, 0.04)},
            horizontal_margin=SPACE_2,
            column_spacing=SPACE_6,
        ),
        # No date_picker_theme: in flet 0.28.3 even an empty DatePickerTheme()
        # fails to parse and blanks the app, so the date picker is left to
        # Material's dark defaults, which the ColorScheme above still tints.
        time_picker_theme=ft.TimePickerTheme(
            bgcolor=SURFACE,
            elevation=0,
            shape=ft.RoundedRectangleBorder(radius=RADIUS_LG),
        ),
        text_theme=ft.TextTheme(
            body_large=ft.TextStyle(size=SIZE_BODY, color=TEXT, height=LINE_BODY),
            body_medium=ft.TextStyle(size=SIZE_SMALL, color=TEXT, height=LINE_BODY),
            body_small=ft.TextStyle(size=SIZE_META, color=TEXT_MUTED, height=LINE_BODY),
            title_large=ft.TextStyle(size=SIZE_H4, font_family=FONT_HEADING, color=TEXT,
                                     height=LINE_HEADING, letter_spacing=SIZE_H4 * TRACK_HEADING),
            title_medium=ft.TextStyle(size=SIZE_TITLE, font_family=FONT_HEADING, color=TEXT,
                                      height=LINE_HEADING),
            title_small=ft.TextStyle(size=SIZE_H5, font_family=FONT_HEADING, color=TEXT,
                                     height=LINE_HEADING),
            label_large=ft.TextStyle(size=SIZE_SMALL, font_family=FONT_HEADING, color=TEXT),
            label_medium=ft.TextStyle(size=SIZE_META, color=TEXT_MUTED),
            label_small=ft.TextStyle(size=SIZE_KICKER, color=TEXT_MUTED),
        ),
    )


def _outline_button_theme() -> dict:
    """The button themes take flat fields rather than a ButtonStyle, so the
    outline treatment is spelled twice: once here for the app-wide default,
    once in `_accent_outline_style` for buttons that carry their own style."""
    return dict(
        bgcolor=ft.Colors.TRANSPARENT,
        foreground_color=ACCENT,
        icon_color=ACCENT,
        disabled_foreground_color=_tint(TEXT, 0.45),
        disabled_icon_color=_tint(TEXT, 0.45),
        disabled_bgcolor=ft.Colors.TRANSPARENT,
        # A plain color, not a per-state map: flet 0.28's *button theme* fields
        # take a single color, and a ControlState dict here makes the Dart side
        # throw while parsing the theme — which blanks the whole app (the
        # release client paints Flutter's grey ErrorWidget). Per-state tints
        # still work at control level, in `_accent_outline_style` below.
        overlay_color=_tint(ACCENT, 0.14),
        border_side=ft.BorderSide(1, ACCENT),
        shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        padding=ft.padding.symmetric(SPACE_2, int(SPACE_3 * 1.2)),
        elevation=0,
        shadow_color=ft.Colors.TRANSPARENT,
        surface_tint_color=ft.Colors.TRANSPARENT,
        text_style=ft.TextStyle(size=14, font_family=FONT_HEADING),
        icon_size=16,
    )


def _ghost_button_theme() -> dict:
    return dict(
        bgcolor=ft.Colors.TRANSPARENT,
        foreground_color=ACCENT,
        icon_color=ACCENT,
        disabled_foreground_color=_tint(TEXT, 0.45),
        overlay_color=_tint(ACCENT, 0.12),  # see `_outline_button_theme`
        shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        padding=ft.padding.symmetric(SPACE_2, SPACE_1),
        elevation=0,
        surface_tint_color=ft.Colors.TRANSPARENT,
        text_style=ft.TextStyle(size=14, font_family=FONT_HEADING),
        icon_size=16,
    )


def _accent_outline_style() -> ft.ButtonStyle:
    """The primary action: an accent outline on transparent, never a fill."""
    return ft.ButtonStyle(
        color={
            ft.ControlState.DEFAULT: ACCENT,
            ft.ControlState.DISABLED: _tint(TEXT, 0.45),
        },
        bgcolor={
            ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
            ft.ControlState.HOVERED: _tint(ACCENT, 0.12),
            ft.ControlState.PRESSED: _tint(ACCENT, 0.22),
        },
        overlay_color=ft.Colors.TRANSPARENT,
        side={
            ft.ControlState.DEFAULT: ft.BorderSide(1, ACCENT),
            ft.ControlState.DISABLED: ft.BorderSide(1, _tint(ACCENT, 0.45)),
        },
        shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        padding=ft.padding.symmetric(SPACE_2, int(SPACE_3 * 1.2)),
        elevation=0,
        shadow_color=ft.Colors.TRANSPARENT,
        surface_tint_color=ft.Colors.TRANSPARENT,
        text_style=ft.TextStyle(size=14, font_family=FONT_HEADING),
        icon_size=16,
    )


def _ghost_style() -> ft.ButtonStyle:
    """The quiet action: accent label, no border, tinted on hover."""
    return ft.ButtonStyle(
        color={
            ft.ControlState.DEFAULT: ACCENT,
            ft.ControlState.DISABLED: _tint(TEXT, 0.45),
        },
        bgcolor={
            ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
            ft.ControlState.HOVERED: _tint(ACCENT, 0.10),
            ft.ControlState.PRESSED: _tint(ACCENT, 0.18),
        },
        overlay_color=ft.Colors.TRANSPARENT,
        shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        padding=ft.padding.symmetric(SPACE_2, SPACE_1),
        text_style=ft.TextStyle(size=14, font_family=FONT_HEADING),
        icon_size=16,
    )


def _secondary_style() -> ft.ButtonStyle:
    """A neutral outline, for actions that must not read as the primary one."""
    return ft.ButtonStyle(
        color={
            ft.ControlState.DEFAULT: TEXT,
            ft.ControlState.DISABLED: _tint(TEXT, 0.45),
        },
        bgcolor={
            ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
            ft.ControlState.HOVERED: _tint(TEXT, 0.07),
            ft.ControlState.PRESSED: _tint(TEXT, 0.14),
        },
        overlay_color=ft.Colors.TRANSPARENT,
        icon_color=NEUTRAL_400,  # a neutral outline keeps a neutral icon
        side=ft.BorderSide(1, DIVIDER),
        shape=ft.RoundedRectangleBorder(radius=RADIUS_MD),
        padding=ft.padding.symmetric(SPACE_2, int(SPACE_3 * 1.2)),
        text_style=ft.TextStyle(size=14, font_family=FONT_HEADING),
        icon_size=16,
    )


def apply(page: ft.Page) -> None:
    """Put the system on the page: fonts, theme, ground."""
    page.fonts = FONTS
    page.theme_mode = ft.ThemeMode.DARK
    page.theme = build()
    page.dark_theme = page.theme
    page.bgcolor = BG
    page.padding = 0
    page.window.bgcolor = BG


def ground(content: ft.Control) -> ft.Stack:
    """The lit ground.

    The system's grounds are not flat fills: the templates paint an
    accent-tinted bloom from the top right and a black fall-off at the lower
    left over the ground token — "soft gradient depth rather than flat fills",
    shade rather than color. Everything the app draws sits on this.
    """
    return ft.Stack(
        [
            ft.Container(expand=True, bgcolor=BG),
            ft.Container(
                expand=True,
                gradient=ft.RadialGradient(
                    center=ft.alignment.Alignment(0.64, -1.1),
                    radius=1.5,  # the template's 1200x720 bloom, at window scale
                    colors=[_tint(ACCENT_900, 0.75), ft.Colors.TRANSPARENT],
                    stops=[0.0, 0.6],
                ),
            ),
            ft.Container(
                expand=True,
                gradient=ft.RadialGradient(
                    center=ft.alignment.Alignment(-1.2, 1.0),
                    radius=1.0,
                    colors=[_tint("#000000", 0.30), ft.Colors.TRANSPARENT],
                    stops=[0.0, 0.55],
                ),
            ),
            content,
        ],
        expand=True,
    )


# --- building blocks -------------------------------------------------------
#
# Build with these rather than inventing parallel ones; they are the Flet
# equivalents of the system's `.card`, `.btn`, `.tag`, `.input` and `.hr`.


def card(content: ft.Control, padding: int = SPACE_3, **kwargs) -> ft.Container:
    """A surface-filled card. Elevation here is the hairline edge plus the
    ground's own darkness — the system never stacks shadows on a dark ground.
    """
    return ft.Container(
        content=content,
        bgcolor=SURFACE,
        border=ft.border.all(1, NEUTRAL_800),
        border_radius=RADIUS_MD,
        padding=padding,
        **kwargs,
    )


def row_card(tile: ft.Control) -> ft.Container:
    """A card holding one clickable list tile: the tile paints its own padding
    and hover ink, so the card carries only the surface and the edge."""
    return card(tile, padding=ft.padding.symmetric(SPACE_1, 0))


def heading(value: str, size: int = SIZE_H4) -> ft.Text:
    """A heading. Size and space carry the hierarchy — never a heavier weight."""
    return ft.Text(
        value,
        style=ft.TextStyle(
            size=size,
            font_family=FONT_HEADING,
            color=TEXT,
            height=LINE_HEADING,
            letter_spacing=size * TRACK_HEADING,
        ),
    )


# The section mark's dash. The templates hang a solid 44px accent rule in the
# page gutter beside the label; an app column has no gutter to hang into, so it
# leads the label inline at the same weight.
DASH_WIDTH = 28


def section_title(value: str, top: int = SPACE_6) -> ft.Container:
    """The mark that opens a section: a solid accent dash and an uppercase,
    letter-spaced label in the accent.

    This is the system's section wayfinding — "the accent is a line and a
    mark". It is also what separates sections here: there are no dividers, so
    the space above this mark is the separator.
    """
    return ft.Container(
        ft.Row(
            [
                ft.Container(width=DASH_WIDTH, height=1, bgcolor=ACCENT),
                ft.Text(
                    value.upper(),
                    style=ft.TextStyle(
                        size=SIZE_H6,
                        color=ACCENT,
                        letter_spacing=SIZE_H6 * 0.06,
                    ),
                ),
            ],
            spacing=SPACE_3,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        padding=ft.padding.only(top=top, bottom=SPACE_3),
    )


def kicker(value: str, color: str = ACCENT) -> ft.Text:
    """The small uppercase label above a card's title."""
    return ft.Text(
        value.upper(),
        style=ft.TextStyle(
            size=SIZE_KICKER, color=color, letter_spacing=SIZE_KICKER * TRACK_KICKER
        ),
    )


def body(value: str, **kwargs) -> ft.Text:
    """A card's own copy: one step down in size, a shade off full strength."""
    return ft.Text(
        value,
        style=ft.TextStyle(size=SIZE_SMALL, color=NEUTRAL_300, height=LINE_BODY),
        **kwargs,
    )


def muted(value: str, size: int = SIZE_SMALL, **kwargs) -> ft.Text:
    """Secondary copy. The system prefers a muted tone over italics."""
    return ft.Text(
        value,
        style=ft.TextStyle(size=size, color=TEXT_MUTED, height=LINE_BODY),
        **kwargs,
    )


def empty_state(value: str) -> ft.Container:
    return ft.Container(muted(value), padding=SPACE_8)


def tag(value: str, fill: str = ACCENT_800, color: str = ACCENT_100) -> ft.Container:
    """A small label tinted from a ramp — the deep step filled, the light step
    for its text."""
    return ft.Container(
        ft.Text(value, style=ft.TextStyle(size=SIZE_META, color=color)),
        bgcolor=fill,
        border_radius=int(RADIUS_MD * 0.75),
        padding=ft.padding.symmetric(3, 10),
    )


def outline_tag(value: str, color: str = ACCENT) -> ft.Container:
    return ft.Container(
        ft.Text(value, style=ft.TextStyle(size=SIZE_META, color=color)),
        border=ft.border.all(1, color),
        border_radius=int(RADIUS_MD * 0.75),
        padding=ft.padding.symmetric(3, 10),
    )


# No rule/divider helpers on purpose: "this system has no dividers — separate
# sections with whitespace from the spacing scale, not with rules or boxes"
# (foundations/layout.html). Use `section_title`, whose leading space is the
# separator, or a gap from the spacing scale.


def chip(label: str, active: bool = False, on_click=None) -> ft.Container:
    """A filter chip. The current one is the deep accent step filled — small
    enough to be a mark rather than a flood."""
    return ft.Container(
        ft.Text(
            label,
            style=ft.TextStyle(
                size=SIZE_SMALL,
                color=ACCENT_100 if active else TEXT_MUTED,
                font_family=FONT_HEADING if active else None,
            ),
        ),
        bgcolor=ACCENT_800 if active else SURFACE,
        border_radius=999,
        padding=ft.padding.symmetric(SPACE_2, SPACE_4),
        on_click=on_click,
        ink=False,
    )


def count_badge(value: int | str) -> ft.Container:
    """The small count that trails a sidebar entry or a tile's title."""
    return ft.Container(
        ft.Text(str(value), style=ft.TextStyle(size=SIZE_META, color=TEXT_MUTED)),
        bgcolor=_tint(TEXT, 0.06),
        border_radius=999,
        padding=ft.padding.symmetric(1, SPACE_2),
    )


def page_title(title: str, subtitle: str | None = None) -> ft.Column:
    """A view's opening: the name, and one line saying what the view is."""
    rows: list[ft.Control] = [heading(title, SIZE_H3)]
    if subtitle:
        rows.append(muted(subtitle))
    return ft.Column(rows, tight=True, spacing=SPACE_1)


def markdown(value: str, **kwargs) -> ft.Markdown:
    """Model answers arrive as Markdown; without a sheet Flet paints links in
    Flutter's default blue, the one color the system has no room for."""
    return ft.Markdown(
        value,
        selectable=True,
        # A single newline is a line break here. CommonMark would swallow it
        # into the paragraph, which is right for prose and wrong for everything
        # this app renders: a note is typed line by line, and a day plan is a
        # list. Block markup (headings, bullets) is unaffected either way.
        soft_line_break=True,
        md_style_sheet=ft.MarkdownStyleSheet(
            # A model's answer is a card's body copy: one step off full strength.
            p_text_style=ft.TextStyle(size=SIZE_SMALL, color=NEUTRAL_300, height=LINE_BODY),
            a_text_style=ft.TextStyle(size=SIZE_SMALL, color=ACCENT_300),
            code_text_style=ft.TextStyle(size=SIZE_META, color=ACCENT_300),
            em_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT_MUTED),
            strong_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT, font_family=FONT_HEADING),
            list_bullet_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT_MUTED),
            blockquote_text_style=ft.TextStyle(size=SIZE_SMALL, color=TEXT_MUTED),
            h1_text_style=ft.TextStyle(size=SIZE_H4, color=TEXT, font_family=FONT_HEADING),
            h2_text_style=ft.TextStyle(size=SIZE_TITLE, color=TEXT, font_family=FONT_HEADING),
            h3_text_style=ft.TextStyle(size=SIZE_H5, color=TEXT, font_family=FONT_HEADING),
            block_spacing=SPACE_3,
        ),
        **kwargs,
    )


def primary_button(text: str, **kwargs) -> ft.OutlinedButton:
    return ft.OutlinedButton(text, style=_accent_outline_style(), **kwargs)


def secondary_button(text: str, **kwargs) -> ft.OutlinedButton:
    return ft.OutlinedButton(text, style=_secondary_style(), **kwargs)


def ghost_button(text: str, **kwargs) -> ft.TextButton:
    return ft.TextButton(text, style=_ghost_style(), **kwargs)


def text_field(**kwargs) -> ft.TextField:
    """A field on the surface: hairline border, accent on focus and caret."""
    kwargs.setdefault("text_size", 14)
    return ft.TextField(
        bgcolor=SURFACE,
        filled=True,
        border_radius=RADIUS_MD,
        border_color=DIVIDER,
        focused_border_color=ACCENT,
        cursor_color=ACCENT,
        color=TEXT,
        border_width=1,
        focused_border_width=1,
        content_padding=ft.padding.symmetric(SPACE_2, 10),
        label_style=ft.TextStyle(size=12, color=NEUTRAL_400),
        hint_style=ft.TextStyle(size=14, color=TEXT_FAINT),
        error_style=ft.TextStyle(size=SIZE_META, color=ERROR),
        **kwargs,
    )


def dropdown(**kwargs) -> ft.Dropdown:
    kwargs.setdefault("text_size", 14)
    return ft.Dropdown(
        bgcolor=SURFACE,
        filled=True,
        border_radius=RADIUS_MD,
        border_color=DIVIDER,
        focused_border_color=ACCENT,
        color=TEXT,
        border_width=1,
        focused_border_width=1,
        content_padding=ft.padding.symmetric(SPACE_2, 10),
        label_style=ft.TextStyle(size=12, color=NEUTRAL_400),
        error_style=ft.TextStyle(size=SIZE_META, color=ERROR),
        **kwargs,
    )


def notice(
    message: str,
    icon: str,
    tone: str = "warning",
    action: tuple[str, Callable] | None = None,
) -> ft.Container:
    """A full-width banner over the content: a tinted ground, an edge in the
    same family, no shadow."""
    fill, line, mark = {
        "warning": (WARNING_DEEP, "#5c4a36", WARNING),
        "error": (ERROR_DEEP, "#5c3740", ERROR),
        "neutral": (NEUTRAL_900, NEUTRAL_800, NEUTRAL_400),
    }[tone]
    controls: list[ft.Control] = [
        ft.Icon(icon, color=mark, size=18),
        ft.Text(message, expand=True, size=SIZE_SMALL, color=TEXT),
    ]
    if action is not None:
        label, handler = action
        controls.append(ghost_button(label, on_click=handler))
    return ft.Container(
        ft.Row(controls, spacing=SPACE_3),
        bgcolor=fill,
        border=ft.border.all(1, line),
        border_radius=RADIUS_MD,
        padding=ft.padding.symmetric(SPACE_2, SPACE_4),
        margin=ft.margin.only(SPACE_4, SPACE_4, SPACE_4, 0),
    )
