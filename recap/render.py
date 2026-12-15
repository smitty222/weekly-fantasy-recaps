"""Lays out a week's dashboard as an HTML email in The League 2026's scoreboard look.

Email apps strip most CSS, so everything is tables with inline styles. No scripts, no
images, nothing loaded from elsewhere except the Barlow fonts, which fall back to Arial
Narrow where an app won't load them.
"""

from __future__ import annotations

import json
import re
from contextvars import ContextVar
from html import escape

# Set only while the web page renders: the share cards that exist, by moment key. The email
# never sees it, so it keeps no buttons, no extra attributes and no script.
_WEB: ContextVar[dict | None] = ContextVar("_WEB", default=None)

TURF, TURF2, NIGHT, CHALK, HOT = "#0f4a2c", "#145c37", "#08301c", "#f3f6f2", "#ff6a13"
PAGE, CARD, INK, MUTE, LINE = "#f6f7f4", "#ffffff", "#111714", "#56615a", "#dfe4df"
WIN, LOSS, BOARD_MUTE, DOT_W, DOT_L = "#11804a", "#b3261e", "#a9c0b1", "#4fd690", "#e85b4f"
COND = "'Barlow Condensed','Arial Narrow',Arial,sans-serif"
BODY = "Barlow,Helvetica,Arial,sans-serif"


def _e(value) -> str:
    return escape(str(value))


def _n(value: float) -> str:
    return f"{value:.2f}"


def _cls(name: str) -> str:
    """A class for the web page's phone layout; nothing in the email."""
    return f' class="{name}"' if _WEB.get() is not None else ""


def _team(name: str) -> str:
    """Tags a row or card with its team on the web page, so the team picker can find it."""
    return f' data-team="{_e(name)}"' if _WEB.get() is not None else ""


def _share_btn(key: str, dark: bool = True) -> str:
    """The Share button in a section's top corner, on the web page only. It sends a link
    whose preview is that section's card and which opens the recap at that section."""
    web = _WEB.get()
    m = (web or {}).get("cards", {}).get(key)
    if not m:
        return ""
    return (f'<button type="button" class="fr-share{" fr-dark" if dark else ""}" data-card="{_e(m["id"])}" '
            f'data-title="{_e(m["title"])}" aria-label="Share: {_e(m["title"])}" title="Share">'
            f'<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" '
            f'd="M12 2l5 5h-3.5v7h-3V7H7l5-5zm-7 10h2v8h10v-8h2v10H5V12z"/></svg></button>')


def _team2(name: str) -> str:
    return f' data-team2="{_e(name)}"' if _WEB.get() is not None else ""


def _sortable() -> str:
    return ' class="fr-sort"' if _WEB.get() is not None else ""


def _sort_key(key: str) -> str:
    return f' data-sort="{key}" role="button" tabindex="0"' if _WEB.get() is not None else ""


def _standing_attrs(s: dict) -> str:
    if _WEB.get() is None:
        return ""
    parts = [int(x) for x in re.findall(r"\d+", s["record"])] + [0, 0, 0]
    wins = parts[0] + parts[2] / 2
    return f' data-seed="{s["seed"]}" data-wins="{wins}" data-pf="{s["pf"]}"'


def _trend_row(s: dict, d: dict) -> str:
    """On the web page, a hidden row under each team in the playoff race with its weekly
    scores as bars (green wins, red losses). Tapping the team opens it."""
    if _WEB.get() is None or not (s.get("weekly") or s.get("scores")):
        return ""
    # One bar per week: a team with two games in a week scored once that week.
    weekly = s.get("weekly") or [{"week": i + 1, "score": v, "results": r}
                                 for i, (v, r) in enumerate(zip(s["scores"], (s.get("results") or []) + [""] * len(s["scores"])))]
    scores = [x["score"] for x in weekly]
    weeks = [x["week"] for x in weekly]
    results = [x["results"] for x in weekly]
    top = max(max(scores), 1.0)
    n = len(scores)
    gap, width, height = 4, 300, 64
    bar = (width - gap * (n - 1)) / n
    avg = sum(scores) / n
    bars = []
    for i, v in enumerate(scores):
        h = max(2.0, v / top * height)
        x = i * (bar + gap)
        res = results[i]
        color = DOT_W if res and set(res) == {"W"} else DOT_L if res and set(res) == {"L"} else "#cccccc"
        note = f" ({res.count('W')}-{res.count('L')})" if len(res) > 1 else ""
        bars.append(f'<rect x="{x:.1f}" y="{height - h:.1f}" width="{bar:.1f}" height="{h:.1f}" rx="2" fill="{color}">'
                    f'<title>Week {weeks[i]}: {_n(v)}{note}</title></rect>')
    ay = height - avg / top * height
    best = max(range(n), key=lambda i: scores[i])
    worst = min(range(n), key=lambda i: scores[i])
    return (f'<tr class="fr-trend" hidden><td colspan="4" style="padding:6px 4px 12px">'
            f'<svg viewBox="0 0 {width} {height + 14}" width="100%" role="img" '
            f'aria-label="{_e(s["team"])} weekly scores">{"".join(bars)}'
            f'<line x1="0" x2="{width}" y1="{ay:.1f}" y2="{ay:.1f}" stroke="{CHALK}" stroke-dasharray="4 4" stroke-width="1" opacity=".6"/>'
            f'<text x="0" y="{height + 12}" fill="{BOARD_MUTE}" font-size="10" font-family="Barlow,Arial">Week {weeks[0]}</text>'
            f'<text x="{width}" y="{height + 12}" fill="{BOARD_MUTE}" font-size="10" font-family="Barlow,Arial" text-anchor="end">Week {weeks[-1]}</text></svg>'
            f'<div style="font:13px {BODY};color:{BOARD_MUTE}">Average {_n(avg)} (dashed line). '
            f'Best {_n(scores[best])} in week {weeks[best]}, worst {_n(scores[worst])} in week {weeks[worst]}.'
            f'{" Gray: a two-game week split 1-1." if any(len(set(r)) > 1 for r in results) else ""}</div>'
            f'</td></tr>')


def _anchor(key: str) -> str:
    web = _WEB.get()
    m = (web or {}).get("cards", {}).get(key)
    return f' id="{_e(m["id"])}"' if m else ""


def _you(row: dict) -> str:
    return (f' <span style="color:{HOT};font:700 12px {BODY};letter-spacing:.04em">YOU</span>'
            if row.get("mine") else "")


def _move(n: int, dark: bool = True) -> str:
    if n > 0:
        return f'<span style="color:{DOT_W if dark else WIN};font:600 12px {BODY}">&#9650;{n}</span>'
    if n < 0:
        return f'<span style="color:{DOT_L if dark else LOSS};font:600 12px {BODY}">&#9660;{-n}</span>'
    return ""


