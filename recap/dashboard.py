"""Works out one week's dashboard from a Sleeper season: the playoff race, each game,
luck, power rankings, records and waiver pickups. Plain arithmetic, no AI, no cost.

Everything is computed from the week-by-week matchups, so a past week shows the league
as it stood that week, not as it stands today.
"""

from __future__ import annotations

from statistics import median

# Which player positions may fill each Sleeper lineup slot.
SLOT_POSITIONS = {
    "QB": {"QB"}, "RB": {"RB"}, "WR": {"WR"}, "TE": {"TE"}, "K": {"K"}, "DEF": {"DEF"},
    "FLEX": {"RB", "WR", "TE"}, "WRRB_FLEX": {"RB", "WR"}, "REC_FLEX": {"WR", "TE"},
    "SUPER_FLEX": {"QB", "RB", "WR", "TE"},
    "DL": {"DL", "DE", "DT"}, "LB": {"LB"}, "DB": {"DB", "CB", "S"},
    "IDP_FLEX": {"DL", "DE", "DT", "LB", "DB", "CB", "S"},
}
NOT_STARTING = {"BN", "IR", "TAXI"}


def _fits(slot: str) -> set[str]:
    """Positions a slot takes. A slot named like "RB|WR|TE" (MFL's flex spots) takes any of them."""
    return SLOT_POSITIONS.get(slot) or set(slot.split("|"))


def _num(value) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return 0.0


def _score(m: dict) -> float:
    s = m.get("custom_points")
    return _num(m.get("points") if s is None else s)


class _Names:
    def __init__(self, season: dict):
        users = {u["user_id"]: u for u in season.get("users", [])}
        self.team, self.owner = {}, {}
        for r in season.get("rosters", []):
            u = users.get(r.get("owner_id")) or {}
            name = (u.get("metadata") or {}).get("team_name") or u.get("display_name")
            self.team[r["roster_id"]] = name or f"Team {r['roster_id']}"
            self.owner[r["roster_id"]] = (u.get("display_name") or "").lower()
        self.players = season.get("players", {})

    def player(self, pid: str) -> str:
        p = self.players.get(pid) or {}
        name = p.get("full_name") or " ".join(
            x for x in (p.get("first_name"), p.get("last_name")) if x)
        return name or f"player {pid}"

    def positions(self, pid: str) -> set[str]:
        p = self.players.get(pid) or {}
        found = set(p.get("fantasy_positions") or [])
        if p.get("position"):
            found.add(p["position"])
        return found

    def position(self, pid: str) -> str:
        p = self.players.get(pid) or {}
        return p.get("position") or (p.get("fantasy_positions") or ["?"])[0]


def best_lineup(points: dict, player_ids: list, slots: list, positions) -> float:
    """Most points the roster could have started. Fills the narrowest slots first,
    each with the best player left who fits, which is exact for Sleeper's slot types."""
    open_slots = [s for s in slots if s not in NOT_STARTING]
    open_slots.sort(key=lambda s: len(_fits(s)))
    pool = sorted((pid for pid in player_ids if pid and pid != "0"),
                  key=lambda pid: _num(points.get(pid)), reverse=True)
    used, total = set(), 0.0
    for slot in open_slots:
        fits = _fits(slot)
        for pid in pool:
            if pid not in used and positions(pid) & fits:
                used.add(pid)
                total += _num(points.get(pid))
                break
    return round(total, 2)


def _games(matchups: list) -> list[list[dict]]:
    by_id: dict = {}
    for m in matchups:
        if m.get("matchup_id") is not None:
            by_id.setdefault(m["matchup_id"], []).append(m)
    return [by_id[k] for k in sorted(by_id) if len(by_id[k]) == 2]


