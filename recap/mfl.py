"""Reads league data from the MyFantasyLeague (MFL) API.

Only read ("export") requests are used here. Requests go to api.myfantasyleague.com,
which redirects to the league's own host. JSON field names below follow MFL's
export formats; the first real run confirms them.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

API_HOST = "https://api.myfantasyleague.com"
USER_AGENT = "fantasy-recaps/0.1"


class MFLStopped(RuntimeError):
    """MFL said there were too many requests. Nothing more is asked of it this run."""


def as_list(value) -> list:
    """MFL's JSON turns one-item lists into a bare object. Undo that."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


class MFLClient:
    def __init__(self, season: int, league_id: str, apikey: str | None = None,
                 pause_seconds: float = 1.0, host: str | None = None):
        self.host = f"https://{host}" if host else API_HOST
        self.season = season
        self.league_id = league_id
        self.apikey = apikey
        self.pause_seconds = pause_seconds  # MFL asks for a second between requests
        self.cache: dict = {}               # each request at most once a run
        self.stopped = False
        self.last_call = 0.0

    def export(self, type_: str, **params) -> dict:
        """One read request. MFL's rules for API users: a second between requests, no
        retrying a failed request, and back off when told there are too many. So a request
        is never sent twice in a run, and after a "too many requests" answer no more go out."""
        if self.stopped:
            raise MFLStopped("MFL asked us to slow down earlier in this run, so no more requests")
        query = {"TYPE": type_, "L": self.league_id, "JSON": "1", **params}
        key = urllib.parse.urlencode(query)
        if key in self.cache:  # asked already this run: same answer, or the same failure
            if isinstance(self.cache[key], Exception):
                raise self.cache[key]
            return self.cache[key]
        if self.apikey:
            query["APIKEY"] = self.apikey
        url = f"{self.host}/{self.season}/export?{urllib.parse.urlencode(query)}"
        wait = self.pause_seconds - (time.monotonic() - self.last_call)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                self.stopped = True
                raise MFLStopped(f"MFL answered {exc.code} (too many requests) to {type_}; "
                                 "stopping for this run") from None
            failure = RuntimeError(self._scrub(f"MFL {type_} request failed: {exc}"))
        except Exception as exc:  # never let the key reach the log
            failure = RuntimeError(self._scrub(f"MFL {type_} request failed: {exc}"))
        else:
            failure = (RuntimeError(self._scrub(f"MFL {type_} error: {data['error']}"))
                       if "error" in data else None)
        finally:
            self.last_call = time.monotonic()
        self.cache[key] = failure or data
        if failure:
            raise failure
        return data

    def _scrub(self, text: str) -> str:
        return text.replace(self.apikey, "[key]") if self.apikey else text

    def fetch_week(self, week: int) -> dict:
        """Everything the recap needs for one finished week, as raw MFL JSON."""
        league = self.export("league")
        results = self.export("weeklyResults", W=str(week))
        standings = self.export("leagueStandings")
        player_ids = sorted({
            p["id"]
            for m in as_list(results.get("weeklyResults", {}).get("matchup"))
            for f in as_list(m.get("franchise"))
            for p in as_list(f.get("player"))
            if "id" in p
        })
        players = {"players": {"player": []}}
        if player_ids:
            players = self.export("players", PLAYERS=",".join(player_ids))
        return {"league": league, "weeklyResults": results,
                "leagueStandings": standings, "players": players}

    def fetch_season(self, week: int, playoff_teams: int | None = None) -> dict:
        """Every week up to `week`, next week's pairings and the pickups, turned into the
        same shape Sleeper's fetch_season gives, so the full dashboard and share pages work.
        About 2 requests per week played, a second apart."""
        league = self.export("league").get("league", {})
        standings = self.export("leagueStandings")
        weeks, transactions = {}, {}
        for w in range(1, week + 1):
            weeks[str(w)] = matchups_from_results(self.export("weeklyResults", W=str(w)))
            try:
                transactions[str(w)] = pickups_from_transactions(
                    self.export("transactions", W=str(w)))
            except MFLStopped:
                raise
            except Exception as exc:  # pickups are a bonus
                print(f"  note: couldn't read week {w} pickups ({exc})")
                transactions[str(w)] = []
        next_week = []
        try:
            next_week = matchups_from_schedule(self.export("schedule", W=str(week + 1)))
        except MFLStopped:
            raise
        except Exception as exc:
            print(f"  note: couldn't read next week's games ({exc})")
        wanted = {pid for ms in weeks.values() for m in ms for pid in m["players"]}
        wanted |= {pid for ts in transactions.values() for t in ts for pid in t["adds"]}
        players = {}
        ids = sorted(wanted)
        for i in range(0, len(ids), 150):
            got = self.export("players", PLAYERS=",".join(ids[i:i + 150]))
            for p in as_list(got.get("players", {}).get("player")):
                players[p["id"]] = slim_player(p)
        return season_from_mfl(league, standings, weeks, next_week, transactions, players,
                               playoff_teams, self.season)


POSITION = {"PK": "K", "Def": "DEF", "DEF": "DEF", "TMDEF": "DEF"}


def _pos(raw: str | None) -> str:
    raw = raw or "?"
    return POSITION.get(raw, raw.upper())