def _dots(results: list[str]) -> str:
    color = {"W": DOT_W, "L": DOT_L}
    return "".join(f'<span style="display:inline-block;width:9px;height:9px;border-radius:5px;'
                   f'margin-right:3px;background:{color.get(r, "#cccccc")}"></span>' for r in results)


_JUMP = {"The games": "Games", "The story": "Story", "Power rankings": "Power",
         "League record book": "Record book", "Season record watch": "Record watch",
         "All-time standings": "All-time", "Pickups that paid off": "Pickups"}


def _section(title: str, lede: str, inner: str) -> str:
    lede_html = (f'<p style="margin:0 0 14px;color:{MUTE};font:15px/1.45 {BODY}">{lede}</p>'
                 if lede else "")
    short = ("Next" if title.startswith("Up next") else
             _JUMP.get(title, title))
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    sid = f' id="s-{slug}" data-jump="{_e(short)}"' if _WEB.get() is not None else ""
    return (f'<tr><td{sid} style="padding:26px 20px 6px">{_share_btn(f"sec:{slug}", dark=False)}'
            f'<h2 style="margin:0 0 6px;font:700 28px/1.05 {COND};color:{INK}">{title}</h2>'
            f'{lede_html}{inner}</td></tr>')


def _card(inner: str, accent: bool = False, attrs: str = "") -> str:
    border = f"border-left:4px solid {HOT};" if accent else ""
    return (f'<table{attrs} role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:{CARD};border:1px solid {LINE};{border}border-radius:10px;'
            f'margin:0 0 10px"><tr><td style="padding:10px 14px">{inner}</td></tr></table>')


def _tile(label: str, big: str, small: str, key: str = "") -> str:
    return (f'<td{_cls("fr-tile")} valign="top" style="padding:0 4px"{_anchor(key) if key else ""}>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background:rgba(0,0,0,.28);background-color:{NIGHT};border-radius:10px">'
            f'<tr><td style="padding:10px 12px">'
            f'<div style="font:600 12px {BODY};color:{BOARD_MUTE};text-transform:uppercase;'
            f'letter-spacing:.05em">{label}</div>'
            f'<div style="font:700 26px/1.1 {COND};color:{HOT}">{big}</div>'
            f'<div style="font:14px/1.3 {BODY};color:{CHALK}">{small}</div>'
            f'</td></tr></table></td>')


def _header(d: dict, league_name: str) -> str:
    when = (f"{d['weeks_left']} week{'s' if d['weeks_left'] != 1 else ''} left before the playoffs"
            if d["in_regular"] and d["weeks_left"] else
            "Last week of the regular season" if d["in_regular"] else "Playoffs")
    hs, top, close = d["high_score"], (d["top_players"] or [None])[0], (d["games"] or [None])[0]
    tiles = ""
    if hs:
        tiles += _tile("High score", _n(hs["score"]), _e(hs["team"]), "high")
    if top:
        tiles += _tile("Player of the week", _n(top["score"]),
                       f"{_e(top['player'])} ({_e(top['position'])})", "player")
    if close:
        tiles += _tile("Closest game", _n(close["margin"]),
                       f"{_e(close['winner']['team'])} over {_e(close['loser']['team'])}")

    rows = []
    for s in d["standings"]:
        cut = s["seed"] == d["playoff_teams"] and d["in_regular"]
        border = f"2px dashed {HOT}" if cut else "1px solid rgba(255,255,255,.08)"
        tag = ""
        if s["clinched"]:
            tag = f' <span style="color:{DOT_W};font:600 12px {BODY}">clinched</span>'
        elif s["eliminated"]:
            tag = f' <span style="color:{BOARD_MUTE};font:600 12px {BODY}">out</span>'
        name_style = f"color:{HOT}" if s["mine"] else f"color:{CHALK}"
        rows.append(
            f'<tr{_team(s["team"])}{_standing_attrs(s)}>'
            f'<td style="padding:8px 4px;border-bottom:{border};font:700 22px {COND};color:{HOT};width:26px">{s["seed"]}</td>'
            f'<td style="padding:8px 4px;border-bottom:{border}">'
            f'<div style="font:700 19px/1.1 {COND};{name_style}">{_e(s["team"])}</div>'
            f'<div style="font:12px {BODY};color:{BOARD_MUTE}">{_dots(s["last5"])} {_e(s["streak"])} {_move(s["move"])}{tag}</div></td>'
            f'<td style="padding:8px 4px;border-bottom:{border};font:700 21px {COND};color:{CHALK};white-space:nowrap;text-align:right">{_e(s["record"])}</td>'
            f'<td style="padding:8px 4px;border-bottom:{border};font:14px {BODY};color:{BOARD_MUTE};text-align:right;white-space:nowrap">{_n(s["pf"])}</td>'
            f'</tr>' + _trend_row(s, d))
    moves = []
    if d["moved_in"]:
        moves.append(f"Into the top {d['playoff_teams']}: {_e(', '.join(d['moved_in']))}.")
    if d["moved_out"]:
        moves.append(f"Dropped out: {_e(', '.join(d['moved_out']))}.")
    legend = (f"Dashed line: playoff cut (top {d['playoff_teams']}). Dots: last five games, "
              f"newest on the right. Arrows: seed change since last week.")
    if d["median_games"]:
        legend += " Records include the weekly game against the league median."
    head_id = ""
    if _WEB.get() is not None:
        legend += " Tap a team for its weekly scores, or a column name to sort."
        head_id = ' id="s-playoff-race"'

    return (
        f'<tr><td{_cls("fr-head")}{head_id} '
        f'style="background:{TURF};padding:24px 20px 22px">{_share_btn("sec:playoff-race")}'
        f'<div style="font:700 16px {COND};color:{HOT};letter-spacing:.06em;text-transform:uppercase">'
        f'{_e(league_name)} &middot; {_e(d["season"])} season</div>'
        f'<h1 style="margin:2px 0 4px;font:700 46px/1 {COND};color:{CHALK}">Week {d["week"]}</h1>'
        f'<div style="font:15px {BODY};color:#c7d6cc;margin:0 0 16px">{when}</div>'
        f'<table{_cls("fr-tiles")} role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 16px">'
        f'<tr>{tiles}</tr></table>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="background-color:{NIGHT};border-radius:12px"><tr><td style="padding:4px 12px 8px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"{_sortable()}>'
        f'<tr><th align="left" style="font:600 12px {BODY};color:{BOARD_MUTE};padding:8px 4px" colspan="2"{_sort_key("seed")}>Playoff race</th>'
        f'<th align="right" style="font:600 12px {BODY};color:{BOARD_MUTE};padding:8px 4px"{_sort_key("wins")}>Record</th>'
        f'<th align="right" style="font:600 12px {BODY};color:{BOARD_MUTE};padding:8px 4px"{_sort_key("pf")}>Points</th></tr>'
        f'{"".join(rows)}</table></td></tr></table>'
        + (f'<div style="font:600 15px {BODY};color:{CHALK};margin:12px 0 0">{" ".join(moves)}</div>' if moves else "")
        + f'<div style="font:12px/1.4 {BODY};color:{BOARD_MUTE};margin:8px 0 0">{legend}</div>'
        f'</td></tr>')


