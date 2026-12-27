"""Shareable cards for the web page: one picture and one link for each main section.

Each section of the week (the playoff race, this week's league history, the games, luck,
power rankings, pickups) gets a 1200x630 PNG and a tiny page at /<league>/share/<id>.
A link dropped in a group chat unfurls into that section's picture, and tapping it opens
the recap right at that section. The web page's Share button sends the link, not a file.

Only the web page uses this. The email stays as it is: no scripts, no pictures.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

W, H = 1200, 630
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

NIGHT, TURF, CHALK, HOT = (8, 48, 28), (15, 74, 44), (243, 246, 242), (255, 106, 19)
MUTE, WIN, LOSS = (169, 192, 177), (79, 214, 144), (232, 91, 79)
YARD, RULE = (20, 66, 42), (40, 90, 62)  # faint yard lines, footer rule


def set_colors(colors: dict[str, str] | None) -> None:
    """Draws the pictures in a league's colors (see theme.py). The turf colors keep the
    original pictures exactly."""
    global NIGHT, TURF, CHALK, HOT, MUTE, YARD, RULE
    from . import theme
    c = colors or theme.TURF
    NIGHT, TURF, CHALK, HOT, MUTE = (theme.rgb(c[k]) for k in ("night", "turf", "chalk", "hot", "board_mute"))
    if all(c[k].lower() == theme.TURF[k] for k in ("night", "turf", "turf2", "board_mute")):
        YARD, RULE = (20, 66, 42), (40, 90, 62)
    else:
        YARD = theme.mix(NIGHT, theme.rgb(c["turf2"]), 0.75)
        RULE = theme.mix(TURF, MUTE, 0.3)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40] or "x"


def _n(v: float) -> str:
    return f"{v:.2f}"


def _poss(name: str) -> str:
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _holders(who: str) -> str:
    parts = [w for w in who.split(";") if w.strip()]
    return who if len(parts) < 2 else f"shared by {len(parts)} teams"


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _season_val(value: float, unit: str) -> str:
    if unit == "pts":
        return f"{value:,.2f}"
    v = int(value) if float(value).is_integer() else value
    return f"{v} {unit[:-1] if v == 1 and unit.endswith('s') else unit}"


def moments(d: dict) -> list[dict]:
    """The week's shareable moments, biggest first. Each has a key the page uses to put
    a Share button on the matching block, an id for its files, and the card's words."""
    wk = d["week"]
    out: list[dict] = []

    def add(key, kicker, big, name, lines, tone="hot", title=None):
        mid = _slug(key.replace(":", "-"))
        if any(m["id"] == mid for m in out):
            mid = f"{mid}-{len(out)}"
        out.append({"key": key, "id": f"week-{wk:02d}-{mid}", "kicker": kicker, "big": big,
                    "name": name, "lines": [ln for ln in lines if ln], "tone": tone,
                    "title": title or f"{kicker}: {name}, {big}"})

    h = d.get("history") or {}
    for r in h.get("new", []):
        old = r.get("old")
        was = (f"Broke {_n(old['value'])}, {old['who']}, {old.get('when') or old.get('season') or ''}".rstrip(", ")
               if old else "First time on the books")
        add(f"new:{r['label']}", f"New league record · {r['label']}", _n(r["value"]), r["who"], [was])
    for r in h.get("tied", []):
        add(f"tied:{r['label']}", f"Tied the league record · {r['label']}", _n(r["value"]),
            r.get("tied_by") or "", [f"Matching {r['who']}"])
    for r in h.get("season_records", []):
        c = r.get("chase") or {}
        if not (r["new"] or r.get("tied") or c.get("on_pace") or c.get("tie_pace")):
            continue
        head = ("New league record" if r["new"] else "Tied the league record" if r.get("tied")
                else "On pace for a league record" if c.get("on_pace") else "On pace to tie a league record")
        big = _season_val(c["now"], r["unit"])
        line = ("Finished the regular season" if r["new"] or r.get("tied")
                else f"So far, on pace for {_season_val(c['pace'], r['unit'])}")
        add(f"chase:{r['label']}", f"{head} · {r['label']}", big, c.get("who", ""),
            [line, f"Record: {_season_val(r['value'], r['unit'])}, {_holders(r['who'])}"])
    for f in h.get("franchise", []):
        best = f["kind"] == "best"
        add(f"franchise:{f['kind']}:{f['team']}",
            "Best week in team history" if best else "Worst week in team history",
            _n(f["value"]), f["team"],
            [f"Their {'best' if best else 'worst'} before: {_n(f['old'])}, {f['old_when']}"],
            tone="win" if best else "loss")
    for m in h.get("marks", []):
        if m["rank"] is None:
            add(f"mark:{m['words']}:{m['who']}", f"Close to the {m['words']} ever", _n(m["value"]),
                m["who"], [f"{_n(m['short_by'])} off the league record: {_n(m['record'])}, {m['record_who']}"])
        else:
            add(f"mark:{m['words']}:{m['who']}",
                f"{_ordinal(m['rank'])} {m['words']} in league history", _n(m["value"]), m["who"],
                [f"{_n(m['short_by'])} off the record"])

    hs, ls = d.get("high_score"), d.get("low_score")
    if hs:
        add("high", f"Week {wk} high score", _n(hs["score"]), hs["team"],
            [f"Beat {hs['wins']} of {hs['wins'] + hs['losses']} teams this week"], tone="win")
    if ls and hs and ls["team"] != hs["team"]:
        add("low", f"Week {wk} low score", _n(ls["score"]), ls["team"],
            [f"Would have lost to all {ls['losses']} other teams"], tone="loss")
    top = (d.get("top_players") or [None])[0]
    if top:
        add("player", f"Week {wk} player of the week", _n(top["score"]),
            f"{top['player']} ({top['position']})", [f"For {top['team']}"])
    for g in d.get("games", []):
        w, l = g["winner"], g["loser"]
        verb = "tied" if g["tie"] else "beat"
        lines = [f"{w['team']} {_n(w['score'])}", f"{l['team']} {_n(l['score'])}"]
        star = max((w, l), key=lambda s: s["top_player_score"])
        if star.get("top_player"):
            lines.append(f"Player of the game: {star['top_player']}, {_n(star['top_player_score'])}")
        kicker = (f"Week {wk} · won by {_n(g['margin'])}" if not g["tie"] else f"Week {wk} · a tie")
        if g.get("best_lineup_flips"):
            kicker = f"Week {wk} · {_poss(l['team'])} bench would have won it"
        add(f"game:{w['rid']}:{l['rid']}", kicker, f"{_n(w['score'])}–{_n(l['score'])}",
            f"{w['team']} {verb} {l['team']}", lines[2:], tone="win",
            title=f"{w['team']} {verb} {l['team']} {_n(w['score'])}–{_n(l['score'])}")
    return out