def _float(v) -> float:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0


def slim_player(p: dict) -> dict:
    """An MFL player ("Last, First") in the slim Sleeper shape the dashboard reads."""
    name = p.get("name") or ""
    if "," in name:
        last, first = name.split(",", 1)
        name = f"{first.strip()} {last.strip()}"
    pos = _pos(p.get("position"))
    return {"full_name": name, "position": pos, "fantasy_positions": [pos]}


def lineup_slots(starters: dict) -> list[str]:
    """MFL lineup rules ("RB" 2-3, "WR" 3-4, 9 starters in all) as Sleeper-style slots.
    Each position gets its minimum; the spots left over are flex slots named like
    "RB|WR|TE", listing every position that may go past its minimum."""
    slots, flexible, used = [], [], 0
    for p in as_list((starters or {}).get("position")):
        name = _pos(p.get("name"))
        lo, _, hi = str(p.get("limit") or "1").partition("-")
        lo, hi = int(lo or 0), int(hi or lo or 0)
        slots += [name] * lo
        used += lo
        if hi > lo:
            flexible.append(name)
    total = int(_float((starters or {}).get("count")) or used)
    if total > used and flexible:
        slots += ["|".join(flexible)] * (total - used)
    return slots


def matchups_from_results(results: dict) -> list[dict]:
    """One week's weeklyResults as Sleeper-style matchup entries. A team that plays two
    games in a week shows up once per game, under a different matchup number."""
    out = []
    week = results.get("weeklyResults", {})
    for n, m in enumerate(as_list(week.get("matchup")), start=1):
        for f in as_list(m.get("franchise")):
            plist = as_list(f.get("player"))
            starters = [x for x in str(f.get("starters") or "").split(",") if x]
            if not starters:
                starters = [p["id"] for p in plist if p.get("status") == "starter"]
            ids = [p["id"] for p in plist if "id" in p]
            ids += [x for x in starters if x not in ids]
            out.append({"roster_id": int(f["id"]), "matchup_id": n,
                        "points": _float(f.get("score")), "starters": starters, "players": ids,
                        "players_points": {p["id"]: _float(p.get("score")) for p in plist if "id" in p}})
    return out


def matchups_from_schedule(schedule: dict) -> list[dict]:
    """Next week's pairings from the schedule export, with no scores yet."""
    out = []
    weekly = schedule.get("schedule", {}).get("weeklySchedule")
    for wk in as_list(weekly):
        for n, m in enumerate(as_list(wk.get("matchup")), start=1):
            for f in as_list(m.get("franchise")):
                out.append({"roster_id": int(f["id"]), "matchup_id": n, "points": 0,
                            "starters": [], "players": [], "players_points": {}})
    return out


def pickups_from_transactions(data: dict) -> list[dict]:
    """Waiver and free-agent adds in Sleeper's transaction shape: {"adds": {player: team}}."""
    out = []
    for t in as_list(data.get("transactions", {}).get("transaction")):
        kind = str(t.get("type") or "").upper()
        if kind == "FREE_AGENT":
            typ = "free_agent"
        elif kind in ("WAIVER", "BBID_WAIVER"):
            typ = "waiver"
        else:
            continue
        added = str(t.get("transaction") or "").split("|")[0]
        adds = {pid: int(t["franchise"]) for pid in added.split(",") if pid}
        if adds:
            out.append({"type": typ, "status": "complete", "adds": adds})
    return out


def season_from_mfl(league: dict, standings: dict, weeks: dict, next_week: list,
                    transactions: dict, players: dict, playoff_teams: int | None = None,
                    season: int | None = None) -> dict:
    franchises = as_list(league.get("franchises", {}).get("franchise"))
    users = [{"user_id": f"mfl-{f['id']}",
              "display_name": f.get("owner_name") or f.get("name") or f["id"],
              "metadata": {"team_name": f.get("name") or f"Team {f['id']}"}} for f in franchises]
    table = {f["id"]: f for f in as_list(standings.get("leagueStandings", {}).get("franchise"))}
    rosters = []
    for f in franchises:
        st = table.get(f["id"], {})
        pf = _float(st.get("pf"))
        rosters.append({"roster_id": int(f["id"]), "owner_id": f"mfl-{f['id']}",
                        "settings": {"wins": int(_float(st.get("h2hw"))),
                                     "losses": int(_float(st.get("h2hl"))),
                                     "ties": int(_float(st.get("h2ht"))),
                                     "fpts": int(pf), "fpts_decimal": round((pf - int(pf)) * 100)}})
    last_regular = int(_float(league.get("lastRegularSeasonWeek")) or 14)
    teams = playoff_teams or int(_float(league.get("playoffTeams"))) or 6
    sleeper_league = {
        "name": league.get("name") or "", "season": str(season or league.get("year") or ""),
        "roster_positions": lineup_slots(league.get("starters")),
        "settings": {"playoff_week_start": last_regular + 1, "playoff_teams": teams,
                     "league_average_match": 0},
    }
    return {"platform": "sleeper", "source": "mfl", "league": sleeper_league, "users": users,
            "rosters": rosters, "weeks": weeks, "next_week": next_week,
            "transactions": transactions, "players": players, "history": []}