def _games(d: dict) -> str:
    cards = []
    for g in d["games"]:
        w, l = g["winner"], g["loser"]

        def line(side, won):
            color = WIN if won and not g["tie"] else MUTE
            weight = INK if won else MUTE
            return (f'<tr><td style="padding:6px 0;font:600 17px {BODY};color:{weight}">{_e(side["team"])}{_you(side)}</td>'
                    f'<td align="right" style="padding:6px 0;font:700 24px {COND};color:{color}">{_n(side["score"])}</td></tr>')

        top = max((w, l), key=lambda s: s["top_player_score"])
        notes = []
        if top["top_player"]:
            notes.append(f"Player of the game: <b>{_e(top['top_player'])}</b> "
                         f"({_e(top['top_player_pos'])}), {_n(top['top_player_score'])} for {_e(top['team'])}.")
        notes.append(f"Left on the bench: {_e(w['team'])} {_n(w['left_on_bench'])} "
                     f"({w['lineup_pct']}% of best lineup), {_e(l['team'])} {_n(l['left_on_bench'])} "
                     f"({l['lineup_pct']}%).")
        if g["series"]:
            s = g["series"]
            kind = (f"All-time series ({s['meetings']} meetings)" if s.get("all_time")
                    else "Season series")
            notes.append(f"{kind}: tied {s['record']}." if s["even"]
                         else f"{kind}: {_e(s['leader'])} leads {s['record']}.")
        flip = ""
        if g["best_lineup_flips"]:
            flip = (f'<div style="margin:8px 0 2px;padding:6px 10px;background:#fff1e6;border-radius:6px;'
                    f'font:600 14px {BODY};color:#8a3300">{_e(l["team"])}\'s best lineup scored '
                    f'{_n(l["best"])}, enough to win.</div>')
        cards.append(_card(
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
            f'{line(w, True)}<tr><td colspan="2" style="border-top:1px solid {LINE};font-size:0;line-height:0">&nbsp;</td></tr>'
            f'{line(l, False)}</table>{flip}'
            f'<div style="font:14px/1.45 {BODY};color:{MUTE};margin:6px 0 2px">{"<br>".join(notes)}</div>',
            accent=w["mine"] or l["mine"],
            attrs=_anchor(f"game:{w['rid']}:{l['rid']}") + _team(w["team"]) + _team2(l["team"])))
    return _section("The games", "Closest first. Best lineup means the most points that roster "
                    "could have started.", "".join(cards))


def _luck(d: dict) -> str:
    rows = []
    for a in d["allplay_week"]:
        rows.append(f'<tr{_team(a["team"])}><td style="padding:6px 0;border-bottom:1px solid {LINE};font:15px {BODY};color:{INK}">'
                    f'{_e(a["team"])}{_you(a)}</td>'
                    f'<td align="right" style="padding:6px 8px;border-bottom:1px solid {LINE};font:14px {BODY};color:{MUTE}">{_n(a["score"])}</td>'
                    f'<td align="right" style="padding:6px 0;border-bottom:1px solid {LINE};font:700 18px {COND};color:{INK}">{a["wins"]}-{a["losses"]}</td></tr>')
    notes = []
    for u in d["unlucky"]:
        rank = 1 + sum(1 for a in d["allplay_week"] if a["score"] > u["score"])
        which = "best score" if rank == 1 else f"{_ordinal(rank)}-best score"
        notes.append(f"Hard luck: {_e(u['team'])} had the week's {which} and still lost.")
    for lk in d["lucky"]:
        rank = 1 + sum(1 for a in d["allplay_week"] if a["score"] < lk["score"])
        which = "lowest score" if rank == 1 else f"{_ordinal(rank)}-lowest score"
        notes.append(f"Got away with one: {_e(lk['team'])} won with the week's {which}.")
    if d["luck"]:
        hi, lo = d["luck"][0], d["luck"][-1]
        if hi["gap"] >= 0.5:
            notes.append(f"Luckiest season: {_e(hi['team'])} has {hi['gap']:.1f} more wins than "
                         f"their scoring against everyone ({hi['allplay']}) would earn.")
        if lo["gap"] <= -0.5:
            notes.append(f"Unluckiest season: {_e(lo['team'])} has {-lo['gap']:.1f} fewer wins than "
                         f"their scoring against everyone ({lo['allplay']}) would earn.")
    inner = (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
             f'<tr><th align="left" style="font:600 12px {BODY};color:{MUTE};padding:4px 0">Team</th>'
             f'<th align="right" style="font:600 12px {BODY};color:{MUTE};padding:4px 8px">Score</th>'
             f'<th align="right" style="font:600 12px {BODY};color:{MUTE};padding:4px 0">Vs everyone</th></tr>'
             f'{"".join(rows)}</table>'
             + "".join(f'<p style="margin:10px 0 0;font:15px/1.45 {BODY};color:{INK}">{n}</p>' for n in notes))
    return _section("Luck", "Each team's record if it had played every other team this week.",
                    _card(inner))


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _power_note(power: list[dict]) -> str:
    """One plain sentence on the team whose power rank is furthest from its standings spot."""
    if not power or "seed" not in power[0]:
        return ""
    up = max(power, key=lambda p: p["seed"] - p["rank"])
    down = max(power, key=lambda p: p["rank"] - p["seed"])
    lines = []
    if up["seed"] - up["rank"] >= 2:
        lines.append(f'{_e(up["team"])} is {_ordinal(up["seed"])} in the standings but '
                     f'{_ordinal(up["rank"])} here: they score like a top team, and their record '
                     "hasn't caught up.")
    if down["rank"] - down["seed"] >= 2:
        lines.append(f'{_e(down["team"])} is {_ordinal(down["seed"])} in the standings but '
                     f'{_ordinal(down["rank"])} here: their record is better than their scoring.')
    return " ".join(lines)