def _anchor_slug(title: str) -> str:
    """The id the web page gives a section ("The games" -> "the-games"), without the s-."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def _history_lead(d: dict) -> dict | None:
    """The week's biggest piece of league history: a record broken or tied first, then a
    team's best or worst week ever, then marks near a record, then season records on pace."""
    def rank(m):
        k = m["key"]
        if k.startswith(("new:", "tied:")) or (k.startswith("chase:") and not m["kicker"].startswith("On pace")):
            return 0
        if k.startswith("franchise:"):
            return 1
        if k.startswith("mark:"):
            return 2
        return 3
    hist = [m for m in moments(d) if m["key"].startswith(("new:", "tied:", "chase:", "franchise:", "mark:"))]
    return min(hist, key=rank) if hist else None


def sections(d: dict, league_name: str = "") -> list[dict]:
    """One share card per main section of the week, in page order. Each has the key the page
    uses to put the Share button on that section, the section's id on the page to jump to,
    and either list rows or, for league history, the week's biggest moment."""
    wk = d["week"]
    out: list[dict] = []

    def add(name, kicker, head, desc, rows=None, cut=None, moment=None, title=None):
        anchor = "playoff-race" if name == "playoff-race" else "history" if name == "history" else _anchor_slug(name)
        out.append({"key": f"sec:{anchor}", "id": f"week-{wk:02d}-{anchor}", "anchor": f"s-{anchor}",
                    "kicker": kicker, "head": head, "desc": desc, "rows": rows or [], "cut": cut,
                    "moment": moment, "kind": "moment" if moment else "list",
                    "title": title or f"{kicker}: {head}"})

    standings = d.get("standings") or []
    if standings:
        n = d.get("playoff_teams") or 0
        lead = standings[0]
        rows = [(str(s["seed"]), s["team"], s["record"], bool(s.get("mine"))) for s in standings[:max(n + 2, 6)]]
        if d.get("in_regular") and d.get("weeks_left"):
            head = f"{d['weeks_left']} week{'s' if d['weeks_left'] != 1 else ''} left, top {n} get in"
        elif d.get("in_regular"):
            head = f"Last week of the regular season, top {n} get in"
        else:
            head = "Final regular-season standings"
        add("playoff-race", f"Week {wk} · Playoff race", head,
            f"{lead['team']} leads at {lead['record']}.", rows,
            cut=n if d.get("in_regular") and n < len(rows) else None,
            title=f"Week {wk} playoff race: {lead['team']} leads at {lead['record']}")

    lead_moment = _history_lead(d)
    if lead_moment:
        add("history", lead_moment["kicker"], lead_moment["name"], " · ".join(lead_moment["lines"][:1]),
            moment=lead_moment, title=lead_moment["title"])

    games = d.get("games") or []
    if games:
        rows = [("", f"{g['winner']['team']} {'tied' if g['tie'] else 'beat'} {g['loser']['team']}",
                 f"{_n(g['winner']['score'])}–{_n(g['loser']['score'])}", False) for g in games]
        close = games[0]
        add("The games", f"Week {wk} · The games",
            f"Closest: {close['winner']['team']} by {_n(close['margin'])}" if not close["tie"] else "A tie this week",
            f"{len(games)} games, closest first.", rows,
            title=f"Week {wk} games: {close['winner']['team']} won the closest by {_n(close['margin'])}")

    ap = d.get("allplay_week") or []
    if ap:
        rows = [("", a["team"], f"{a['wins']}-{a['losses']}", bool(a.get("mine"))) for a in ap]
        unlucky = (d.get("unlucky") or [None])[0]
        lucky = (d.get("lucky") or [None])[0]
        if unlucky:
            head, desc = f"Hard luck: {unlucky['team']}", f"{unlucky['team']} scored {_n(unlucky['score'])} and still lost."
        elif lucky:
            head, desc = f"Got away with one: {lucky['team']}", f"{lucky['team']} won with {_n(lucky['score'])}."
        else:
            head, desc = f"{ap[0]['team']} would have beaten everyone", "Each team's record against every team this week."
        add("Luck", f"Week {wk} · Luck: record against everyone", head, desc, rows,
            title=f"Week {wk} luck: {desc[:-1]}")

    power = d.get("power") or []
    if power:
        rows = [(str(p["rank"]), p["team"], str(p["score"]) if "score" in p else p["record"], bool(p.get("mine")))
                for p in power]
        top = power[0]
        add("Power rankings", f"Week {wk} · Power rankings", f"{top['team']} is No. 1",
            "Who's playing best right now, scored out of 100.", rows,
            title=f"Week {wk} power rankings: {top['team']} is No. 1")

    picks = d.get("pickups") or []
    if picks:
        rows = [("", f"{p['player']} ({p['position']}), {p['team']}", _n(p["score"]), False) for p in picks]
        best = picks[0]
        add("Pickups that paid off", f"Week {wk} · Pickups that paid off",
            f"{best['player']} put up {_n(best['score'])}", f"Picked up by {best['team']} in Week {best['added_week']}.",
            rows, title=f"Week {wk} pickups: {best['player']}, {_n(best['score'])} for {best['team']}")
    return out


