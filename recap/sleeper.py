"""Reads league data from Sleeper's public API (https://docs.sleeper.com).

Sleeper's read API needs no key or sign-in: anyone with a league ID can read
its rosters, matchups and scores. It asks callers to stay under 1,000 requests
a minute and to fetch the full player list at most once a day; one recap uses
six requests.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

API = "https://api.sleeper.app/v1"
USER_AGENT = "fantasy-recaps/0.1"


def _get(path: str):
    req = urllib.request.Request(f"{API}{path}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def find_league_id(username: str, season: int, league_name: str) -> str:
    """Finds a league by its name among a Sleeper user's leagues for a season."""
    user = _get(f"/user/{urllib.parse.quote(username)}")
    if not user or "user_id" not in user:
        raise RuntimeError(f"no Sleeper user named '{username}'")
    leagues = _get(f"/user/{user['user_id']}/leagues/nfl/{season}") or []
    if len(leagues) == 1:
        return str(leagues[0]["league_id"])
    wanted = league_name.strip().lower()
    matches = [lg for lg in leagues if (lg.get("name") or "").strip().lower() == wanted]
    if len(matches) == 1:
        return str(matches[0]["league_id"])
    names = ", ".join(sorted(lg.get("name") or "?" for lg in leagues)) or "none"
    raise RuntimeError(f"couldn't pick one league named '{league_name}' for {username} "
                       f"in {season} (their leagues: {names}); set league_id instead")


class SleeperClient:
    def __init__(self, league_id: str, username: str | None = None):
        self.league_id = league_id
        self.username = username

    def fetch_week(self, week: int) -> dict:
        """Everything the recap needs for one finished week, as raw Sleeper JSON."""
        base = f"/league/{self.league_id}"
        league = _get(base)
        if not league:
            raise RuntimeError(f"no Sleeper league with ID {self.league_id}")
        users = _get(f"{base}/users") or []
        rosters = _get(f"{base}/rosters") or []
        matchups = _get(f"{base}/matchups/{week}") or []
        wanted = {pid for m in matchups for pid in (m.get("players") or []) if pid}
        all_players = _get("/players/nfl") or {}
        players = {pid: all_players[pid] for pid in wanted if pid in all_players}
        return {"platform": "sleeper", "league": league, "users": users,
                "rosters": rosters, "matchups": matchups, "players": players}

    def fetch_season(self, week: int) -> dict:
        """Every week up to `week`, the next week's pairings and the waiver moves:
        what the weekly dashboard needs. About 2 requests per week played."""
        base = f"/league/{self.league_id}"
        league = _get(base)
        if not league:
            raise RuntimeError(f"no Sleeper league with ID {self.league_id}")
        users = _get(f"{base}/users") or []
        rosters = _get(f"{base}/rosters") or []
        weeks, transactions = {}, {}
        for w in range(1, week + 1):
            weeks[str(w)] = _get(f"{base}/matchups/{w}") or []
            transactions[str(w)] = _get(f"{base}/transactions/{w}") or []
        next_week = _get(f"{base}/matchups/{week + 1}") or [] if week < 18 else []
        wanted = {pid for ms in weeks.values() for m in ms for pid in (m.get("players") or []) if pid}
        wanted |= {pid for ts in transactions.values() for t in ts for pid in (t.get("adds") or {})}
        try:
            history = self.fetch_history(league)
        except Exception as exc:  # history is a bonus; the week's recap still goes out
            print(f"  note: couldn't load earlier seasons ({exc})")
            history = []
        wanted |= {pid for s in history for ms in s["weeks"].values() for m in ms
                   for pid in (m.get("starters") or []) if pid}
        all_players = _get("/players/nfl") or {}
        players = {pid: _slim(all_players[pid]) for pid in wanted if pid in all_players}
        return {"platform": "sleeper", "league": league, "users": users, "rosters": rosters,
                "weeks": weeks, "next_week": next_week, "transactions": transactions,
                "players": players, "history": history}

    def fetch_history(self, league: dict, max_seasons: int = 25) -> list[dict]:
        """Every earlier season Sleeper links to this league, oldest first: its teams,
        regular-season matchups and winners bracket. About 17 requests a season."""
        seasons, seen = [], set()
        ids = []
        prev = league.get("previous_league_id")
        while prev and str(prev) != "0" and prev not in seen and len(ids) < max_seasons:
            seen.add(prev)
            past = _get(f"/league/{prev}")
            if not past:
                break
            ids.append((prev, past))
            prev = past.get("previous_league_id")
        how = "linked seasons"
        if not ids and self.username:
            ids = self._same_league_earlier(league, seen, max_seasons)
            how = f"{self.username}'s earlier leagues with the same name or members"
        print(f"  history: {len(ids)} earlier season(s) from {how}"
              + (f": {', '.join(str(p.get('season')) for _, p in ids)}" if ids else ""))
        for lid, past in ids:
            base = f"/league/{lid}"
            settings = past.get("settings") or {}
            last = int(settings.get("playoff_week_start") or 15) - 1
            weeks = {}
            for w in range(1, last + 1):
                ms = _get(f"{base}/matchups/{w}") or []
                if any((m.get("points") or m.get("custom_points")) for m in ms):
                    weeks[str(w)] = ms
            seasons.append({"league": past, "users": _get(f"{base}/users") or [],
                            "rosters": _get(f"{base}/rosters") or [], "weeks": weeks,
                            "winners_bracket": _get(f"{base}/winners_bracket") or []})
        seasons.sort(key=lambda x: str(x["league"].get("season")))
        return seasons

    def _same_league_earlier(self, league: dict, seen: set, max_seasons: int) -> list:
        """When Sleeper hasn't linked the seasons, look through the commissioner's own
        leagues in earlier years (Sleeper started in 2017) for the one with this league's
        name, or failing that most of the same members."""
        user = _get(f"/user/{urllib.parse.quote(self.username)}")
        if not user or "user_id" not in user:
            return []
        name = (league.get("name") or "").strip().lower()
        members = {u["user_id"] for u in _get(f"/league/{self.league_id}/users") or []}
        found = []
        year = int(league.get("season") or 0) - 1
        while year >= 2017 and len(found) < max_seasons:
            candidates = _get(f"/user/{user['user_id']}/leagues/nfl/{year}") or []
            pick = next((lg for lg in candidates
                         if (lg.get("name") or "").strip().lower() == name), None)
            if pick is None and members:
                def overlap(lg):
                    ids = {u["user_id"] for u in _get(f"/league/{lg['league_id']}/users") or []}
                    return len(ids & members) / len(members)
                scored = [(overlap(lg), lg) for lg in candidates]
                scored = [x for x in scored if x[0] >= 0.6]
                pick = max(scored, key=lambda x: x[0])[1] if scored else None
            if pick and pick["league_id"] not in seen:
                seen.add(pick["league_id"])
                found.append((pick["league_id"], _get(f"/league/{pick['league_id']}") or pick))
            year -= 1
        return found


def _slim(p: dict) -> dict:
    """Just the parts of a player the recap shows, so saved data stays small."""
    keep = ("full_name", "first_name", "last_name", "position", "fantasy_positions")
    return {k: p[k] for k in keep if k in p}


def week_view(season: dict, week: int) -> dict:
    """The one-week shape that build_facts reads, cut from a fetch_season result."""
    return {"platform": "sleeper", "league": season["league"], "users": season["users"],
            "rosters": season["rosters"], "matchups": season["weeks"].get(str(week), []),
            "players": season["players"]}