def _power(d: dict) -> str:
    rows = []
    for p in d["power"]:
        if "score" in p:
            detail = (f'Outscored {p["season_pct"]}% of teams this season &middot; '
                      f'{p["recent_pct"]}% the last 3 weeks &middot; {_e(p["record"])}')
            right = (f'<td align="right" valign="middle" style="padding:6px 0 6px 8px;border-bottom:1px solid {LINE};'
                     f'font:700 22px {COND};color:{INK};white-space:nowrap">{p["score"]}</td>')
        else:
            detail = f'{_e(p["record"])} &middot; all-play {_e(p["allplay"])}'
            right = ""
        rows.append(f'<tr{_team(p["team"])}><td valign="middle" style="padding:6px 0;border-bottom:1px solid {LINE};font:700 20px {COND};color:{HOT};width:28px">{p["rank"]}</td>'
                    f'<td style="padding:6px 0;border-bottom:1px solid {LINE}">'
                    f'<div style="font:600 15px {BODY};color:{INK}">{_e(p["team"])}{_you(p)} {_move(p["move"], dark=False)}</div>'
                    f'<div{_cls("fr-wrap")} style="font:13px/1.35 {BODY};color:{MUTE}">{detail}</div></td>'
                    f'{right}</tr>')
    head = ""
    if d["power"] and "score" in d["power"][0]:
        head = (f'<tr><th colspan="2" align="left" style="font:600 12px {BODY};color:{MUTE};padding:4px 0">Team</th>'
                f'<th align="right" style="font:600 12px {BODY};color:{MUTE};padding:4px 0">Score</th></tr>')
    inner = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{head}{"".join(rows)}</table>'
    how = ""
    if d["power"] and "score" in d["power"][0]:
        how = (f'<div style="margin:10px 0 0;padding:10px 12px;background:{PAGE};border-radius:8px;'
               f'font:14px/1.5 {BODY};color:{INK}"><b>How the score works</b> (out of 100)<br>'
               f'<b>Half</b> is how often a team outscored the rest of the league, every week this season.<br>'
               f'<b>30%</b> is the same thing over just the last 3 weeks, so hot teams move up.<br>'
               f'<b>20%</b> is their actual win-loss record.</div>')
    note = _power_note(d["power"])
    note_html = f'<p style="margin:10px 0 0;font:15px/1.45 {BODY};color:{INK}">{note}</p>' if note else ""
    return _section("Power rankings", "Who's playing best right now, not just who has the best "
                    "record. Arrows show the move since last week.", _card(inner + how + note_html))


def _val(r: dict) -> str:
    if r.get("unit") == "games":
        return f"{int(r['value'])} games"
    return _n(r["value"])


def _when(r: dict) -> str:
    if r.get("when"):
        return _e(r["when"])
    return f"{_e(r['season'])}, Week {r['week']}" if r.get("season") else f"Week {r['week']}"


def _season_val(r: dict) -> str:
    v = r["value"]
    if r.get("unit") == "wins":
        return f"{int(v)} win" + ("" if int(v) == 1 else "s")
    return _n(v)


def _history_banner(d: dict) -> str:
    """Right under the scoreboard: any all-time league record that fell or was tied this
    week, then this week's marks that rank among the best (or worst) in league history."""
    h = d.get("history")
    if not h:
        return ""
    chase = [r for r in h.get("season_records", [])
             if r["new"] or r.get("tied") or (r["chase"] or {}).get("on_pace") or (r["chase"] or {}).get("tie_pace")]
    if not (h["new"] or h["tied"] or h["marks"] or h.get("franchise") or chase):
        return ""
    blocks = []
    for r in h["new"]:
        old = r["old"]
        was = (f"Broke {_val(old)}, {_e(old['who'])}, {_when(old)}" if old else "First time on the books")
        k = f"new:{r['label']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:12px 0;border-bottom:1px solid rgba(255,255,255,.12)">'
            f'<div style="font:700 13px {BODY};color:{HOT};letter-spacing:.1em;text-transform:uppercase">'
            f'New league record &middot; {_e(r["label"])}</div>'
            f'<div style="font:700 34px/1.05 {COND};color:{CHALK}">{_val(r)}</div>'
            f'<div style="font:600 15px {BODY};color:{CHALK}">{_e(r["who"])}</div>'
            f'<div style="font:13px {BODY};color:{BOARD_MUTE};margin-top:2px">{was}</div></div>')
    for r in h["tied"]:
        k = f"tied:{r['label']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:12px 0;border-bottom:1px solid rgba(255,255,255,.12)">'
            f'<div style="font:700 13px {BODY};color:{HOT};letter-spacing:.1em;text-transform:uppercase">'
            f'Tied the league record &middot; {_e(r["label"])}</div>'
            f'<div style="font:700 30px/1.05 {COND};color:{CHALK}">{_val(r)}</div>'
            f'<div style="font:600 15px {BODY};color:{CHALK}">{_e(r["tied_by"] or "")}, matching '
            f'{_e(r["who"])}, {_when(r)}</div></div>')
    for r in chase:
        c = r["chase"]
        head = ("New league record" if r["new"] else "Tied the league record" if r.get("tied")
                else "On pace for a league record" if c.get("on_pace") else "On pace to tie a league record")
        line = (f"{_e(c['who'])} finished the regular season at {_season_val({'value': c['now'], 'unit': r['unit']})}"
                if r["new"] or r.get("tied") else
                f"{_e(c['who'])}: {_season_val({'value': c['now'], 'unit': r['unit']})} so far, "
                f"on pace for {_season_val({'value': c['pace'], 'unit': r['unit']})}")
        k = f"chase:{r['label']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:12px 0;border-bottom:1px solid rgba(255,255,255,.12)">'
            f'<div style="font:700 13px {BODY};color:{HOT};letter-spacing:.1em;text-transform:uppercase">'
            f'{head} &middot; {_e(r["label"])}</div>'
            f'<div style="font:600 15px/1.4 {BODY};color:{CHALK}">{line}</div>'
            f'<div style="font:13px {BODY};color:{BOARD_MUTE};margin-top:2px">Record: {_season_val(r)}, {_e(r["who"])}</div></div>')
    for f in h.get("franchise", []):
        words = "Best week in team history" if f["kind"] == "best" else "Worst week in team history"
        k = f"franchise:{f['kind']}:{f['team']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:10px 0;border-bottom:1px solid rgba(255,255,255,.12);'
            f'font:15px/1.4 {BODY};color:{CHALK}">'
            f'<div style="font:700 13px {BODY};color:{HOT};letter-spacing:.1em;text-transform:uppercase">{words}</div>'
            f'<b>{_e(f["team"])}</b> scored <b>{_n(f["value"])}</b>. '
            f'<span style="color:{BOARD_MUTE}">Their {"best" if f["kind"] == "best" else "worst"} before: '
            f'{_n(f["old"])}, {_e(f["old_when"])}.</span></div>')
    for m in [m for m in h["marks"] if m["rank"] is None]:
        k = f"mark:{m['words']}:{m['who']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:10px 0;border-bottom:1px solid rgba(255,255,255,.12);'
            f'font:15px/1.4 {BODY};color:{CHALK}">'
            f'<div style="font:700 13px {BODY};color:{HOT};letter-spacing:.1em;text-transform:uppercase">'
            f'Close to the {_e(m["words"])} ever</div>'
            f'<b>{_e(m["who"])}</b>, <b>{_n(m["value"])}</b>. '
            f'<span style="color:{BOARD_MUTE}">{_n(m["short_by"])} off the league record: '
            f'{_n(m["record"])}, {_e(m["record_who"])}.</span></div>')
    for m in [m for m in h["marks"] if m["rank"] is not None]:
        k = f"mark:{m['words']}:{m['who']}"
        blocks.append(
            f'<div{_anchor(k)} style="padding:10px 0;border-bottom:1px solid rgba(255,255,255,.12);'
            f'font:15px/1.4 {BODY};color:{CHALK}">'
            f'<span style="font:700 22px {COND};color:{HOT}">{_ordinal(m["rank"])}</span> '
            f'{m["words"]} in league history: <b>{_n(m["value"])}</b>, {_e(m["who"])}. '
            f'<span style="color:{BOARD_MUTE}">{_n(m["short_by"])} off the record.</span></div>')
    made = h["new"] or any(r["new"] for r in chase)
    title = ("League history was made" if made else
             "A league record was matched" if h["tied"] else
             "Team history was made" if h.get("franchise") else "Against league history")
    span = _e(h.get("span") or "")
    jump = ' id="s-history" data-jump="History"' if _WEB.get() is not None else ""
    return (f'<tr><td{jump} style="padding:22px 20px 4px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="background-color:{NIGHT};border-radius:12px;border-top:4px solid {HOT}">'
            f'<tr><td{_cls("fr-hb")} style="padding:14px 16px 6px">{_share_btn("sec:history")}'
            f'<div style="font:700 26px/1.05 {COND};color:{CHALK}">{title}</div>'
            f'<div style="font:12px {BODY};color:{BOARD_MUTE};margin:2px 0 2px">{span}</div>'
            f'{"".join(blocks)}</td></tr></table></td></tr>')