# --- pictures -------------------------------------------------------------------------

def _font(names: list[str], size: int):
    from PIL import ImageFont
    for name in names:
        for folder in (FONT_DIR, Path("/usr/share/fonts/truetype/dejavu"),
                       Path("/usr/share/fonts/truetype/liberation")):
            p = folder / name
            if p.exists():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


COND = ["BarlowCondensed-Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
SEMI = ["Barlow-SemiBold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"]
BODY = ["Barlow-Regular.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"]


def _fit(draw, text: str, names: list[str], size: int, width: int, low: int = 24):
    """The biggest font, up to `size`, that fits `text` in `width`."""
    while size > low:
        f = _font(names, size)
        if draw.textlength(text, font=f) <= width:
            return f
        size -= 4
    return _font(names, low)


def _clip(draw, text: str, font, width: int) -> str:
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _canvas(accent):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), NIGHT)
    draw = ImageDraw.Draw(img)
    for y in range(H):  # turf glow from the top
        t = max(0.0, 1 - y / H)
        draw.line([(0, y), (W, y)], fill=tuple(int(NIGHT[i] + (TURF[i] - NIGHT[i]) * t) for i in range(3)))
    for x in range(0, W, 100):  # faint yard lines
        draw.line([(x, 0), (x, H)], fill=YARD, width=2)
    draw.rectangle([0, 0, W, 14], fill=HOT)
    draw.rectangle([0, 14, 16, H], fill=accent)
    return img, draw


