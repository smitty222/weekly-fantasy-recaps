"""Turns raw league data (MFL or Sleeper) into plain facts and storylines. No AI here."""

from __future__ import annotations

from .mfl import as_list


def _num(value) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return 0.0


def _player_name(raw: str) -> str:
    """MFL stores names as 'Last, First'."""
    if "," in raw:
        last, first = raw.split(",", 1)
        return f"{first.strip()} {last.strip()}"
    return raw


def _blunders(team: str, starters: list[dict], bench: list[dict]) -> list[dict]:
    """Bench players who outscored the lowest starter at the same position."""
    found = []
    for b in bench:
        same_pos = [s for s in starters if s["position"] == b["position"]]
        if same_pos:
            worst = min(same_pos, key=lambda s: s["score"])
            gap = round(b["score"] - worst["score"], 2)
            if gap > 0:
                found.append({"team": team, "benched": b["player"],
                              "benched_score": b["score"], "started": worst["player"],
                              "started_score": worst["score"], "points_left": gap})
    return found


def normalize_mfl(raw: dict) -> dict:
    league = raw["league"].get("league", {})
    teams = {f["id"]: f.get("name", f["id"])
             for f in as_list(league.get("franchises", {}).get("franchise"))}
    players = {p["id"]: p for p in as_list(raw["players"].get("players", {}).get("player"))}

    def pname(pid: str) -> str:
        p = players.get(pid)
        return _player_name(p["name"]) if p and p.get("name") else f"player {pid}"

    games = []
    for m in as_list(raw["weeklyResults"].get("weeklyResults", {}).get("matchup")):
        sides = []
        for f in as_list(m.get("franchise")):
            starters, bench = [], []
            for p in as_list(f.get("player")):
                entry = {"player": pname(p["id"]),
                         "position": players.get(p["id"], {}).get("position", "?"),
                         "score": _num(p.get("score"))}
                (starters if p.get("status") == "starter" else bench).append(entry)
            sides.append({"team": teams.get(f["id"], f["id"]), "score": _num(f.get("score")),
                          "starters": starters, "bench": bench})
        games.append(sides)

    standings = []
    for f in as_list(raw["leagueStandings"].get("leagueStandings", {}).get("franchise")):
        w, l, t = (int(_num(f.get(k))) for k in ("h2hw", "h2hl", "h2ht"))
        standings.append({"team": teams.get(f["id"], f["id"]), "wins": w, "losses": l,
                          "ties": t, "points_for": _num(f.get("pf"))})
    return {"league": league.get("name") or "", "games": games, "standings": standings}


def normalize_sleeper(raw: dict) -> dict:
    users = {u["user_id"]: u for u in raw.get("users", [])}
    teams = {}
    for r in raw.get("rosters", []):
        user = users.get(r.get("owner_id")) or {}
        name = (user.get("metadata") or {}).get("team_name") or user.get("display_name")
        teams[r["roster_id"]] = name or f"Team {r['roster_id']}"
    players = raw.get("players", {})

    def pname(pid: str) -> str:
        p = players.get(pid) or {}
        name = p.get("full_name") or " ".join(
            x for x in (p.get("first_name"), p.get("last_name")) if x)
        return name or f"player {pid}"

    def ppos(pid: str) -> str:
        p = players.get(pid) or {}
        return p.get("position") or (p.get("fantasy_positions") or ["?"])[0]

    by_game: dict = {}
    for m in raw.get("matchups", []):
        if m.get("matchup_id") is None:  # a bye or a team out of the playoffs
            continue
        points = m.get("players_points") or {}
        starter_ids = [pid for pid in (m.get("starters") or []) if pid and pid != "0"]
        starters = [{"player": pname(pid), "position": ppos(pid), "score": _num(points.get(pid))}
                    for pid in starter_ids]
        bench = [{"player": pname(pid), "position": ppos(pid), "score": _num(points.get(pid))}
                 for pid in (m.get("players") or []) if pid not in starter_ids]
        score = m.get("custom_points")
        if score is None:
            score = m.get("points")
        by_game.setdefault(m["matchup_id"], []).append({
            "team": teams.get(m["roster_id"], f"Team {m['roster_id']}"),
            "score": _num(score), "starters": starters, "bench": bench})

    standings = []
    for r in raw.get("rosters", []):
        s = r.get("settings") or {}
        pf = _num(s.get("fpts", 0)) + _num(s.get("fpts_decimal", 0)) / 100
        standings.append({"team": teams[r["roster_id"]], "wins": int(_num(s.get("wins"))),
                          "losses": int(_num(s.get("losses"))), "ties": int(_num(s.get("ties"))),
                          "points_for": round(pf, 2)})
    return {"league": raw["league"].get("name") or "",
            "games": [by_game[k] for k in sorted(by_game)], "standings": standings}


def build_facts(raw: dict, week: int) -> dict:
    data = normalize_sleeper(raw) if raw.get("platform") == "sleeper" else normalize_mfl(raw)

    matchups, team_scores, starters_all, blunders = [], [], [], []
    for sides in data["games"]:
        for side in sides:
            team_scores.append({"team": side["team"], "score": side["score"]})
            starters_all.extend({**p, "team": side["team"]} for p in side["starters"])
            blunders.extend(_blunders(side["team"], side["starters"], side["bench"]))
        if len(sides) == 2:
            margin = round(abs(sides[0]["score"] - sides[1]["score"]), 2)
            winner, loser = sorted(sides, key=lambda s: s["score"], reverse=True)
            matchups.append({"winner": winner["team"], "winner_score": winner["score"],
                             "loser": loser["team"], "loser_score": loser["score"],
                             "margin": margin, "tie": margin == 0})

    standings = sorted(data["standings"], key=lambda s: (s["wins"], s["points_for"]),
                       reverse=True)
    for s in standings:
        s["record"] = f"{s['wins']}-{s['losses']}" + (f"-{s['ties']}" if s["ties"] else "")

    return {
        "league": data["league"],
        "week": week,
        "matchups": sorted(matchups, key=lambda m: m["margin"]),
        "closest_game": min(matchups, key=lambda m: m["margin"]) if matchups else None,
        "biggest_blowout": max(matchups, key=lambda m: m["margin"]) if matchups else None,
        "high_score": max(team_scores, key=lambda s: s["score"]) if team_scores else None,
        "low_score": min(team_scores, key=lambda s: s["score"]) if team_scores else None,
        "top_players": sorted(starters_all, key=lambda s: s["score"], reverse=True)[:3],
        "worst_bench_call": max(blunders, key=lambda b: b["points_left"]) if blunders else None,
        "standings": [{"team": s["team"], "record": s["record"], "points_for": s["points_for"]}
                      for s in standings],
    }


def allowed_numbers(facts: dict) -> set[str]:
    """Every decimal number the recap may quote, in the forms a writer might use."""
    found: set[str] = set()

    def walk(value):
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, float):
            found.add(f"{value:.2f}")
            found.add(f"{value:.1f}")
            found.add(f"{value:g}")

    walk(facts)
    return found