def _all_time(d: dict) -> str:
    h = d.get("history")
    if not h:
        return ""
    rows = []
    for r in h["records"]:
        badge = ""
        if r["new"]:
            badge = (f' <span style="background:{HOT};color:#111;font:700 11px {BODY};padding:2px 6px;'
                     f'border-radius:4px">NEW</span>')
        elif r["tied"]:
            badge = (f' <span style="background:{INK};color:#fff;font:700 11px {BODY};padding:2px 6px;'
                     f'border-radius:4px">TIED</span>')
        rows.append(f'<tr><td style="padding:7px 0;border-bottom:1px solid {LINE};font:14px {BODY};color:{MUTE}">{_e(r["label"])}{badge}</td>'
                    f'<td align="right" style="padding:7px 0;border-bottom:1px solid {LINE}">'
                    f'<div style="font:700 19px {COND};color:{INK}">{_val(r)}</div>'
                    f'<div style="font:13px {BODY};color:{INK}">{_e(r["who"])}, {_when(r)}</div></td></tr>')
    for r in h.get("season_records", []):
        c = r["chase"]
        badge = (f' <span style="background:{HOT};color:#111;font:700 11px {BODY};padding:2px 6px;'
                 f'border-radius:4px">NEW</span>' if r["new"] else "")
        chase = ""
        if c and not r["new"] and not r.get("tied"):
            chase = (f'<div style="font:12px {BODY};color:{MUTE}">This season: {_e(c["who"])}, '
                     + (f'{_season_val({"value": c["now"], "unit": r["unit"]})}' if c["done"] else
                        f'on pace for {_season_val({"value": c["pace"], "unit": r["unit"]})}') + '</div>')
        rows.append(f'<tr><td style="padding:7px 0;border-bottom:1px solid {LINE};font:14px {BODY};color:{MUTE}">{_e(r["label"])}{badge}</td>'
                    f'<td align="right" style="padding:7px 0;border-bottom:1px solid {LINE}">'
                    f'<div style="font:700 19px {COND};color:{INK}">{_season_val(r)}</div>'
                    f'<div style="font:13px {BODY};color:{INK}">{_e(r["who"])}</div>{chase}</td></tr>')
    inner = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
    champs = ""
    if h["champions"]:
        champs = (f'<p style="margin:10px 0 0;font:13px/1.5 {BODY};color:{MUTE}"><b style="color:{INK}">Champions:</b> '
                  + "; ".join(f"{_e(c['season'])} {_e(c['team'])}" for c in reversed(h["champions"])) + "</p>")
    if h.get("season_records"):
        lede = f"The league's all-time marks, {_e(h['first_season'])} to now."
    else:
        lede = (f"The league's all-time marks, regular season, {_e(h['first_season'])} to now. "
                "Streaks carry over from one season to the next.")
    notes = "".join(f'<p style="margin:6px 0 0;font:12px/1.45 {BODY};color:{MUTE}">{_e(n)}</p>'
                    for n in h.get("notes") or [])
    return _section("League record book", lede, _card(inner + champs + notes))


def _career(d: dict) -> str:
    h = d.get("history")
    if not h or not h["career"]:
        return ""
    rows = []
    for i, c in enumerate(h["career"], 1):
        titles = (f' <span style="color:{HOT}">' + "&#9733;" * c["titles"] + "</span>") if c["titles"] else ""
        rows.append(f'<tr><td style="padding:6px 0;border-bottom:1px solid {LINE};font:700 18px {COND};color:{HOT};width:24px">{i}</td>'
                    f'<td style="padding:6px 0;border-bottom:1px solid {LINE};font:15px {BODY};color:{INK}">{_e(c["team"])}{_you(c)}{titles}'
                    f'<div style="font:12px {BODY};color:{MUTE}">{c["seasons"]} season{"s" if c["seasons"] != 1 else ""}</div></td>'
                    f'<td align="right" style="padding:6px 0;border-bottom:1px solid {LINE};font:700 18px {COND};color:{INK};white-space:nowrap">{_e(c["record"])}'
                    f'<div style="font:12px {BODY};color:{MUTE}">{c["pct"]:.3f} &middot; {_n(c["ppg"])} a game</div></td></tr>')
    inner = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
    return _section("All-time standings", "Every manager in the league this season, by career "
                    "regular-season win rate, counting only their own seasons. Stars are titles.", _card(inner))


def _records(d: dict) -> str:
    if not d["records"]:
        return ""
    rows = []
    for r in d["records"]:
        badge = (f' <span style="background:{HOT};color:#111;font:700 11px {BODY};padding:2px 6px;'
                 f'border-radius:4px">NEW</span>' if r["new"] else "")
        was = ""
        if r["new"] and r["old"]:
            was = f'<div style="font:12px {BODY};color:{MUTE}">Was {_n(r["old"]["value"])}, {_e(r["old"]["who"])}, Week {r["old"]["week"]}</div>'
        rows.append(f'<tr><td style="padding:7px 0;border-bottom:1px solid {LINE};font:14px {BODY};color:{MUTE}">{_e(r["label"])}{badge}</td>'
                    f'<td align="right" style="padding:7px 0;border-bottom:1px solid {LINE}">'
                    f'<div style="font:700 19px {COND};color:{INK}">{_n(r["value"])}</div>'
                    f'<div style="font:13px {BODY};color:{INK}">{_e(r["who"])}, Week {r["week"]}</div>{was}</td></tr>')
    fresh = sum(1 for r in d["records"] if r["new"])
    lede = (f"{fresh} season record{'s' if fresh != 1 else ''} fell this week." if fresh
            else "No season records fell this week. Here's what stands.")
    inner = f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(rows)}</table>'
    return _section("Season record watch" if d.get("history") else "Record watch", lede, _card(inner))


