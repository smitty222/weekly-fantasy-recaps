"""Each league's colors. Pick a preset in the league's file, then change any single color:

    [colors]
    preset = "midnight"
    hot = "#f2b705"      # optional: any role below, as #rrggbb

The pages are laid out in the "turf" colors, and a league's own colors are swapped in
when a page or a share picture is written, so a league with no [colors] looks the same
as before.
"""

from __future__ import annotations

import re

# Role -> color. Everything a role touches:
#   night, turf, turf2  the dark scoreboard header, buttons and share pictures (darkest to lightest)
#   hot                 the accent: stripes, badges, stars, highlights
#   header_text         small text on the dark header
#   board_mute          muted text and lines on the dark header and share pictures
#   page, page_bg, line light backgrounds and dividers
#   note_bg, note_ink   the tinted notes ("best lineup would have won")
#   chalk               light text on dark
TURF = {
    "night": "#08301c", "turf": "#0f4a2c", "turf2": "#145c37", "hot": "#ff6a13",
    "header_text": "#c7d6cc", "board_mute": "#a9c0b1", "chalk": "#f3f6f2",
    "page": "#f6f7f4", "page_bg": "#e9ece8", "line": "#dfe4df",
    "note_bg": "#fff1e6", "note_ink": "#8a3300",
}

PRESETS: dict[str, dict[str, str]] = {
    "turf": TURF,
    # Navy and gold.
    "midnight": {
        "night": "#0a1a33", "turf": "#12305c", "turf2": "#173a6e", "hot": "#f2b705",
        "header_text": "#c5d0e0", "board_mute": "#9fb0c8", "chalk": "#f3f5f9",
        "page": "#f5f7fa", "page_bg": "#e6eaf0", "line": "#dde3eb",
        "note_bg": "#fff7db", "note_ink": "#7a5a00",
    },
    # Deep burgundy and amber.
    "taproom": {
        "night": "#2a0a12", "turf": "#4a1220", "turf2": "#5a1828", "hot": "#f5a623",
        "header_text": "#e3c7cd", "board_mute": "#c49aa4", "chalk": "#faf4f2",
        "page": "#f9f6f5", "page_bg": "#ede6e6", "line": "#e6dcdd",
        "note_bg": "#fff3e0", "note_ink": "#8a4b00",
    },
    # MyFantasyLeague's own look: its navy top bar and buttons, its red stripes and
    # headers, and its light gray pages.
    "mfl": {
        "night": "#000033", "turf": "#0d0d45", "turf2": "#1a1a5e", "hot": "#e8392f",
        "header_text": "#c9cbe0", "board_mute": "#a3a6c6", "chalk": "#f4f4f8",
        "page": "#f6f6f6", "page_bg": "#eeeeee", "line": "#dddddd",
        "note_bg": "#fbeaea", "note_ink": "#800000",
    },
}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def resolve(raw: dict | None) -> dict[str, str]:
    """The league's colors from its [colors] table. Unknown presets and bad colors fail loudly,
    so a typo shows in the run instead of quietly falling back."""
    raw = dict(raw or {})
    name = raw.pop("preset", "turf")
    if name not in PRESETS:
        raise ValueError(f"unknown color preset {name!r}; choose from {', '.join(PRESETS)}")
    colors = dict(PRESETS[name])
    for role, value in raw.items():
        if role not in TURF:
            raise ValueError(f"unknown color {role!r}; choose from {', '.join(TURF)}")
        if not _HEX.match(str(value)):
            raise ValueError(f"color {role} must look like #rrggbb, got {value!r}")
        colors[role] = str(value).lower()
    return colors


def recolor(html: str, colors: dict[str, str] | None) -> str:
    """Swaps the turf colors in a written page for the league's own. One pass, so a new color
    that happens to equal another old one is never swapped twice."""
    if not colors:
        return html
    swap = {TURF[r].lower(): colors[r] for r in TURF if colors.get(r, TURF[r]).lower() != TURF[r].lower()}
    if not swap:
        return html
    # The highlighted row is a see-through tint of the accent, written as rgba.
    hot = colors.get("hot", TURF["hot"]).lower()
    if hot != TURF["hot"]:
        r, g, b = rgb(hot)
        swap["rgba(255,106,19,"] = f"rgba({r},{g},{b},"
    pattern = re.compile("|".join(re.escape(k) for k in swap), re.IGNORECASE)
    return pattern.sub(lambda m: swap[m.group(0).lower()], html)


def rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))  # type: ignore[return-value]
