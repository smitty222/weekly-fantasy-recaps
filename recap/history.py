"""League history: compares this week with every earlier season Sleeper has for the league.

Sleeper links each season's league to the one before it (previous_league_id), so the
client walks that chain back and this module lines every regular-season game up in order,
oldest first. From that it finds all-time records and whether this week broke one, where
this week's big numbers rank all-time, all-time head-to-head series, scoring pace through
the same week of earlier seasons, and each manager's career line.

Teams are followed by their manager's Sleeper account, so a renamed team keeps its
history. Managers still in the league go by this season's team name.

Playoff games are left out on purpose: byes, consolation games and two-week finals would
make the numbers hard to compare from one season to the next.
"""

from __future__ import annotations

from .dashboard import _games, _Names, _num, _score

# label, which way is better, how the value is shown
CATEGORIES = {
    "high": ("Highest score", max, "pts"),
    "low": ("Lowest score", min, "pts"),
    "blowout": ("Biggest blowout", max, "pts"),
    "close": ("Closest game", min, "pts"),
    "loss": ("Most points in a loss", max, "pts"),
    "win": ("Fewest points in a win", min, "pts"),
    "player": ("Best player game", max, "pts"),
    "win_streak": ("Longest winning streak", max, "games"),
    "loss_streak": ("Longest losing streak", max, "games"),
    "pace_high": ("Most points through Week {week}", max, "pts"),
    "pace_low": ("Fewest points through Week {week}", min, "pts"),
}
RANKED = {"high": "highest score", "low": "lowest score",
          "player": "best player game", "blowout": "biggest blowout"}
TOP = 10
NEAR = 0.05   # "close to the record": within 5% of it


def _owners(season: dict) -> dict:
    """roster_id -> the manager's Sleeper user id (or a stand-in for an empty team)."""
    return {r["roster_id"]: r.get("owner_id") or f"roster-{r['roster_id']}"
            for r in season.get("rosters", [])}


def _season_year(season: dict) -> str:
    return str((season.get("league") or {}).get("season") or "")


def _last_regular(season: dict) -> int:
    settings = (season.get("league") or {}).get("settings") or {}
    return int(settings.get("playoff_week_start") or 15) - 1


def _champion(season: dict) -> str | None:
    """The manager who won the title, from Sleeper's winners bracket (the game with p=1)."""
    final = next((m for m in season.get("winners_bracket") or [] if m.get("p") == 1), None)
    if not final or final.get("w") is None:
        return None
    return _owners(season).get(final["w"])


def _games_in_order(seasons: list[dict], current: dict, week: int):
    """Every regular-season game, oldest first: (season, year, week, is_this_week, a, b)."""
    for s in seasons + [current]:
        is_current = s is current
        last = min(week, _last_regular(s)) if is_current else _last_regular(s)
        for w in range(1, last + 1):
            games = _games(s.get("weeks", {}).get(str(w), []))
            if not games or max(_score(m) for g in games for m in g) == 0:
                continue
            for a, b in games:
                yield s, _season_year(s), w, is_current and w == week, a, b