def _pickups(d: dict) -> str:
    if not d["pickups"]:
        return ""
    lines = [f'<p style="margin:4px 0;font:15px/1.45 {BODY};color:{INK}"><b>{_e(p["player"])}</b> '
             f'({_e(p["position"])}), {_n(p["score"])} for {_e(p["team"])}, picked up in Week {p["added_week"]}.</p>'
             for p in d["pickups"]]
    return _section("Pickups that paid off", "Waiver and free-agent adds who started this week.",
                    _card("".join(lines)))


def _next(d: dict) -> str:
    if not d["next_up"]:
        return ""
    rows = []
    for n in d["next_up"]:
        def side(team, seed, rec):
            s = f'<span style="color:{HOT};font:700 15px {COND}">{seed}</span> ' if seed else ""
            return f'{s}{_e(team)} <span style="color:{MUTE};font-size:13px">{_e(rec)}</span>'
        bold = "font-weight:600;" if n["mine"] else ""
        rows.append(f'<p style="margin:6px 0;font:15px/1.4 {BODY};{bold}color:{INK}">'
                    f'{side(n["a"], n["a_seed"], n["a_record"])} &nbsp;vs&nbsp; '
                    f'{side(n["b"], n["b_seed"], n["b_record"])}</p>')
    return _section(f"Up next: Week {d['week'] + 1}", f"Seeds after Week {d['week']}.",
                    _card("".join(rows)))


BRAND = "Fantasy Recaps"


def _wordmark(size: int = 18) -> str:
    """A text logo: an orange FR badge and the name. No image, so every email app shows it."""
    badge = size + 8
    return (f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
            f'<td width="{badge}" height="{badge}" align="center" valign="middle" '
            f'style="background:{HOT};border-radius:6px;font:700 {size - 3}px/{badge}px {COND};'
            f'color:#111;letter-spacing:.02em">FR</td>'
            f'<td style="padding-left:8px;font:700 {size}px {COND};color:{CHALK};'
            f'letter-spacing:.12em;text-transform:uppercase;white-space:nowrap">{BRAND}</td>'
            f'</tr></table>')


def _masthead(d: dict) -> str:
    return (f'<tr><td style="background:{NIGHT};padding:14px 20px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
            f'<td valign="middle">{_wordmark()}</td>'
            f'<td align="right" valign="middle" style="font:600 13px {BODY};color:{BOARD_MUTE};'
            f'letter-spacing:.08em;text-transform:uppercase;white-space:nowrap">Week {d["week"]} report</td>'
            f'</tr></table></td></tr>'
            f'<tr><td style="background:{HOT};height:4px;font-size:0;line-height:0">&nbsp;</td></tr>')


def _footer(league_name: str, sign_off: str, built: str, source: str = "Sleeper") -> str:
    built_line = f"Built from {_e(league_name)}'s {_e(source)} data" + (f" on {_e(built)}" if built else "")
    return (f'<tr><td style="background:{HOT};height:4px;font-size:0;line-height:0">&nbsp;</td></tr>'
            f'<tr><td align="center" style="background:{TURF};padding:22px 20px 26px">'
            + (f'<div style="font:700 18px {COND};color:{CHALK};margin:0 0 14px">{_e(sign_off)}</div>'
               if sign_off else "")
            + f'<div style="font:600 11px {BODY};color:{BOARD_MUTE};letter-spacing:.14em;'
            f'text-transform:uppercase;margin:0 0 6px">Powered by</div>'
            f'<table role="presentation" cellpadding="0" cellspacing="0" align="center"><tr><td>'
            f'{_wordmark(20)}</td></tr></table>'
            f'<div style="font:12px/1.5 {BODY};color:{BOARD_MUTE};margin:14px 0 0">'
            f'{built_line}. Every score comes straight from the league.<br>'
            f'Weekly recaps and dashboards for fantasy leagues.</div>'
            f'</td></tr>')


def _preheader(d: dict) -> str:
    """The line email apps show after the subject in the inbox."""
    bits = []
    h = d.get("history")
    for r in (h or {}).get("new", [])[:1]:
        bits.append(f"New league record: {r['label'].lower()}, {_val(r)} by {r['who']}.")
    if h and not h.get("new"):
        for f in h.get("franchise", [])[:1]:
            bits.append(f"{f['team']} had the {f['kind']} week in team history, {_n(f['value'])}.")
    if d["high_score"]:
        bits.append(f"{d['high_score']['team']} put up the week's high score, {_n(d['high_score']['score'])}.")
    if d["games"]:
        g = d["games"][0]
        bits.append(f"Closest game: {g['winner']['team']} by {_n(g['margin'])}.")
    bits.append("Playoff race, luck, power rankings and league records inside."
                if h else "Playoff race, luck, power rankings and records inside.")
    text = _e(" ".join(bits))
    return (f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;'
            f'mso-hide:all">{text}{"&#8199;&#65279;&#847; " * 40}</div>')


def _web_bar(web_url: str) -> str:
    """A slim line above the masthead in the email, linking to the page version."""
    return (f'<tr><td align="right" style="background:{NIGHT};padding:8px 20px 0;'
            f'font:600 12px {BODY};letter-spacing:.04em">'
            f'<a href="{_e(web_url)}" style="color:{BOARD_MUTE};text-decoration:underline">'
            f'View on the web</a></td></tr>')


def _all_weeks_link(href: str) -> str:
    return (f'<tr><td align="center" style="padding:4px 20px 22px;font:600 14px {BODY}">'
            f'<a href="{_e(href)}" style="color:{TURF2};text-decoration:none">&larr; All weeks</a></td></tr>')


# --- web page only: share cards, jump bar, team picker, sorting ---------------------------