def _results(season: dict, upto: int, regular_last: int, use_median: bool) -> dict:
    """Records and per-week results for every roster through week `upto`."""
    table = {r["roster_id"]: {"wins": 0, "losses": 0, "ties": 0, "pf": 0.0, "pa": 0.0,
                              "results": [], "scores": [], "weekly": [], "allplay_w": 0, "allplay_l": 0}
             for r in season.get("rosters", [])}
    for w in range(1, min(upto, regular_last) + 1):
        ms = season["weeks"].get(str(w), [])
        games = _games(ms)
        by_team = {m["roster_id"]: _score(m) for g in games for m in g}
        scores = list(by_team.values())  # one per team, even in a week with two games each
        if not scores or max(scores) == 0:
            continue  # not played yet
        mid = median(scores)
        counted: set = set()
        for g in games:
            a, b = g
            for me, them in ((a, b), (b, a)):
                t = table.setdefault(me["roster_id"], {"wins": 0, "losses": 0, "ties": 0,
                                                       "pf": 0.0, "pa": 0.0, "results": [],
                                                       "scores": [], "weekly": [], "allplay_w": 0, "allplay_l": 0})
                mine, theirs = _score(me), _score(them)
                res = "W" if mine > theirs else "L" if mine < theirs else "T"
                t["wins" if res == "W" else "losses" if res == "L" else "ties"] += 1
                t["results"].append(res)
                t["scores"].append(round(mine, 2))
                t["pf"] = round(t["pf"] + mine, 2)
                t["pa"] = round(t["pa"] + theirs, 2)
                if me["roster_id"] not in counted:  # all-play once a week
                    counted.add(me["roster_id"])
                    t["weekly"].append({"week": w, "score": round(mine, 2), "results": ""})
                    t["allplay_w"] += sum(1 for s in scores if s < mine)
                    t["allplay_l"] += sum(1 for s in scores if s > mine)
                t["weekly"][-1]["results"] += res
                if use_median and mine != mid:
                    t["wins" if mine > mid else "losses"] += 1
    return table


def _standings(table: dict) -> list[int]:
    return sorted(table, key=lambda rid: (table[rid]["wins"] + table[rid]["ties"] / 2,
                                          table[rid]["pf"]), reverse=True)


def _power(table: dict, season: dict, upto: int, regular_last: int) -> list[int]:
    """Season all-play (50%), last three weeks' all-play (30%), real win rate (20%)."""
    recent = _recent_allplay(table, season, upto, regular_last)
    parts = _power_parts(table, recent)
    return sorted(table, key=lambda rid: (parts[rid]["score"], table[rid]["pf"]), reverse=True)


def _power_parts(table: dict, recent: dict) -> dict:
    """The three ingredients of the power score, each as a share of 1, and the score out of 100."""
    out = {}
    for rid, t in table.items():
        games = t["wins"] + t["losses"] + t["ties"]
        ap = t["allplay_w"] + t["allplay_l"]
        r_w, r_n = recent[rid]
        season_pct = t["allplay_w"] / ap if ap else 0
        recent_pct = r_w / r_n if r_n else 0
        win_pct = (t["wins"] + t["ties"] / 2) / games if games else 0
        out[rid] = {"season": season_pct, "recent": recent_pct, "wins": win_pct,
                    "score": 100 * (0.5 * season_pct + 0.3 * recent_pct + 0.2 * win_pct)}
    return out


def _recent_allplay(table: dict, season: dict, upto: int, regular_last: int) -> dict:
    recent = {rid: [0, 0] for rid in table}
    for w in range(max(1, min(upto, regular_last) - 2), min(upto, regular_last) + 1):
        scores = {m["roster_id"]: _score(m) for g in _games(season["weeks"].get(str(w), []))
                  for m in g}
        if not scores or max(scores.values()) == 0:
            continue
        for rid, s in scores.items():
            if rid in recent:
                recent[rid][0] += sum(1 for o in scores.values() if o < s)
                recent[rid][1] += len(scores) - 1
    return recent


