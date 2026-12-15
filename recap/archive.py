"""League history from before the league was on Sleeper.

Some leagues moved to Sleeper from another site, and Sleeper's public data doesn't
include the seasons played there. For those, data/<league>/ holds the old seasons:

  seasons.csv  one row per team per season: final finish, regular-season record and
               points for and against. Fill it in from the league's own record sheet.
  league.json  one entry per seat (a spot in the league that keeps its history when a
               new manager takes it over): the names it goes by on Sleeper, so this
               season's teams can be matched to it, and its best and worst single week.

Nothing here is fetched; the files are the league's own records.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_archive(slug: str, data_dir: Path | None = None) -> dict | None:
    """The league's pre-Sleeper seasons, or None if the league has no archive."""
    folder = (data_dir or DATA_DIR) / slug
    seasons_file, league_file = folder / "seasons.csv", folder / "league.json"
    if not seasons_file.exists() or not league_file.exists():
        return None
    info = json.loads(league_file.read_text())
    rows = []
    with seasons_file.open(newline="") as f:
        for r in csv.DictReader(f):
            rows.append({
                "season": int(r["season"]), "finish": int(r["finish"]), "seat": r["seat"],
                "team": r["team"], "manager": r.get("manager") or "",
                "current": r["current_manager"].strip().lower() in ("yes", "y", "true", "1"),
                "w": int(r["w"]), "l": int(r["l"]), "t": int(r["t"] or 0),
                "pf": float(r["pf"]), "pa": float(r["pa"]),
            })
    if not rows:
        return None
    return {
        "seasons": rows,
        "seats": info.get("seats") or {},
        "first_season": int(info.get("first_season") or min(r["season"] for r in rows)),
        "last_season": max(r["season"] for r in rows),
        "ppr_from": int(info.get("ppr_from") or 0),
        "notes": info.get("notes") or [],
    }


def _key(name: str) -> str:
    """Team names compared loosely: case, curly quotes, spacing and a leading "The" ignored."""
    s = (name or "").lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"^the\s+", "", s.strip())
    return re.sub(r"[^a-z0-9]", "", s)


def match_seats(archive: dict, teams: dict, users: dict | None = None) -> dict:
    """Which seat each of this season's teams sits in.

    teams: roster key -> team name; users: roster key -> Sleeper display name.
    Matches on the seat's listed names first, then on the seat's team names in the archive.
    """
    listed = {}
    for seat, info in archive["seats"].items():
        for n in info.get("match") or []:
            listed.setdefault(_key(n), seat)
    past = {}
    for r in sorted(archive["seasons"], key=lambda r: r["season"]):
        past[_key(r["team"])] = r["seat"]
    found, taken = {}, set()
    for rid, team in teams.items():
        names = [team, (users or {}).get(rid) or ""]
        seat = next((listed[_key(n)] for n in names if n and _key(n) in listed), None)
        if seat is None:
            seat = next((past[_key(n)] for n in names if n and _key(n) in past), None)
        if seat and seat not in taken:
            found[rid] = seat
            taken.add(seat)
    return found