def _web_head() -> str:
    return ('<style>'
            'html{scroll-behavior:smooth}[id]{scroll-margin-top:104px}'
            f'.fr-bar{{position:sticky;top:0;z-index:5;background:{NIGHT};box-shadow:0 2px 10px rgba(0,0,0,.25)}}'
            '.fr-bar-in{max-width:636px;margin:0 auto;padding:8px 8px 0}'
            '.fr-chips{display:flex;gap:6px;overflow-x:auto;padding:0 0 8px;scrollbar-width:none}'
            '.fr-chips::-webkit-scrollbar{display:none}'
            f'.fr-chip{{flex:none;padding:7px 12px;border-radius:999px;background:rgba(255,255,255,.1);color:{CHALK};'
            f'font:600 13px {BODY};text-decoration:none;white-space:nowrap}}'
            f'.fr-chip.on{{background:{HOT};color:{NIGHT}}}'
            f'.fr-pickrow{{display:flex;align-items:center;gap:8px;padding:0 4px 8px;font:600 12px {BODY};color:{BOARD_MUTE}}}'
            '.fr-follow{display:flex;align-items:center;gap:8px;flex:1;min-width:0}'
            f'.fr-view{{display:flex;flex:none;border:1px solid rgba(255,255,255,.25);border-radius:8px;overflow:hidden}}'
            f'.fr-view button{{border:0;padding:6px 9px;background:none;color:{CHALK};font:600 12px {BODY};cursor:pointer;white-space:nowrap}}'
            f'.fr-view button.on{{background:{HOT};color:{NIGHT}}}'
            '.fr-week .fr-hist{display:none!important}'
            f'.fr-pickrow select{{flex:1;min-width:0;padding:6px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.25);'
            f'background:{TURF};color:{CHALK};font:600 14px {BODY}}}'
            f'.fr-pick{{background:rgba(255,106,19,.16)!important;box-shadow:inset 4px 0 0 {HOT}}}'
            f'table.fr-pick{{box-shadow:0 0 0 2px {HOT}}}'
            f'.fr-share{{position:absolute;top:22px;right:14px;z-index:1;display:flex;align-items:center;'
            f'justify-content:center;width:32px;height:32px;margin:0;padding:0;border-radius:999px;'
            f'border:1px solid {LINE};background:#fff;color:{TURF};cursor:pointer;-webkit-tap-highlight-color:transparent}}'
            f'.fr-share.fr-dark{{top:12px;right:12px;background:rgba(255,255,255,.08);border-color:rgba(255,255,255,.28);color:{CHALK}}}'
            '.fr-share svg{flex:none}'
            'td[id^="s-"],.fr-hb{position:relative}'
            'td[id^="s-"]>h2,.fr-hb>div:first-of-type{padding-right:42px}'
            '.fr-main{table-layout:fixed}'
            '.fr-main td{overflow-wrap:anywhere}'
            '@media (max-width:540px){'
            '.fr-outer{padding:0 0 20px!important}'
            '.fr-main{border-radius:0!important;border-left:0!important;border-right:0!important}'
            '.fr-main td[id^="s-"]{padding-left:14px!important;padding-right:14px!important}'
            '.fr-head{padding:18px 12px 18px!important}'
            '.fr-head h1{font-size:40px!important}'
            '.fr-tiles,.fr-tiles>tbody,.fr-tiles tr{display:block;width:100%}'
            '.fr-tile{display:block;padding:0 0 8px!important}'
            '.fr-wrap{white-space:normal!important}'
            '}'
            '.fr-sort th[data-sort]{cursor:pointer;-webkit-tap-highlight-color:transparent}'
            '.fr-sort th.fr-up::after{content:" \\25B2"}.fr-sort th.fr-down::after{content:" \\25BC"}'
            '.fr-sort tr[data-seed]{cursor:pointer}'
            f'.fr-toast{{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:{INK};color:#fff;'
            f'padding:10px 16px;border-radius:999px;font:600 14px {BODY};opacity:0;transition:opacity .2s;'
            'pointer-events:none;z-index:9}.fr-toast.on{opacity:1}'
            '</style>')


def _web_bar_top(d: dict) -> str:
    """The sticky bar on the web page: section chips and a team picker."""
    mine = next((s["team"] for s in d["standings"] if s.get("mine")), "")
    opts = '<option value="">Everyone</option>' + "".join(
        f'<option value="{_e(s["team"])}"{" selected" if s["team"] == mine else ""}>{_e(s["team"])}</option>'
        for s in sorted(d["standings"], key=lambda s: s["team"].lower()))
    return ('<div class="fr-bar"><div class="fr-bar-in">'
            '<div class="fr-pickrow"><label class="fr-follow">Follow<select id="fr-team" aria-label="Follow a team">'
            f'{opts}</select></label>'
            '<div class="fr-view" role="group" aria-label="What to show">'
            '<button type="button" data-view="week">This week</button>'
            '<button type="button" data-view="all">Full report</button></div></div>'
            '<nav class="fr-chips" id="fr-chips" aria-label="Sections"></nav>'
            '</div></div><div class="fr-toast" id="fr-toast" role="status"></div>')


_SCRIPT = """
(function(){
var b=document.body,root=b.getAttribute('data-share-root'),key='fr-team-'+b.getAttribute('data-league');
var toastEl=document.getElementById('fr-toast'),tt;
function toast(t){toastEl.textContent=t;toastEl.classList.add('on');clearTimeout(tt);tt=setTimeout(function(){toastEl.classList.remove('on')},2600)}
/* Share: a link whose chat preview is the section's card and which opens the recap at that section. */
function share(id,title){
  var url=location.origin+root+id;
  if(navigator.share){return navigator.share({title:title,url:url}).catch(function(e){if(e.name!=='AbortError')copy(url)})}
  copy(url)}
function copy(url){
  if(navigator.clipboard){navigator.clipboard.writeText(url).then(function(){toast('Link copied. Paste it in the group chat.')},function(){location.href=url})}
  else{location.href=url}}
document.addEventListener('click',function(e){var c=e.target.closest('[data-card]');if(!c)return;e.preventDefault();e.stopPropagation();
  share(c.getAttribute('data-card'),c.getAttribute('data-title'))});
/* Section chips, lit for the section on screen. */
var nav=document.getElementById('fr-chips'),secs=[].slice.call(document.querySelectorAll('[data-jump]')),chips={};
secs.forEach(function(s){var a=document.createElement('a');a.className='fr-chip';a.href='#'+s.id;
  a.textContent=s.getAttribute('data-jump');if(s.closest('.fr-hist'))a.classList.add('fr-hist');nav.appendChild(a);chips[s.id]=a});
/* This week or the full report; ?view=week opens on this week only. */
var views=[].slice.call(document.querySelectorAll('[data-view]'));
function view(v,push){b.classList.toggle('fr-week',v==='week');views.forEach(function(x){x.classList.toggle('on',x.getAttribute('data-view')===v)});
  if(push&&history.replaceState){var u=new URL(location.href);if(v==='week')u.searchParams.set('view','week');else u.searchParams.delete('view');
  history.replaceState(null,'',u.pathname+u.search+u.hash)}}
views.forEach(function(x){x.addEventListener('click',function(){view(x.getAttribute('data-view'),true)})});
view(new URLSearchParams(location.search).get('view')==='week'?'week':'all',false);
if('IntersectionObserver' in window){var io=new IntersectionObserver(function(es){es.forEach(function(en){
  if(en.isIntersecting){for(var k in chips)chips[k].classList.remove('on');var c=chips[en.target.id];if(c){c.classList.add('on');
  nav.scrollTo({left:c.offsetLeft-12,behavior:'smooth'})}}})},{rootMargin:'-110px 0px -65% 0px'});secs.forEach(function(s){io.observe(s)})}
/* Follow a team: light up its rows and games everywhere, remembered on this phone. */
var sel=document.getElementById('fr-team');
try{var saved=localStorage.getItem(key);if(saved!==null)sel.value=saved}catch(e){}
function follow(){var t=sel.value;document.querySelectorAll('[data-team]').forEach(function(el){
  var on=t&&(el.getAttribute('data-team')===t||el.getAttribute('data-team2')===t);el.classList.toggle('fr-pick',!!on)})}
sel.addEventListener('change',function(){try{localStorage.setItem(key,sel.value)}catch(e){}follow()});follow();
/* Playoff race: tap a header to sort, tap a team to see its weekly scores. */
document.querySelectorAll('table.fr-sort').forEach(function(tb){
  var rows=function(){return [].slice.call(tb.querySelectorAll('tr[data-seed]'))};
  tb.querySelectorAll('th[data-sort]').forEach(function(th){th.addEventListener('click',function(){
    var k=th.getAttribute('data-sort'),down=th.classList.contains('fr-up')||(!th.classList.contains('fr-down')&&k!=='seed');
    tb.querySelectorAll('th').forEach(function(h){h.classList.remove('fr-up','fr-down')});th.classList.add(down?'fr-down':'fr-up');
    var r=rows();r.sort(function(a,b){var x=+a.getAttribute('data-'+k),y=+b.getAttribute('data-'+k);return down?y-x:x-y});
    r.forEach(function(row){var t=row.nextElementSibling,par=row.parentNode;par.appendChild(row);
      if(t&&t.classList.contains('fr-trend'))par.appendChild(t)})})});
  rows().forEach(function(row){row.addEventListener('click',function(){var t=row.nextElementSibling;
    if(t&&t.classList.contains('fr-trend'))t.hidden=!t.hidden})})});
})();
"""


