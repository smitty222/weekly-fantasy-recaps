"""Loads league settings from leagues/*.toml."""

from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import theme

LEAGUES_DIR = Path(__file__).resolve().parent.parent / "leagues"


@dataclass
class Style:
    tone: str = "friendly ribbing"
    length_words: int = 350
    sign_off: str = "The Recap Desk"
    nicknames: dict[str, str] = field(default_factory=dict)
    avoid: list[str] = field(default_factory=list)


@dataclass
class League:
    slug: str
    name: str
    platform: str
    league_id: str
    season: int
    first_recap_date: dt.date
    last_week: int
    enabled: bool = True
    apikey_secret: str | None = None
    sleeper_username: str | None = None
    mfl_host: str | None = None        # e.g. "www43.myfantasyleague.com", the league's own server
    playoff_teams: int | None = None
    model: str = "claude-opus-5-5"
    style: Style = field(default_factory=Style)
    delivery_mode: str = "preview"
    colors: dict[str, str] = field(default_factory=lambda: dict(theme.TURF))

    def week_for(self, today: dt.date) -> int | None:
        """The week whose games finished most recently, or None outside the season."""
        if today < self.first_recap_date:
            return None
        week = (today - self.first_recap_date).days // 7 + 1
        return week if week <= self.last_week else None


def load_league(path: Path) -> League:
    raw = tomllib.loads(path.read_text())
    style = Style(**raw.get("style", {}))
    first = raw["first_recap_date"]
    if isinstance(first, str):
        first = dt.date.fromisoformat(first)
    return League(
        slug=path.stem,
        name=raw["name"],
        platform=raw.get("platform", "mfl"),
        league_id=str(raw.get("league_id", "")).strip(),
        season=int(raw["season"]),
        first_recap_date=first,
        last_week=int(raw.get("last_week", 17)),
        enabled=bool(raw.get("enabled", True)),
        apikey_secret=raw.get("apikey_secret") or None,
        sleeper_username=str(raw.get("sleeper_username", "")).strip() or None,
        mfl_host=str(raw.get("mfl_host", "")).strip() or None,
        playoff_teams=int(raw["playoff_teams"]) if raw.get("playoff_teams") else None,
        model=raw.get("model", "claude-opus-5-5"),
        style=style,
        delivery_mode=raw.get("delivery", {}).get("mode", "preview"),
        colors=theme.resolve(raw.get("colors")),
    )


def load_leagues(only: str | None = None) -> list[League]:
    leagues = [load_league(p) for p in sorted(LEAGUES_DIR.glob("*.toml"))]
    if only:
        leagues = [lg for lg in leagues if lg.slug == only]
    return leagues