def build_dashboard(season: dict, week: int, highlight: str | None = None) -> dict:
    names = _Names(season)
    league = season.get("league", {})
    settings = league.get("settings") or {}
    slots = league.get("roster_positions") or []
    playoff_start = int(settings.get("playoff_week_start") or 15)
    regular_last = playoff_start - 1
    playoff_teams = int(settings.get("playoff_teams") or 6)
    use_median = bool(settings.get("league_average_match"))
    mine = next((rid for rid, o in names.owner.items()
                 if highlight and o == highlight.lower()), None)

    now = _results(season, week, regular_last, use_median)
    before = _results(season, week - 1, regular_last, use_median)
    order, order_before = _standings(now), _standings(before)
    seed_before = {rid: i + 1 for i, rid in enumerate(order_before)}
    weeks_left = max(0, regular_last - week)
    in_regular = week <= regular_last

    standings = []
    for i, rid in enumerate(order, 1):
        t = now[rid]
        rivals = [now[o] for o in now if o != rid]
        can_catch = sum(1 for o in rivals if o["wins"] + weeks_left >= t["wins"])
        out_of_reach = sum(1 for o in rivals if o["wins"] > t["wins"] + weeks_left)
        streak = ""
        if t["results"]:
            last = t["results"][-1]
            n = len(t["results"]) - len(
                "".join(t["results"]).rstrip(last))
            streak = f"{last}{n}"
        standings.append({
            "seed": i, "team": names.team[rid], "mine": rid == mine,
            "record": f"{t['wins']}-{t['losses']}" + (f"-{t['ties']}" if t["ties"] else ""),
            "pf": t["pf"], "pa": t["pa"], "last5": t["results"][-5:], "streak": streak,
            "move": (seed_before[rid] - i) if week > 1 else 0,
            "clinched": in_regular and can_catch < playoff_teams,
            "eliminated": in_regular and out_of_reach >= playoff_teams,
            "allplay": f"{t['allplay_w']}-{t['allplay_l']}",
            "scores": t["scores"], "results": t["results"], "weekly": t.get("weekly", []),
        })
    cut_in = [s["team"] for s in standings[:playoff_teams]
              if seed_before.get(order[s["seed"] - 1], 0) > playoff_teams and week > 1]
    cut_out = [names.team[rid] for rid in order[playoff_teams:]
               if seed_before.get(rid, 99) <= playoff_teams and week > 1]

    # This week's games.
    this_week = season["weeks"].get(str(week), [])
    games_now = _games(this_week)
    scores_now = sorted({m["roster_id"]: _score(m) for g in games_now for m in g}.values(),
                        reverse=True)
    n_teams = len(scores_now)
    earlier = {}
    for w in range(1, week):
        for a, b in _games(season["weeks"].get(str(w), [])):
            key = frozenset((a["roster_id"], b["roster_id"]))
            sa, sb = _score(a), _score(b)
            if sa or sb:
                winner = a["roster_id"] if sa > sb else b["roster_id"] if sb > sa else None
                earlier.setdefault(key, []).append(winner)

    games, allplay_week, starters_all = [], [], []
    listed: set = set()
    for g in games_now:
        sides = []
        for m in g:
            pts = m.get("players_points") or {}
            starters = [pid for pid in (m.get("starters") or []) if pid and pid != "0"]
            best = best_lineup(pts, m.get("players") or [], slots, names.positions)
            score = _score(m)
            best = max(best, score)
            top = max(starters, key=lambda pid: _num(pts.get(pid)), default=None)
            if m["roster_id"] not in listed:  # a team with two games this week counts once
                listed.add(m["roster_id"])
                for pid in starters:
                    starters_all.append({"player": names.player(pid), "position": names.position(pid),
                                         "score": _num(pts.get(pid)), "team": names.team[m["roster_id"]],
                                         "pid": pid, "rid": m["roster_id"]})
                wins = sum(1 for s in scores_now if s < score)
                allplay_week.append({"team": names.team[m["roster_id"]], "mine": m["roster_id"] == mine,
                                     "score": score, "wins": wins,
                                     "losses": sum(1 for s in scores_now if s > score)})
            sides.append({
                "rid": m["roster_id"], "team": names.team[m["roster_id"]],
                "mine": m["roster_id"] == mine, "score": score, "best": best,
                "left_on_bench": round(best - score, 2),
                "lineup_pct": round(100 * score / best) if best else 100,
                "top_player": names.player(top) if top else None,
                "top_player_pos": names.position(top) if top else None,
                "top_player_score": _num(pts.get(top)) if top else 0.0,
            })
        win, lose = sorted(sides, key=lambda s: s["score"], reverse=True)
        tie = win["score"] == lose["score"]
        past = earlier.get(frozenset((win["rid"], lose["rid"])), [])
        series = None
        if past:
            w_n = sum(1 for x in past if x == win["rid"]) + (0 if tie else 1)
            l_n = sum(1 for x in past if x == lose["rid"])
            series = {"leader": win["team"] if w_n >= l_n else lose["team"],
                      "record": f"{max(w_n, l_n)}-{min(w_n, l_n)}", "even": w_n == l_n}
        games.append({
            "winner": win, "loser": lose, "tie": tie,
            "margin": round(win["score"] - lose["score"], 2),
            "best_lineup_flips": (not tie) and lose["best"] > win["score"],
            "series": series,
        })
    games.sort(key=lambda g: g["margin"])

    allplay_week.sort(key=lambda a: a["score"], reverse=True)
    unlucky = [g["loser"] for g in games if not g["tie"]
               and sum(1 for s in scores_now if s > g["loser"]["score"]) < n_teams / 2]
    lucky = [g["winner"] for g in games if not g["tie"]
             and sum(1 for s in scores_now if s < g["winner"]["score"]) < n_teams / 2]

    # Season luck: real wins against the wins an average schedule would give.
    luck = []
    for rid, t in now.items():
        ap = t["allplay_w"] + t["allplay_l"]
        h2h_games = len(t["results"])
        if ap and h2h_games:
            expected = t["allplay_w"] / ap * h2h_games
            real = t["results"].count("W") + t["results"].count("T") / 2
            luck.append({"team": names.team[rid], "mine": rid == mine,
                         "gap": round(real - expected, 1), "allplay": f"{t['allplay_w']}-{t['allplay_l']}"})
    luck.sort(key=lambda x: x["gap"], reverse=True)

    # Power rankings now and a week ago.
    power_now = _power(now, season, week, regular_last)
    power_before = _power(before, season, week - 1, regular_last) if week > 1 else power_now
    rank_before = {rid: i + 1 for i, rid in enumerate(power_before)}
    parts = _power_parts(now, _recent_allplay(now, season, week, regular_last))
    power = [{"rank": i, "team": names.team[rid], "mine": rid == mine,
              "move": rank_before.get(rid, i) - i, "record": standings[order.index(rid)]["record"],
              "allplay": f"{now[rid]['allplay_w']}-{now[rid]['allplay_l']}",
              "seed": order.index(rid) + 1, "score": round(parts[rid]["score"]),
              "season_pct": round(100 * parts[rid]["season"]),
              "recent_pct": round(100 * parts[rid]["recent"])}
             for i, rid in enumerate(power_now, 1)]

    records = _records(season, week, names)
    from .history import all_time_series, build_history
    hist = build_history(season, season.get("history") or [], week, highlight, season.get("archive"))
    if hist:
        for g in games:
            series = all_time_series(hist, g["winner"]["rid"], g["loser"]["rid"], g["tie"])
            if series:
                g["series"] = series
    pickups = _pickups(season, week, starters_all, names)

    next_up = []
    for a, b in _games(season.get("next_week") or []):
        ta, tb = names.team[a["roster_id"]], names.team[b["roster_id"]]
        sa = standings[order.index(a["roster_id"])] if a["roster_id"] in order else None
        sb = standings[order.index(b["roster_id"])] if b["roster_id"] in order else None
        next_up.append({"a": ta, "b": tb,
                        "a_seed": sa["seed"] if sa else None, "b_seed": sb["seed"] if sb else None,
                        "a_record": sa["record"] if sa else "", "b_record": sb["record"] if sb else "",
                        "mine": mine in (a["roster_id"], b["roster_id"])})

    top_players = sorted(starters_all, key=lambda p: p["score"], reverse=True)[:3]
    for p in top_players:
        p.pop("pid", None)
        p.pop("rid", None)
    total_left = sorted(((s["team"], s["left_on_bench"], s["mine"])
                         for g in games for s in (g["winner"], g["loser"])),
                        key=lambda x: x[1], reverse=True)

    return {
        "league": league.get("name") or "", "season": league.get("season") or "",
        "source": "MyFantasyLeague" if season.get("source") == "mfl" else "Sleeper",
        "week": week, "regular_last": regular_last, "playoff_teams": playoff_teams,
        "weeks_left": weeks_left, "in_regular": in_regular, "median_games": use_median,
        "standings": standings, "moved_in": cut_in, "moved_out": cut_out,
        "games": games, "high_score": allplay_week[0] if allplay_week else None,
        "low_score": allplay_week[-1] if allplay_week else None,
        "top_players": top_players, "allplay_week": allplay_week,
        "unlucky": unlucky, "lucky": lucky, "luck": luck, "power": power,
        "records": records, "pickups": pickups, "next_up": next_up, "history": _public(hist),
        "bench_points": [{"team": t, "points": p, "mine": m} for t, p, m in total_left],
    }