def _web_script() -> str:
    return "<script>" + _SCRIPT.strip() + "</script>"


def render_html(d: dict, league_name: str, storyline: str | None = None,
                notes: list[str] | None = None, built: str = "",
                sign_off: str = "", web_url: str | None = None, web: bool = False,
                index_href: str = "./", cards: list[dict] | None = None) -> str:
    """The email (web=False), optionally linking to web_url, or the web page (web=True).
    `cards` are the week's share cards (recap.share), which only the web page offers."""
    if not web:
        return _render(d, league_name, storyline, notes, built, sign_off, web_url, False, index_href, [])
    token = _WEB.set({"cards": {m["key"]: m for m in cards or []}})
    try:
        return _render(d, league_name, storyline, notes, built, sign_off, web_url, True, index_href,
                       cards or [])
    finally:
        _WEB.reset(token)


def _render(d, league_name, storyline, notes, built, sign_off, web_url, web, index_href, cards) -> str:
    parts = [] if web or not web_url else [_web_bar(web_url)]
    parts.append(_masthead(d))
    if notes:
        parts.append(f'<tr><td style="padding:10px 20px;background:#fff1e6;font:14px {BODY};color:#8a3300">'
                     + "<br>".join(_e(n) for n in notes) + "</td></tr>")
    parts.append(_header(d, league_name))
    parts.append(_history_banner(d))
    if storyline:
        paras = "".join(f'<p style="margin:0 0 10px;font:16px/1.55 {BODY};color:{INK}">{_e(p)}</p>'
                        for p in storyline.split("\n") if p.strip())
        parts.append(_section("The story", "", _card(paras, accent=True)))
    history = [_records(d), _all_time(d), _career(d)]
    if web:  # on the web page, "This week" hides the record book and all-time sections
        history = [h.replace("<tr>", '<tr class="fr-hist">', 1) for h in history]
    parts += [_games(d), _luck(d), _power(d), *history, _pickups(d), _next(d)]
    if web:
        parts.append(_all_weeks_link(index_href))
    parts.append(_footer(league_name, sign_off, built, d.get("source") or "Sleeper"))
    outer_cls, main_cls = (' class="fr-outer"', ' class="fr-main"') if web else ("", "")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light">'
        + ('<meta name="robots" content="noindex,nofollow">' + _web_head() if web else '')
        + f'<title>{_e(league_name)}: Week {d["week"]}</title>'
        '<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700'
        '&family=Barlow:wght@400;600&display=swap" rel="stylesheet"></head>'
        + (f'<body style="margin:0;padding:0;background:#e9ece8" data-share-root="{_e(index_href)}share/" '
           f'data-league="{_e(index_href.strip("/"))}">{_web_bar_top(d)}' if web else
           f'<body style="margin:0;padding:0;background:#e9ece8">{_preheader(d)}')
        + f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#e9ece8">'
        f'<tr><td{outer_cls} align="center" style="padding:16px 8px 28px">'
        f'<table{main_cls} role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:620px;background:{PAGE};border:1px solid {LINE};border-radius:14px;'
        f'overflow:hidden">'
        + "".join(parts)
        + '</table></td></tr></table>' + (_web_script() if web else '') + '</body></html>')


def render_index(league_name: str, slug: str, weeks: list[int], sign_off: str = "",
                 source: str = "Sleeper") -> str:
    """The league's page listing every published week, newest first."""
    rows = "".join(
        f'<tr><td style="padding:0 20px"><a href="/{_e(slug)}/week-{w:02d}" style="display:block;padding:14px 4px;'
        f'border-bottom:1px solid {LINE};font:700 20px {COND};color:{TURF};text-decoration:none">'
        f'Week {w} recap <span style="color:{HOT}">&rarr;</span></a></td></tr>'
        for w in sorted(weeks, reverse=True))
    head = (f'<tr><td style="background:{NIGHT};padding:14px 20px">{_wordmark()}</td></tr>'
            f'<tr><td style="background:{HOT};height:4px;font-size:0;line-height:0">&nbsp;</td></tr>'
            f'<tr><td style="padding:22px 20px 8px;font:700 30px {COND};color:{INK}">{_e(league_name)}</td></tr>'
            f'<tr><td style="padding:0 20px 10px;font:14px {BODY};color:{MUTE}">Every weekly recap, newest first.</td></tr>')
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow">'
        f'<title>{_e(league_name)}: weekly recaps</title>'
        '<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@600;700'
        '&family=Barlow:wght@400;600&display=swap" rel="stylesheet"></head>'
        '<body style="margin:0;padding:0;background:#e9ece8">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        '<td align="center" style="padding:16px 8px 28px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'style="max-width:620px;background:{PAGE};border:1px solid {LINE};border-radius:14px;overflow:hidden">'
        + head + rows
        + '<tr><td style="height:18px"></td></tr>'
        + _footer(league_name, sign_off, "", source)
        + '</table></td></tr></table></body></html>')