def _footer(draw, league_name: str, season: str, week: int) -> None:
    x, inner = 70, W - 140
    foot = _font(SEMI, 28)
    draw.line([(x, H - 84), (W - 70, H - 84)], fill=RULE, width=2)
    left = _clip(draw, f"{league_name} · {season} · Week {week}", foot, inner - 330)
    draw.text((x, H - 66), left, font=foot, fill=MUTE)
    mark = _font(COND, 36)
    word = "FANTASY RECAPS"
    draw.text((W - 70 - draw.textlength(word, font=mark), H - 70), word, font=mark, fill=CHALK)
    draw.rectangle([W - 70 - draw.textlength(word, font=mark), H - 26, W - 70, H - 22], fill=HOT)


def _png(img) -> bytes:
    from io import BytesIO
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def section_picture(c: dict, league_name: str, season: str, week: int) -> bytes:
    """A section's card: its moment for league history, else a heading over a short table."""
    if c.get("moment"):
        return picture(c["moment"], league_name, season, week)
    img, draw = _canvas(HOT)
    x, right, inner = 70, W - 70, W - 140
    kick = _fit(draw, c["kicker"].upper(), SEMI, 34, inner)
    draw.text((x, 46), c["kicker"].upper(), font=kick, fill=HOT)
    head = _fit(draw, c["head"], COND, 66, inner, low=40)
    draw.text((x, 88), c["head"], font=head, fill=CHALK)
    top, bottom = 88 + head.size + 22, H - 100
    rows = c["rows"]
    # A long list without a cut line goes in two columns so it stays readable in a chat preview.
    cols = 2 if len(rows) > 6 and c.get("cut") is None else 1
    per = -(-len(rows) // cols)
    step = min(58, (bottom - top) / max(per, 1))
    if step < 34:  # too many to read: keep the ones that fit
        per, step = int((bottom - top) // 34), 34
        rows = rows[: per * cols]
    size = int(step * 0.62)
    name_f, val_f = _font(SEMI, size), _font(COND, size + 6)
    gap = 60
    col_w = (right - x - gap * (cols - 1)) / cols
    for i, (mark, name, val, mine) in enumerate(rows):
        col, row = divmod(i, per)
        left = x + col * (col_w + gap)
        end = left + col_w
        y = top + row * step
        if c.get("cut") is not None and i == c["cut"]:
            for dx in range(int(left), int(end), 24):
                draw.line([(dx, y - 4), (min(dx + 12, end), y - 4)], fill=HOT, width=3)
        cx = left
        if mark:
            draw.text((cx, y), mark, font=val_f, fill=HOT)
            cx += draw.textlength("10", font=val_f) + 18
        vw = draw.textlength(val, font=val_f)
        draw.text((end - vw, y - 3), val, font=val_f, fill=CHALK)
        draw.text((cx, y + 2), _clip(draw, name, name_f, end - vw - 24 - cx), font=name_f,
                  fill=HOT if mine else CHALK)
    _footer(draw, league_name, season, week)
    return _png(img)


def picture(m: dict, league_name: str, season: str, week: int) -> bytes:
    """The moment as a 1200x630 PNG in the scoreboard look."""
    accent = {"win": WIN, "loss": LOSS}.get(m["tone"], HOT)
    img, draw = _canvas(accent)

    x, inner = 70, W - 140
    kick = _fit(draw, m["kicker"].upper(), SEMI, 40, inner)
    draw.text((x, 62), m["kicker"].upper(), font=kick, fill=HOT)
    big = _fit(draw, m["big"], COND, 210, inner, low=80)
    draw.text((x - 6, 110), m["big"], font=big, fill=CHALK)
    name_font = _fit(draw, m["name"], COND, 76, inner, low=40)
    name_y = 110 + big.size + 24
    draw.text((x, name_y), m["name"], font=name_font, fill=accent if m["tone"] != "hot" else CHALK)
    y = name_y + name_font.size + 22
    body = _font(BODY, 34)
    for line in m["lines"][:2]:
        draw.text((x, y), _clip(draw, line, body, inner), font=body, fill=MUTE)
        y += 46

    _footer(draw, league_name, season, week)
    return _png(img)


# --- the small page each link opens -------------------------------------------------------

# Link-preview fetchers (iMessage sends facebookexternalhit/Twitterbot, plus Slack, WhatsApp,
# Discord, Telegram and the rest) stay on this page and read its tags; people go straight on.
_BOTS = ("bot|crawl|spider|preview|facebookexternalhit|facebot|twitterbot|slack|whatsapp|discord|"
         "telegram|skype|linkedin|pinterest|embedly|vkshare|snapchat")


def share_page(m: dict, league_name: str, slug: str, week: int, base: str | None) -> str:
    root = (base or "").rstrip("/")
    img = f"{root}/{slug}/share/{m['id']}.png"
    url = f"{root}/{slug}/share/{m['id']}"
    week_href = f"/{slug}/week-{week:02d}#{m.get('anchor') or m['id']}"
    desc = m.get("desc") or " · ".join([m["kicker"]] + m["lines"][:1])
    e = escape
    go = (f"<script>if(!/{_BOTS}/i.test(navigator.userAgent))"
          f"location.replace({e(repr(week_href), quote=False)})</script>")
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex,nofollow">'
        f'<title>{e(m["title"])}</title>'
        f'<meta property="og:title" content="{e(m["title"])}">'
        f'<meta property="og:description" content="{e(desc)}">'
        f'<meta property="og:image" content="{e(img)}">'
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">'
        f'<meta property="og:image:alt" content="{e(m["title"])}">'
        f'<meta property="og:url" content="{e(url)}"><meta property="og:type" content="website">'
        f'<meta property="og:site_name" content="{e(league_name)} · Fantasy Recaps">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:image" content="{e(img)}">{go}</head>'
        '<body style="margin:0;background:#08301c;font:16px Helvetica,Arial,sans-serif;color:#f3f6f2">'
        '<div style="max-width:720px;margin:0 auto;padding:16px">'
        f'<img src="/{e(slug)}/share/{e(m["id"])}.png" alt="{e(m["title"])}" '
        'style="width:100%;height:auto;border-radius:12px;display:block">'
        f'<a href="{e(week_href)}" style="display:block;margin:16px 0;padding:14px;border-radius:10px;'
        'background:#ff6a13;color:#08301c;font-weight:700;text-align:center;text-decoration:none">'
        f'See the full week {week} recap</a></div></body></html>')


def publish_cards(d: dict, league_name: str, slug: str, site_dir: Path, base: str | None,
                  colors: dict[str, str] | None = None) -> list[dict]:
    """Writes each section's picture and page under site/<slug>/share/. Returns the cards
    that got a picture, so the page only offers Share where there is one to send."""
    try:
        import PIL  # noqa: F401
    except ImportError:
        print("share cards skipped: Pillow isn't installed")
        return []
    from .theme import recolor
    set_colors(colors)
    folder = site_dir / slug / "share"
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for m in sections(d, league_name):
        (folder / f"{m['id']}.png").write_bytes(section_picture(m, league_name, str(d["season"]), d["week"]))
        (folder / f"{m['id']}.html").write_text(recolor(share_page(m, league_name, slug, d["week"], base), colors))
        made.append(m)
    set_colors(None)
    return made