def build_history(current: dict, history: list[dict], week: int, highlight: str | None = None,
                  archive: dict | None = None) -> dict | None:
    """Everything league-history for the week's dashboard, or None with no earlier seasons.

    history is the league's earlier Sleeper seasons. archive is the league's own record of
    seasons from before Sleeper (see archive.py); either one is enough.
    """
    seasons = [s for s in history if s.get("weeks")]
    if not seasons and not archive:
        return None
    this_year = _season_year(current)
    first_sleeper = _season_year(seasons[0]) if seasons else this_year

    # One name per manager: this season's team name if they're still here, else their last one.
    name_of: dict = {}
    for s in seasons + [current]:
        n, owners = _Names(s), _owners(s)
        for rid, owner in owners.items():
            name_of[owner] = n.team.get(rid, owner)
    cur_owner = _owners(current)
    mine = None
    if highlight:
        cur_names = _Names(current)
        mine = next((cur_owner[rid] for rid, o in cur_names.owner.items() if o == highlight.lower()), None)

    seat_of: dict = {}         # owner -> archive seat
    if archive:
        from .archive import match_seats
        cur_names = _Names(current)
        seat_by_rid = match_seats(archive, cur_names.team, cur_names.owner)
        seat_of = {cur_owner[rid]: seat for rid, seat in seat_by_rid.items()}
    owner_of_seat = {seat: o for o, seat in seat_of.items()}

    def seat_name(seat: str) -> str:
        info = (archive or {}).get("seats", {}).get(seat, {})
        team = name_of.get(owner_of_seat.get(seat))
        mgr = info.get("manager")
        if team and mgr:
            return f"{team} ({mgr})"
        return team or mgr or seat

    best: dict = {}
    prior: dict = {}
    before_sleeper = f"before {first_sleeper}"
    if archive:
        # The archive's single-week marks are the records to beat before any Sleeper game.
        weeks = [(seat, info) for seat, info in archive["seats"].items()]
        hi = [(info["best_week"], seat) for seat, info in weeks if info.get("best_week") is not None]
        lo = [(info["worst_week"], seat) for seat, info in weeks if info.get("worst_week") is not None]
        if hi:
            v, seat = max(hi)
            best["high"] = {"value": v, "who": seat_name(seat), "season": None, "week": None,
                            "when": before_sleeper}
        if lo:
            v, seat = min(lo)
            best["low"] = {"value": v, "who": seat_name(seat), "season": None, "week": None,
                           "when": before_sleeper}
    scores: dict = {}          # owner -> [(year, week, points)], regular season
    season_tot: dict = {}      # (year, owner) -> totals for that regular season
    ranked: dict = {k: [] for k in RANKED}
    this_week: dict = {k: [] for k in CATEGORIES}
    streak: dict = {}          # owner -> (result, length)
    h2h: dict = {}             # frozenset(owners) -> list of winning owner (None for a tie)
    career: dict = {}
    pace: dict = {}            # (year, owner) -> points through `week`
    pace_games: dict = {}
    snapshot_taken = False
    names_cache: dict = {}

    def consider(cat, value, who, year, w, now):
        if now:
            this_week[cat].append({"value": value, "who": who})
        pick = CATEGORIES[cat][1]
        cur = best.get(cat)
        if cur is None or (pick(value, cur["value"]) == value and value != cur["value"]):
            best[cat] = {"value": value, "who": who, "season": year, "week": w}

    for s, year, w, now, a, b in _games_in_order(seasons, current, week):
        if now and not snapshot_taken:
            prior = {k: dict(v) for k, v in best.items()}
            snapshot_taken = True
        names = names_cache.setdefault(id(s), _Names(s))
        owners = _owners(s)
        oa, ob = owners.get(a["roster_id"]), owners.get(b["roster_id"])
        sa, sb = _score(a), _score(b)
        for m, o, mine_s, theirs in ((a, oa, sa, sb), (b, ob, sb, sa)):
            who = name_of.get(o, o)
            consider("high", mine_s, who, year, w, now)
            consider("low", mine_s, who, year, w, now)
            ranked["high"].append(mine_s)
            ranked["low"].append(mine_s)
            pts = m.get("players_points") or {}
            for pid in m.get("starters") or []:
                if pid and pid != "0":
                    v = _num(pts.get(pid))
                    consider("player", v, f"{names.player(pid)}, {who}", year, w, now)
                    ranked["player"].append(v)
            res = "W" if mine_s > theirs else "L" if mine_s < theirs else "T"
            c = career.setdefault(o, {"w": 0, "l": 0, "t": 0, "pf": 0.0, "games": 0,
                                      "seasons": set(), "titles": 0})
            c[{"W": "w", "L": "l", "T": "t"}[res]] += 1
            c["pf"] += mine_s
            c["games"] += 1
            c["seasons"].add(year)
            last_res, n = streak.get(o, (None, 0))
            n = n + 1 if res == last_res else 1
            streak[o] = (res, n)
            if res == "W":
                consider("win_streak", n, who, year, w, now)
            elif res == "L":
                consider("loss_streak", n, who, year, w, now)
            scores.setdefault(o, []).append((year, w, mine_s, now))
            t = season_tot.setdefault((year, o), {"w": 0, "l": 0, "t": 0, "pf": 0.0, "games": 0})
            t[{"W": "w", "L": "l", "T": "t"}[res]] += 1
            t["pf"] = round(t["pf"] + mine_s, 2)
            t["games"] += 1
            if w <= week:
                pace[(year, o)] = round(pace.get((year, o), 0.0) + mine_s, 2)
                pace_games[(year, o)] = pace_games.get((year, o), 0) + 1
        hi, lo = (a, b) if sa >= sb else (b, a)
        hs, ls = max(sa, sb), min(sa, sb)
        margin = round(hs - ls, 2)
        matchup = f"{name_of.get(owners.get(hi['roster_id']))} over {name_of.get(owners.get(lo['roster_id']))}"
        consider("blowout", margin, matchup, year, w, now)
        ranked["blowout"].append(margin)
        if margin > 0:
            consider("close", margin, matchup, year, w, now)
            consider("loss", ls, name_of.get(owners.get(lo["roster_id"])), year, w, now)
            consider("win", hs, name_of.get(owners.get(hi["roster_id"])), year, w, now)
        h2h.setdefault(frozenset((oa, ob)), []).append(
            None if sa == sb else (oa if sa > sb else ob))

    if not snapshot_taken:
        prior = {k: dict(v) for k, v in best.items()}

    # Scoring pace: this season through this week against every earlier season through the
    # same week. Only seasons that had played that many weeks count.
    full = {k: v for k, v in pace.items() if pace_games.get(k) == week}
    if not seasons:  # nothing earlier on Sleeper to pace against
        full = {}
    for (year, o), total in sorted(full.items()):
        if year == this_year:
            continue
        for cat in ("pace_high", "pace_low"):
            cur = best.get(cat)
            if cur is None or CATEGORIES[cat][1](total, cur["value"]) == total and total != cur["value"]:
                best[cat] = {"value": total, "who": name_of.get(o, o), "season": year, "week": week}
    for cat in ("pace_high", "pace_low"):
        if cat in best:
            prior[cat] = dict(best[cat])
    for (year, o), total in full.items():
        if year == this_year:
            for cat in ("pace_high", "pace_low"):
                this_week[cat].append({"value": total, "who": name_of.get(o, o)})
                cur = best.get(cat)
                if cur is None or CATEGORIES[cat][1](total, cur["value"]) == total and total != cur["value"]:
                    best[cat] = {"value": total, "who": name_of.get(o, o), "season": year, "week": week}

    records = []
    for cat, (label, pick, unit) in CATEGORIES.items():
        if cat not in best:
            continue
        b, p = best[cat], prior.get(cat)
        new = (b["season"] == this_year and b["week"] == week
               and (p is None or b["value"] != p["value"]))
        tied = (not new and p is not None
                and any(x["value"] == p["value"] for x in this_week[cat]))
        since = (str(archive["first_season"]) if archive and cat in ("high", "low")
                 else first_sleeper)
        if since == this_year:
            continue  # only this season's games: the season record watch already has it
        records.append({"key": cat, "label": label.format(week=week), "unit": unit,
                        "value": b["value"], "who": b["who"], "season": b["season"], "week": b["week"],
                        "when": b.get("when"), "since": since,
                        "new": new, "tied": tied,
                        "tied_by": next((x["who"] for x in this_week[cat] if p and x["value"] == p["value"]), None),
                        "old": p if new else None})

    # Where this week's best (or worst) marks rank in league history.
    marks = []
    for cat, words in RANKED.items():
        if not this_week[cat]:
            continue
        rec = next((r for r in records if r["key"] == cat), None)
        if archive:
            # The archive has no game-by-game scores, so there's no full list to rank
            # against. Say so only when this week came close to the all-time record.
            if not rec or rec["new"] or rec["tied"] or rec["since"] != str(archive["first_season"]):
                continue
            pick = CATEGORIES[cat][1]
            top = pick(this_week[cat], key=lambda x: x["value"])
            gap = round(abs(rec["value"] - top["value"]), 2)
            if gap <= abs(rec["value"]) * NEAR:
                marks.append({"key": cat, "rank": None, "words": words, "value": top["value"],
                              "who": top["who"], "short_by": gap, "record": rec["value"],
                              "record_who": rec["who"]})
            continue
        pick = CATEGORIES[cat][1]
        top = pick(this_week[cat], key=lambda x: x["value"])
        values = ranked[cat]
        better = sum(1 for v in values if (v > top["value"] if pick is max else v < top["value"]))
        rank = better + 1
        if rec is None:
            continue
        if rank <= TOP and not rec["new"] and not rec["tied"]:
            gap = round(abs(rec["value"] - top["value"]), 2)
            marks.append({"key": cat, "rank": rank, "of": len(values), "words": words,
                          "value": top["value"], "who": top["who"], "short_by": gap})

    # Career lines for this season's managers, plus titles from earlier seasons' brackets.
    for s in seasons:
        champ = _champion(s)
        if champ in career:
            career[champ]["titles"] += 1
    if archive:
        # Add each manager's own seasons from before Sleeper (not the seat's seasons
        # under a former manager).
        for r in archive["seasons"]:
            o = owner_of_seat.get(r["seat"])
            if o is None or not r["current"]:
                continue
            c = career.setdefault(o, {"w": 0, "l": 0, "t": 0, "pf": 0.0, "games": 0,
                                      "seasons": set(), "titles": 0})
            c["w"] += r["w"]
            c["l"] += r["l"]
            c["t"] += r["t"]
            c["pf"] += r["pf"]
            c["games"] += r["w"] + r["l"] + r["t"]
            c["seasons"].add(str(r["season"]))
            if r["finish"] == 1:
                c["titles"] += 1
    table = []
    for o in sorted(set(cur_owner.values())):
        c = career.get(o)
        if not c or not c["games"]:
            continue
        decided = c["w"] + c["l"] + c["t"]
        table.append({"team": name_of.get(o, o), "mine": o == mine, "seasons": len(c["seasons"]),
                      "record": f"{c['w']}-{c['l']}" + (f"-{c['t']}" if c["t"] else ""),
                      "pct": round((c["w"] + c["t"] / 2) / decided, 3) if decided else 0.0,
                      "ppg": round(c["pf"] / c["games"], 2), "titles": c["titles"]})
    table.sort(key=lambda r: (r["pct"], r["ppg"]), reverse=True)

    champions = []
    if archive:
        for r in sorted(archive["seasons"], key=lambda r: r["season"]):
            if r["finish"] == 1:
                champions.append({"season": str(r["season"]), "team": r["team"], "manager": r.get("manager") or ""})
    champions += [{"season": _season_year(s), "team": name_of.get(_champion(s), _champion(s))}
                  for s in seasons if _champion(s)]

    franchise = _franchise_marks(archive, seat_of, scores, name_of, this_year, week) if archive else []
    season_records = (_season_records(archive, season_tot, name_of, this_year, week,
                                      _last_regular(current)) if archive else [])

    if archive:
        n_seasons = archive["last_season"] - archive["first_season"] + 1 + len(seasons) + 1
        first = str(archive["first_season"])
        span = (f"Against the league's record sheet ({first}-{str(archive['last_season'])[-2:]}) "
                f"and every Sleeper game since {first_sleeper}.")
    else:
        n_seasons, first = len(seasons) + 1, _season_year(seasons[0])
        span = f"Every regular-season game since {first} ({n_seasons} seasons on Sleeper)."

    return {
        "seasons": n_seasons,
        "first_season": first,
        "span": span,
        "notes": list((archive or {}).get("notes") or []),
        "records": records,
        "new": [r for r in records if r["new"]],
        "tied": [r for r in records if r["tied"]],
        "marks": sorted(marks, key=lambda m: (m["rank"] is None, m["rank"] or 0)),
        "franchise": franchise,
        "season_records": season_records,
        "career": table,
        "champions": champions,
        "unmatched": sorted(name_of.get(o, o) for o in set(cur_owner.values()) if archive and o not in seat_of),
        "h2h": h2h,
        "h2h_seasons": len(seasons),
        "owners": cur_owner,
        "name_of": name_of,
    }


