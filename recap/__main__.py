"""Command line: python -m recap [--league SLUG] [--week N] [--fixture PATH]"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

from .config import load_leagues
from .dashboard import build_dashboard
from .deliver import email_preview, queue_email, save, save_html
from .mfl import MFLClient, MFLStopped
from . import publish as publish_mod
from .publish import index_path, page_url, publish, web_base
from .render import render_html
from .share import publish_cards
from .theme import recolor
from .sleeper import SleeperClient, find_league_id, week_view
from .storylines import build_facts
from .writer import write_recap


def fetch(league, week: int) -> dict | None:
    """Raw data for one finished week, or None if the league isn't set up yet.
    For Sleeper it's the whole season so far, which the dashboard needs."""
    if league.platform == "sleeper":
        league_id = league.league_id or (
            find_league_id(league.sleeper_username, league.season, league.name)
            if league.sleeper_username else "")
        return (SleeperClient(league_id, league.sleeper_username).fetch_season(week)
                if league_id else None)
    if league.platform == "mfl":
        if not league.league_id:
            return None
        apikey = os.environ.get(league.apikey_secret) if league.apikey_secret else None
        if league.apikey_secret and not apikey:
            return None  # a private league can't be read without its key (pull request runs have none)
        client = MFLClient(league.season, league.league_id, apikey, host=league.mfl_host)
        try:
            return client.fetch_season(week, league.playoff_teams)
        except MFLStopped:
            raise  # MFL asked us to back off: no more requests this run
        except Exception as exc:  # the plain recap still goes out, from requests already made
            print(f"  note: couldn't read the full MFL season, so no dashboard this week ({exc})")
            return client.fetch_week(week)
    raise RuntimeError(f"platform '{league.platform}' isn't supported yet")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Write weekly fantasy recaps.")
    ap.add_argument("--league", help="only this league (file name without .toml)")
    ap.add_argument("--week", type=int, help="week to recap (default: the week that just ended)")
    ap.add_argument("--fixture", help="read raw league data from a JSON file instead of the API")
    ap.add_argument("--no-email", action="store_true", help="save the recap but don't email it")
    ap.add_argument("--print", action="store_true", help="also print the recap in the log")
    ap.add_argument("--queue-email", action="store_true",
                    help="hold each email until python -m recap.send_queued (after pages go live)")
    ap.add_argument("--skip-published", action="store_true",
                    help="skip a league whose page for the week is already published, so a late "
                         "or backup scheduled run never sends the same recap twice")
    args = ap.parse_args(argv)

    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    failures = 0
    for league in load_leagues(args.league):
        if not league.enabled:
            continue
        week = args.week or league.week_for(today)
        if week is None:
            print(f"{league.slug}: no recap this week (outside the season)")
            continue
        if args.skip_published and (publish_mod.SITE_DIR / league.slug / f"week-{week:02d}.html").exists():
            print(f"{league.slug}: week {week} is already published, so this run skips it")
            continue
        try:
            if args.fixture:
                with open(args.fixture) as fh:
                    raw = json.load(fh)
            else:
                raw = fetch(league, week)
                if raw is None:
                    print(f"{league.slug}: skipped, no league_id in its settings file yet"
                          + (f" or no {league.apikey_secret} secret" if league.apikey_secret else ""))
                    continue
            season = raw if "weeks" in raw else None
            if season is not None:
                from .archive import load_archive
                season["archive"] = load_archive(league.slug)
            facts = build_facts(week_view(raw, week) if season else raw, week)
            if not facts["matchups"]:
                raise RuntimeError(f"no finished matchups found for week {week}")
            result = write_recap(league, facts)
            path = save(league, week, result, facts)
            html = None
            if season:
                dash = build_dashboard(season, week, highlight=league.sleeper_username)
                story = result["text"] if result["source"] == "claude" else None
                built = dt.datetime.now(ZoneInfo("America/New_York")).strftime("%b %-d, %Y")
                web_url = page_url(league, week)
                common = dict(storyline=story, built=built, sign_off=league.style.sign_off)
                notes = [w for w in result["warnings"] if "plain version" not in w]
                html = recolor(render_html(dash, league.name, notes=notes, web_url=web_url, **common),
                               league.colors)
                save_html(league, week, html)
                cards = publish_cards(dash, league.name, league.slug, publish_mod.SITE_DIR, web_base(),
                                      league.colors)
                page = publish(league, week, recolor(render_html(dash, league.name, web=True,
                                                                  index_href=index_path(league),
                                                                  cards=cards, **common), league.colors))
                print(f"{league.slug}: {len(cards)} share cards")
                print(f"{league.slug}: web page {page.parent.name}/{page.name}"
                      + (f" -> {web_url}" if web_url else " (no RECAP_WEB_BASE, so no link in the email)"))
            else:
                web_url = None
            if args.no_email:
                status = "email off"
            elif args.queue_email:
                status = queue_email(league, week, result, html, web_url)
            else:
                status = email_preview(league, week, result, html)
            print(f"{league.slug}: week {week} saved to {path.name} ({result['source']}); {status}")
            for w in result["warnings"]:
                print(f"  note: {w}")
            if args.print:
                print(result["text"])
                if html:
                    print("\nDashboard check:")
                    for st in dash["standings"]:
                        print(f"  {st['seed']}. {st['team']} {st['record']} pf {st['pf']} "
                              f"all-play {st['allplay']} {st['streak']}")
                    for g in dash["games"]:
                        print(f"  {g['winner']['team']} {g['winner']['score']} over "
                              f"{g['loser']['team']} {g['loser']['score']}; best lineups "
                              f"{g['winner']['best']} / {g['loser']['best']}")
                    print("  new records:", [r["label"] for r in dash["records"] if r["new"]])
                    h = dash.get("history")
                    if h:
                        print(f"  league history: {h['seasons']} seasons since {h['first_season']}; "
                              f"champions {[(c['season'], c['team']) for c in h['champions']]}")
                        print(f"  {h['span']}")
                        if h.get("unmatched"):
                            print("  WARNING: teams not matched to the archive:", h["unmatched"])
                        print("  franchise marks:", [(f["team"], f["kind"], f["value"], f["old"]) for f in h["franchise"]])
                        for r in h["season_records"]:
                            print(f"    {r['label']}: {r['value']} {r['who']}; chase {r['chase']}")
                        print("  new all-time records:", [(r["label"], r["value"], r["who"]) for r in h["new"]])
                        print("  tied all-time records:", [(r["label"], r["value"]) for r in h["tied"]])
                        print("  marks:", [(m["words"], m["rank"], m["value"], m["who"], m["short_by"]) for m in h["marks"]])
                        for r in h["records"]:
                            print(f"    {r['label']}: {r['value']} {r['who']} ({r.get('when') or str(r['season']) + ' wk ' + str(r['week'])}, since {r['since']})")
                    else:
                        print("  league history: no earlier seasons on Sleeper and no archive in data/")
                    print("  pickups:", [(p["player"], p["score"]) for p in dash["pickups"]])
        except Exception as exc:
            failures += 1
            print(f"{league.slug}: FAILED: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