def _public(hist: dict | None) -> dict | None:
    """The history parts the email shows (drops the lookup tables)."""
    if not hist:
        return None
    return {k: v for k, v in hist.items() if k not in ("h2h", "owners", "name_of")}


def _records(season: dict, week: int, names: _Names) -> list[dict]:
    """Season records through this week, marking the ones set this week."""
    cats = {
        "high": ("Highest score", max), "low": ("Lowest score", min),
        "blowout": ("Biggest blowout", max), "close": ("Closest game", min),
        "loss": ("Most points in a loss", max), "win": ("Fewest points in a win", min),
        "player": ("Best player game", max),
    }
    best: dict = {}
    prior: dict = {}
    for w in range(1, week + 1):
        games = _games(season["weeks"].get(str(w), []))
        if not games or max(_score(m) for g in games for m in g) == 0:
            continue
        entries = []
        for a, b in games:
            sa, sb = _score(a), _score(b)
            hi, lo = (a, b) if sa >= sb else (b, a)
            hs, ls = _score(hi), _score(lo)
            for m in (a, b):
                entries.append(("high", _score(m), f"{names.team[m['roster_id']]}"))
                entries.append(("low", _score(m), f"{names.team[m['roster_id']]}"))
                pts = m.get("players_points") or {}
                for pid in m.get("starters") or []:
                    if pid and pid != "0":
                        entries.append(("player", _num(pts.get(pid)),
                                        f"{names.player(pid)}, {names.team[m['roster_id']]}"))
            margin = round(hs - ls, 2)
            entries.append(("blowout", margin, f"{names.team[hi['roster_id']]} over {names.team[lo['roster_id']]}"))
            if margin > 0:
                entries.append(("close", margin, f"{names.team[hi['roster_id']]} over {names.team[lo['roster_id']]}"))
                entries.append(("loss", ls, names.team[lo["roster_id"]]))
                entries.append(("win", hs, names.team[hi["roster_id"]]))
        if w == week:
            prior = dict(best)
        for cat, value, who in entries:
            pick = cats[cat][1]
            cur = best.get(cat)
            if cur is None or (pick(value, cur["value"]) == value and value != cur["value"]):
                best[cat] = {"value": value, "who": who, "week": w}
    out = []
    for cat, (label, pick) in cats.items():
        if cat not in best:
            continue
        b = best[cat]
        new = b["week"] == week and (cat not in prior or b["value"] != prior[cat]["value"])
        out.append({"label": label, "value": b["value"], "who": b["who"], "week": b["week"],
                    "new": new, "old": prior.get(cat) if new else None})
    return out


def _pickups(season: dict, week: int, starters_all: list, names: _Names) -> list[dict]:
    """Players picked up off waivers or free agency who started and scored this week."""
    added: dict = {}
    for w in range(1, week + 1):
        for t in season.get("transactions", {}).get(str(w), []):
            if t.get("status") != "complete" or t.get("type") not in ("waiver", "free_agent"):
                continue
            for pid, rid in (t.get("adds") or {}).items():
                added[(pid, rid)] = w
    found = []
    for p in starters_all:
        w = added.get((p["pid"], p["rid"]))
        if w is not None and p["score"] > 0:
            found.append({"player": p["player"], "position": p["position"], "team": p["team"],
                          "score": p["score"], "added_week": w})
    found.sort(key=lambda p: p["score"], reverse=True)
    return found[:4]