def _franchise_marks(archive, seat_of, scores, name_of, this_year, week) -> list[dict]:
    """Teams whose score this week was their best or worst week ever."""
    out = []
    for o, seat in seat_of.items():
        info = archive["seats"].get(seat) or {}
        games = scores.get(o, [])
        now = [g for g in games if g[3]]
        if not now:
            continue
        mine = now[0][2]
        earlier = [g[2] for g in games if not g[3]]
        for kind, pick, base in (("best", max, info.get("best_week")), ("worst", min, info.get("worst_week"))):
            pool = earlier + ([base] if base is not None else [])
            if not pool:
                continue
            old = pick(pool)
            if (mine > old) if kind == "best" else (mine < old):
                where = next(((y, w) for y, w, v, _ in games if not _ and v == old), None)
                out.append({"team": name_of.get(o, o), "kind": kind, "value": mine, "old": old,
                            "old_when": (f"{where[0]}, Week {where[1]}" if where
                                         else f"before {archive['last_season'] + 1}")})
    return sorted(out, key=lambda m: (m["kind"], -m["value"] if m["kind"] == "best" else m["value"]))


def _season_records(archive, season_tot, name_of, this_year, week, last_regular) -> list[dict]:
    """Season-long records (points, wins) and who's chasing them this season."""
    rows = [{"who": f"{r['team']} ({r['manager']})" if r.get('manager') else r['team'], "season": str(r["season"]), "w": r["w"],
             "pf": r["pf"], "games": r["w"] + r["l"] + r["t"], "ppr": r["season"] >= archive["ppr_from"]}
            for r in archive["seasons"]]
    for (year, o), t in season_tot.items():
        if year != this_year:
            rows.append({"who": name_of.get(o, o), "season": year, "w": t["w"], "pf": t["pf"],
                         "games": t["games"], "ppr": True})
    now = [{"who": name_of.get(o, o), "w": t["w"], "pf": t["pf"], "games": t["games"]}
           for (year, o), t in season_tot.items() if year == this_year and t["games"]]
    done = bool(now) and week >= last_regular
    era = f" (since {archive['ppr_from']})" if archive.get("ppr_from") else ""
    specs = [
        ("Most points in a season" + era, max, "pf", True, "pts"),
        ("Fewest points in a season" + era, min, "pf", True, "pts"),
        ("Most wins in a season", max, "w", False, "wins"),
        ("Fewest wins in a season", min, "w", False, "wins"),
    ]
    out = []
    for label, pick, field, ppr_only, unit in specs:
        pool = [r for r in rows if r["ppr"] or not ppr_only]
        if not pool:
            continue
        rec = pick(pool, key=lambda r: r[field])
        holders = [r for r in pool if r[field] == rec[field]]
        entry = {"label": label, "unit": unit, "value": rec[field],
                 "who": "; ".join(f"{r['who']}, {r['season']}" for r in holders[:3]),
                 "chase": None, "new": False, "tied": False}
        if now:
            lead = pick(now, key=lambda t: t[field])
            pace = round(lead[field] / lead["games"] * last_regular, 1 if field == "pf" else 0)
            beats = (pace > rec[field]) if pick is max else (pace < rec[field])
            level = pace == rec[field]
            settled = lead["games"] * 2 >= last_regular  # a pace means little before mid-season
            entry["chase"] = {"who": lead["who"], "now": round(lead[field], 2), "pace": pace,
                              "on_pace": beats and settled and not done,
                              "tie_pace": level and settled and not done, "done": done}
            entry["new"] = done and beats
            entry["tied"] = done and level
        out.append(entry)
    return out


def all_time_series(hist: dict, winner_rid: int, loser_rid: int, tie: bool) -> dict | None:
    """All-time head-to-head between two of this week's teams, this week's game included."""
    if not hist.get("h2h_seasons"):
        return None  # only this season's games on Sleeper: the season series says it all
    ow, ol = hist["owners"].get(winner_rid), hist["owners"].get(loser_rid)
    past = hist["h2h"].get(frozenset((ow, ol)), [])
    if len(past) < 2:  # this week's game is already in the list
        return None
    w_n = sum(1 for x in past if x == ow)
    l_n = sum(1 for x in past if x == ol)
    ties = sum(1 for x in past if x is None)
    leader = hist["name_of"].get(ow) if w_n >= l_n else hist["name_of"].get(ol)
    record = f"{max(w_n, l_n)}-{min(w_n, l_n)}" + (f"-{ties}" if ties else "")
    return {"leader": leader, "record": record, "even": w_n == l_n, "all_time": True,
            "meetings": len(past)}
