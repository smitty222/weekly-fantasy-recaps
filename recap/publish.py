"""Publishes each week's recap as a static web page under site/, which Vercel serves.

The weekly workflow commits site/ back to the repo; Vercel deploys it from there.
Pages carry noindex, so search engines skip them, but anyone with a link can open one.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .config import League
from .render import render_index
from .theme import recolor

SITE_DIR = Path(__file__).resolve().parent.parent / "site"
_WEEK = re.compile(r"^week-(\d+)\.html$")


def web_base() -> str | None:
    base = os.environ.get("RECAP_WEB_BASE", "").strip().rstrip("/")
    return base or None


def page_url(league: League, week: int, base: str | None = None) -> str | None:
    base = (base or web_base() or "").rstrip("/")
    return f"{base}/{league.slug}/week-{week:02d}" if base else None


def index_path(league: League) -> str:
    return f"/{league.slug}/"


def publish(league: League, week: int, html: str, site_dir: Path | None = None) -> Path:
    """Writes the week's page and rebuilds the league's list of weeks."""
    folder = (site_dir or SITE_DIR) / league.slug
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / f"week-{week:02d}.html"
    page.write_text(html)
    weeks = [int(m.group(1)) for f in folder.iterdir() if (m := _WEEK.match(f.name))]
    (folder / "index.html").write_text(recolor(
        render_index(league.name, league.slug, weeks, league.style.sign_off,
                     "MyFantasyLeague" if league.platform == "mfl" else "Sleeper"), league.colors))
    return page
