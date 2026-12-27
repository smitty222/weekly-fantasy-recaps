import datetime as dt
import json
import re
import os
import unittest
from pathlib import Path
from unittest import mock

from recap.config import LEAGUES_DIR, load_league, load_leagues
from recap.dashboard import best_lineup, build_dashboard
from recap.publish import page_url, publish
from recap.render import render_html
from recap.storylines import build_facts, normalize_sleeper
from recap.writer import plain_recap, unknown_numbers, write_recap

FIXTURE = Path(__file__).parent / "fixtures" / "sample_week.json"
SLEEPER_FIXTURE = Path(__file__).parent / "fixtures" / "sleeper_week.json"
SEASON_FIXTURE = Path(__file__).parent / "fixtures" / "sleeper_season.json"


def facts():
    return build_facts(json.loads(FIXTURE.read_text()), 14)


class StorylineTests(unittest.TestCase):
    def test_matchups_and_margins(self):
        f = facts()
        self.assertEqual(f["closest_game"]["winner"], "Gridiron Grandpas")
        self.assertEqual(f["closest_game"]["margin"], 0.5)
        self.assertEqual(f["biggest_blowout"]["winner"], "Waiver Wire Wizards")
        self.assertEqual(f["biggest_blowout"]["margin"], 68.8)

    def test_single_player_object_is_handled(self):
        self.assertEqual(facts()["low_score"]["team"], "Bench Warmers")

    def test_bench_blunder(self):
        b = facts()["worst_bench_call"]
        self.assertEqual(b["benched"], "Sam Speedy")
        self.assertEqual(b["started"], "Butter Hands")
        self.assertEqual(b["points_left"], 15.6)

    def test_standings_order(self):
        order = [s["team"] for s in facts()["standings"]]
        self.assertEqual(order[0], "Gridiron Grandpas")
        self.assertEqual(order[1], "Waiver Wire Wizards")


class SleeperTests(unittest.TestCase):
    def setUp(self):
        self.f = build_facts(json.loads(SLEEPER_FIXTURE.read_text()), 13)

    def test_team_names_and_scores(self):
        self.assertEqual(self.f["league"], "The Sample League")
        self.assertEqual(self.f["closest_game"]["winner"], "Commish Chaos")
        self.assertEqual(self.f["closest_game"]["loser"], "bigmike")
        self.assertEqual(self.f["closest_game"]["margin"], 1.46)

    def test_custom_points_and_ownerless_team(self):
        blowout = self.f["biggest_blowout"]
        self.assertEqual((blowout["winner"], blowout["winner_score"]), ("Fourth and Long", 142.5))
        self.assertEqual(blowout["loser"], "Team 4")

    def test_bye_week_team_is_left_out(self):
        self.assertEqual(len(self.f["matchups"]), 2)

    def test_players_bench_and_standings(self):
        self.assertEqual(self.f["top_players"][0]["player"], "Wide Out")
        raw = json.loads(SLEEPER_FIXTURE.read_text())
        defense = normalize_sleeper(raw)["games"][0][1]["starters"][1]
        self.assertEqual((defense["player"], defense["position"]), ("Jacksonville Jaguars", "DEF"))
        b = self.f["worst_bench_call"]
        self.assertEqual((b["benched"], b["started"], b["points_left"]),
                         ("Fast Runner", "Slow Runner", 14.3))
        self.assertEqual([s["team"] for s in self.f["standings"]][:2], ["bigmike", "Commish Chaos"])
        self.assertEqual(self.f["standings"][1]["points_for"], 1580.42)


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.season = json.loads(SEASON_FIXTURE.read_text())
        self.d = build_dashboard(self.season, 3, highlight="Bravo")

    def test_best_lineup_fills_flex_last(self):
        pts = {"qb": 10, "rb1": 20, "rb2": 15, "wr1": 5, "te": 12}
        pos = {"qb": {"QB"}, "rb1": {"RB"}, "rb2": {"RB"}, "wr1": {"WR"}, "te": {"TE"}}
        total = best_lineup(pts, list(pts), ["QB", "RB", "WR", "FLEX", "BN"], lambda p: pos[p])
        self.assertEqual(total, 50.0)

    def test_standings_from_weekly_results(self):
        s = self.d["standings"]
        self.assertEqual([x["team"] for x in s[:2]], ["Delta", "Bravo"])
        self.assertEqual((s[1]["record"], s[1]["streak"], s[1]["mine"]), ("2-1", "W2", True))
        self.assertFalse(any(x["clinched"] or x["eliminated"] for x in s))

    def test_best_lineup_would_have_flipped_the_closest_game(self):
        g = self.d["games"][0]
        self.assertEqual((g["winner"]["team"], g["loser"]["team"], g["margin"]), ("Delta", "Alpha", 4.39))
        self.assertTrue(g["best_lineup_flips"])
        self.assertEqual(g["loser"]["best"], 76.41)

    def test_records_and_pickups(self):
        high = next(r for r in self.d["records"] if r["label"] == "Highest score")
        self.assertTrue(high["new"])
        self.assertEqual((high["value"], high["old"]["value"]), (79.34, 70.06))
        low = next(r for r in self.d["records"] if r["label"] == "Lowest score")
        self.assertFalse(low["new"])
        self.assertEqual(self.d["pickups"][0]["player"], "Waiver Hero")
        self.assertEqual(self.d["pickups"][0]["score"], 28.45)

    def test_earlier_week_shows_the_league_as_it_stood(self):
        d1 = build_dashboard(self.season, 1)
        self.assertEqual([x["record"] for x in d1["standings"]], ["1-0", "1-0", "0-1", "0-1"])

    def test_email_html(self):
        html = render_html(self.d, "The Sample League", built="Dec 15, 2026")
        self.assertIn("Week 3", html)
        self.assertIn("Alpha's best lineup scored 76.41", html)
        self.assertIn(">YOU<", html)
        self.assertIn("Powered by", html)
        self.assertIn("Fantasy Recaps", html)
        self.assertNotIn("<script", html)
        self.assertLess(len(html), 100_000)  # Gmail cuts emails over about 102 KB

    def test_run_writes_the_dashboard(self):
        import tempfile
        from recap import publish as publish_mod
        from recap.__main__ import main
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(publish_mod, "SITE_DIR", Path(tmp)), \
                mock.patch.dict(os.environ, {}, clear=True):
            code = main(["--league", "the-league", "--fixture", str(SEASON_FIXTURE),
                         "--week", "3", "--no-email"])
            page = (Path(tmp) / "the-league" / "week-03.html").read_text()
            shared = sorted(f.name for f in (Path(tmp) / "the-league" / "share").iterdir())
        self.assertEqual(code, 0)
        for sec in ("playoff-race", "the-games", "luck", "power-rankings"):
            self.assertIn(f"week-03-{sec}.png", shared)
            self.assertIn(f"week-03-{sec}.html", shared)
            self.assertIn(f'data-card="week-03-{sec}"', page)
        out = Path(__file__).resolve().parent.parent / "out" / "the-league" / "week-03.html"
        self.assertIn("record watch", out.read_text().lower())
        self.assertIn("record watch", page.lower())
        self.assertNotIn("View on the web", out.read_text())  # no RECAP_WEB_BASE, no link

    def test_published_week_is_skipped_by_a_late_scheduled_run(self):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from recap import publish as publish_mod
        from recap.__main__ import main
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(publish_mod, "SITE_DIR", Path(tmp)), \
                mock.patch.dict(os.environ, {}, clear=True):
            (Path(tmp) / "the-league").mkdir()
            (Path(tmp) / "the-league" / "week-03.html").write_text("already live")
            log = io.StringIO()
            with redirect_stdout(log), mock.patch("recap.__main__.write_recap") as write:
                code = main(["--league", "the-league", "--fixture", str(SEASON_FIXTURE),
                             "--week", "3", "--queue-email", "--skip-published"])
            page = (Path(tmp) / "the-league" / "week-03.html").read_text()
        self.assertEqual(code, 0)
        write.assert_not_called()
        self.assertEqual(page, "already live")
        self.assertIn("already published", log.getvalue())


class WriterTests(unittest.TestCase):
    def test_fact_check_catches_made_up_scores(self):
        f = facts()
        self.assertEqual(unknown_numbers("Grandpas won 118.4 to 117.9.", f), [])
        self.assertEqual(unknown_numbers("Taco Corp scored 121.3.", f), ["121.3"])

    def test_plain_recap_without_api_key(self):
        league = load_leagues()[0]
        with mock.patch.dict(os.environ, {}, clear=True):
            result = write_recap(league, facts())
        self.assertEqual(result["source"], "plain")
        self.assertIn("Gridiron Grandpas beat Taco Corp, 118.4 to 117.9.", result["text"])
        self.assertEqual(unknown_numbers(result["text"], facts()), [])


class ConfigTests(unittest.TestCase):
    def test_week_math(self):
        league = load_league(LEAGUES_DIR / "drafting-under-the-influence.toml")
        self.assertIsNone(league.week_for(dt.date(2026, 9, 14)))
        self.assertEqual(league.week_for(dt.date(2026, 9, 15)), 1)
        self.assertEqual(league.week_for(dt.date(2026, 12, 15)), 14)
        self.assertEqual(league.week_for(dt.date(2026, 12, 22)), 15)
        self.assertIsNone(league.week_for(dt.date(2027, 1, 12)))


class ClaudePathTests(unittest.TestCase):
    def _response(self, text):
        block = mock.Mock(type="text", text=text)
        return mock.Mock(stop_reason="end_turn", content=[block])

    def test_retries_once_when_numbers_are_wrong(self):
        league = load_leagues()[0]
        fake = mock.Mock()
        fake.beta.messages.create.side_effect = [
            self._response("Taco Corp scored 121.3. The DUTI Recap Desk"),
            self._response("Grandpas edged Taco Corp 118.4 to 117.9. The DUTI Recap Desk"),
        ]
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}), \
                mock.patch("anthropic.Anthropic", return_value=fake):
            result = write_recap(league, facts())
        self.assertEqual(result["source"], "claude")
        self.assertEqual(fake.beta.messages.create.call_count, 2)
        second_prompt = fake.beta.messages.create.call_args.kwargs["messages"][0]["content"]
        self.assertIn("121.3", second_prompt)

    def test_flags_recap_that_stays_wrong(self):
        league = load_leagues()[0]
        fake = mock.Mock()
        fake.beta.messages.create.return_value = self._response("Taco Corp scored 121.3.")
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test"}), \
                mock.patch("anthropic.Anthropic", return_value=fake):
            result = write_recap(league, facts())
        self.assertEqual(result["source"], "claude-unchecked")
        self.assertIn("121.3", result["warnings"][0])


class WebPageTests(unittest.TestCase):
    def setUp(self):
        self.d = build_dashboard(json.loads(SEASON_FIXTURE.read_text()), 3, highlight="Bravo")
        self.league = load_league(LEAGUES_DIR / "the-league.toml")

    def test_email_links_to_the_page_and_page_has_no_link_back_to_itself(self):
        url = page_url(self.league, 3, base="https://recaps.example.app/")
        self.assertEqual(url, "https://recaps.example.app/the-league/week-03")
        email = render_html(self.d, "The League", web_url=url)
        self.assertIn("View on the web", email)
        self.assertIn(url, email)
        page = render_html(self.d, "The League", web=True, index_href="/the-league/")
        self.assertNotIn("View on the web", page)
        self.assertIn("noindex", page)
        self.assertIn("All weeks", page)
        self.assertNotIn("noindex", email)
        self.assertNotIn("View on the web", render_html(self.d, "The League"))

    def test_web_extras_stay_out_of_the_email(self):
        from recap.share import sections
        cards = sections(self.d)
        email = render_html(self.d, "The League", web_url="https://x.example/w")
        for bit in ("<script", "fr-share", "data-team", "data-card", "fr-trend", "Follow",
                    "class=", "@media"):
            self.assertNotIn(bit, email)
        page = render_html(self.d, "The League", web=True, index_href="/the-league/", cards=cards)
        self.assertIn("<script>", page)
        self.assertIn('data-share-root="/the-league/share/"', page)
        self.assertNotIn("Send it to the group chat", page)
        self.assertIn('class="fr-trend" hidden', page)
        self.assertIn('data-sort="pf"', page)
        self.assertIn('<option value="Bravo" selected>', page)
        # Phone fit: the layout stacks on small screens.
        self.assertIn('class="fr-main"', page)
        self.assertIn("@media (max-width:540px)", page)
        self.assertEqual(page.count('class="fr-tile"'), 3)
        # Share buttons are a small icon only, with the words kept for screen readers.
        self.assertNotIn("Share</button>", page)
        self.assertIn('title="Share"', page)
        # "This week" hides the record book and all-time sections; ?view=week opens on it.
        self.assertIn('data-view="week"', page)
        self.assertIn("searchParams.set('view','week')", page)
        self.assertIn('<tr class="fr-hist"><td id="s-record-watch"', page)
        self.assertNotIn('class="fr-hist"><td id="s-the-games"', page)
        self.assertNotIn("fr-hist", email)
        # One Share button per main section, each on the section it opens at.
        self.assertEqual(page.count('class="fr-share'), len(cards))
        for m in cards:
            self.assertIn(f'id="{m["anchor"]}"', page)
            self.assertIn(f'data-card="{m["id"]}"', page)
        self.assertIn(f'id="s-luck" data-jump="Luck" style="padding:26px 20px 6px"><button type="button" '
                      f'class="fr-share" data-card="week-03-luck"', page)
        # Share sends the link, never the picture file.
        self.assertNotIn("files:[f]", page)
        self.assertIn("navigator.share({title:title,url:url})", page)
        # Rendering the page leaves no web state behind for the next email.
        self.assertEqual(email, render_html(self.d, "The League", web_url="https://x.example/w"))

    def test_share_cards_have_a_picture_and_a_link_preview(self):
        import tempfile
        from recap.share import publish_cards, sections
        cards = sections(self.d)
        self.assertEqual([m["anchor"] for m in cards],
                         ["s-playoff-race", "s-the-games", "s-luck", "s-power-rankings"]
                         + (["s-pickups-that-paid-off"] if self.d["pickups"] else []))
        self.assertTrue(all(m["id"].startswith("week-03-") for m in cards))
        with tempfile.TemporaryDirectory() as tmp:
            made = publish_cards(self.d, "The League", "the-league", Path(tmp), "https://recaps.example.app/")
            folder = Path(tmp) / "the-league" / "share"
            pngs = {m["id"]: (folder / f"{m['id']}.png").read_bytes() for m in made}
            html = (folder / "week-03-luck.html").read_text()
        self.assertEqual(len(made), len(cards))
        for png in pngs.values():
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(int.from_bytes(png[16:20], "big"), 1200)
            self.assertEqual(int.from_bytes(png[20:24], "big"), 630)
        self.assertIn('property="og:image" content="https://recaps.example.app/the-league/share/week-03-luck.png"', html)
        self.assertIn("summary_large_image", html)
        # People go straight to the section; link-preview fetchers stay to read the tags.
        self.assertIn('href="/the-league/week-03#s-luck"', html)
        self.assertIn("location.replace('/the-league/week-03#s-luck')", html)
        self.assertIn("facebookexternalhit", html)
        self.assertNotIn('http-equiv="refresh"', html)

    def test_publish_writes_page_and_list_of_weeks(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for w in (2, 3):
                publish(self.league, w, f"<html>week {w}</html>", site_dir=Path(tmp))
            folder = Path(tmp) / "the-league"
            self.assertEqual((folder / "week-03.html").read_text(), "<html>week 3</html>")
            index = (folder / "index.html").read_text()
            self.assertIn('href="/the-league/week-03"', index)
            self.assertLess(index.index("week-03"), index.index("week-02"))

    def test_queued_email_waits_for_send_step(self):
        import tempfile
        from recap import deliver
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(deliver, "QUEUE_DIR", Path(tmp)):
            status = deliver.queue_email(self.league, 3, {"text": "t", "warnings": []}, "<p>x</p>",
                                         "https://recaps.example.app/the-league/week-03")
            self.assertIn("queued", status)
            item = json.loads((Path(tmp) / "the-league-week-03.json").read_text())
            self.assertEqual(item["web_url"], "https://recaps.example.app/the-league/week-03")


if __name__ == "__main__":
    unittest.main()


class HistoryTests(unittest.TestCase):
    """A league with one earlier season: the current fixture copied back to 2025."""

    def _past(self, high=None, scale=1.0):
        import copy
        season = json.loads(SEASON_FIXTURE.read_text())
        past = copy.deepcopy(season)
        past["league"]["season"] = "2025"
        for ms in past["weeks"].values():
            for m in ms:
                m["points"] = round(m["points"] * scale, 2)
        if high is not None:
            past["weeks"]["2"][0]["points"] = high
        past["winners_bracket"] = [{"r": 2, "m": 3, "t1": 2, "t2": 4, "w": 2, "l": 4, "p": 1}]
        for k in ("next_week", "transactions", "players", "platform"):
            past.pop(k, None)
        season["history"] = [past]
        return season

    def test_new_all_time_high_and_its_place_in_the_email(self):
        season = self._past()
        d = build_dashboard(season, 3, highlight="Bravo")
        h = d["history"]
        self.assertEqual((h["seasons"], h["first_season"]), (2, "2025"))
        high = next(r for r in h["records"] if r["key"] == "high")
        # Same scores both years: this week's 79.34 ties 2025's, it doesn't break it.
        self.assertFalse(high["new"])
        self.assertTrue(high["tied"])
        html = render_html(d, "The Sample League")
        self.assertIn("A league record was matched", html)
        self.assertIn("League record book", html)
        self.assertIn("All-time standings", html)
        self.assertLess(len(html), 100_000)

    def test_older_record_stands_and_this_week_ranks(self):
        d = build_dashboard(self._past(high=99.0), 3)
        h = d["history"]
        high = next(r for r in h["records"] if r["key"] == "high")
        self.assertEqual((high["value"], high["season"], high["week"], high["new"]), (99.0, "2025", 2, False))
        mark = next(m for m in h["marks"] if m["key"] == "high")
        self.assertEqual((mark["rank"], mark["value"], mark["short_by"]), (2, 79.34, 19.66))

    def test_breaking_the_record_shows_the_old_one(self):
        d = build_dashboard(self._past(scale=0.5), 3)
        h = d["history"]
        high = next(r for r in h["new"] if r["key"] == "high")
        self.assertEqual(high["value"], 79.34)
        self.assertEqual((high["old"]["value"], high["old"]["season"]), (70.06, "2026"))
        self.assertIn("New league record", render_html(d, "The Sample League"))

    def test_series_titles_and_career(self):
        d = build_dashboard(self._past(), 3, highlight="Bravo")
        self.assertTrue(any(g["series"] and g["series"].get("all_time") for g in d["games"]))
        bravo = next(c for c in d["history"]["career"] if c["team"] == "Bravo")
        self.assertEqual((bravo["seasons"], bravo["titles"], bravo["mine"]), (2, 1, True))
        self.assertEqual(d["history"]["champions"], [{"season": "2025", "team": "Bravo"}])

    def test_no_earlier_seasons_leaves_the_email_as_it_was(self):
        d = build_dashboard(json.loads(SEASON_FIXTURE.read_text()), 3)
        self.assertIsNone(d["history"])
        html = render_html(d, "The Sample League")
        self.assertIn("Record watch", html)
        self.assertNotIn("League record book", html)


class ArchiveTests(unittest.TestCase):
    """A league whose earlier seasons are in data/<league>/ instead of on Sleeper."""

    SEASONS = """season,finish,seat,team,manager,current_manager,w,l,t,pf,pa
2024,1,b,Old Bravo,Bea,yes,9,3,0,1500.50,1300.00
2024,2,a,Alpha,Al,yes,8,4,0,1400.00,1350.00
2024,3,c,Charlie,Cy,no,3,9,0,1100.00,1450.00
2024,4,d,Delta,Di,yes,4,8,0,1200.00,1400.00
2025,1,a,Alpha,Al,yes,10,2,0,1600.00,1250.00
2025,2,b,Old Bravo,Bea,yes,7,5,0,1450.00,1350.00
2025,3,d,Delta,Di,yes,5,7,0,1250.00,1350.00
2025,4,c,Charlie,Cy,no,2,10,0,1050.00,1500.00
"""
    LEAGUE = {
        "first_season": 2024, "ppr_from": 2024, "notes": ["Sample note."],
        "seats": {
            "a": {"manager": "Al", "match": ["Alpha"], "best_week": 82.0, "worst_week": 30.0},
            "b": {"manager": "Bea", "best_week": 75.0, "worst_week": 35.0},
            "c": {"manager": "Cy", "match": ["Charlie"], "best_week": 70.0, "worst_week": 31.0},
            "d": {"manager": "Di", "match": ["Delta"], "best_week": 66.0, "worst_week": 33.0},
        },
    }

    def setUp(self):
        import tempfile
        from recap.archive import load_archive
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name) / "sample"
        folder.mkdir()
        (folder / "seasons.csv").write_text(self.SEASONS)
        league = json.loads(json.dumps(self.LEAGUE))
        league["seats"]["b"]["match"] = ["Bravo"]
        (folder / "league.json").write_text(json.dumps(league))
        self.archive = load_archive("sample", Path(self.tmp.name))
        season = json.loads(SEASON_FIXTURE.read_text())
        season["archive"] = self.archive
        self.d = build_dashboard(season, 3, highlight="Bravo")
        self.h = self.d["history"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_and_match(self):
        from recap.archive import load_archive, match_seats
        self.assertEqual((self.archive["first_season"], self.archive["last_season"]), (2024, 2025))
        self.assertEqual(len(self.archive["seasons"]), 8)
        self.assertEqual(match_seats(self.archive, {1: "Bravo", 2: "The Charlie", 3: "Nobody"}),
                         {1: "b", 2: "c"})
        self.assertIsNone(load_archive("missing", Path(self.tmp.name)))

    def test_old_high_stands_and_a_close_call_is_marked(self):
        high = next(r for r in self.h["records"] if r["key"] == "high")
        self.assertEqual((high["value"], high["new"]), (82.0, False))
        mark = next(m for m in self.h["marks"] if m["key"] == "high")
        self.assertEqual((mark["value"], mark["record"]), (79.34, 82.0))
        self.assertIsNone(mark["rank"])
        self.assertEqual(self.h["first_season"], "2024")

    def test_power_rankings_explain_the_score(self):
        email = render_html(self.d, "The Sample League")
        self.assertIn("How the score works", email)
        self.assertIn("is their actual win-loss record", email)
        top = self.d["power"][0]
        self.assertTrue(0 <= top["score"] <= 100)
        self.assertIn(f'Outscored {top["season_pct"]}% of teams this season', email)
        self.assertNotIn("class=", email)

    def test_power_note_names_the_biggest_gaps(self):
        from recap.render import _power_note
        power = [{"rank": 1, "team": "Up", "seed": 4}, {"rank": 2, "team": "Even", "seed": 2},
                 {"rank": 3, "team": "Same", "seed": 3}, {"rank": 4, "team": "Down", "seed": 1}]
        note = _power_note(power)
        self.assertIn("Up is 4th in the standings but 1st here", note)
        self.assertIn("Down is 1st in the standings but 4th here", note)
        self.assertEqual(_power_note([{"rank": 1, "team": "A", "seed": 1}]), "")

    def test_this_week_view_hides_league_history(self):
        page = render_html(self.d, "The Sample League", web=True, index_href="/x/")
        hidden = re.findall(r'<tr class="fr-hist"><td id="([^"]+)"', page)
        self.assertIn("s-all-time-standings", hidden)
        self.assertIn("s-league-record-book", hidden)
        for kept in ("s-the-games", "s-luck", "s-power-rankings"):
            self.assertNotIn(kept, hidden)

    def test_team_history_best_week(self):
        best = [f for f in self.h["franchise"] if f["kind"] == "best"]
        self.assertEqual([(f["team"], f["value"], f["old"], f["old_when"]) for f in best],
                         [("Bravo", 79.34, 75.0, "before 2026")])
        self.assertIn("Best week in team history", render_html(self.d, "The Sample League"))
        from recap.share import moments
        card = next(m for m in moments(self.d) if m["key"] == "franchise:best:Bravo")
        self.assertEqual((card["kicker"], card["big"], card["name"]),
                         ("Best week in team history", "79.34", "Bravo"))
        self.assertEqual(card["lines"], ["Their best before: 75.00, before 2026"])
        page = render_html(self.d, "The Sample League", web=True, cards=moments(self.d))
        self.assertIn(f'id="{card["id"]}"', page)

    def test_history_card_leads_with_team_history_over_a_season_pace(self):
        from recap.share import sections
        cards = sections(self.d)
        hist = next(m for m in cards if m["anchor"] == "s-history")
        self.assertEqual(hist["moment"]["key"], "franchise:best:Bravo")
        self.assertEqual(hist["title"], "Best week in team history: Bravo, 79.34")

        page = render_html(self.d, "The Sample League", web=True, cards=cards)
        self.assertIn('<td class="fr-hb" style="padding:14px 16px 6px"><button type="button" '
                      'class="fr-share fr-dark" data-card="week-03-history"', page)

    def test_season_records_and_chase(self):
        recs = {r["label"]: r for r in self.h["season_records"]}
        most = recs["Most points in a season (since 2024)"]
        self.assertEqual((most["value"], most["who"]), (1600.0, "Alpha (Al), 2025"))
        self.assertFalse(most["new"])
        self.assertEqual(recs["Most wins in a season"]["value"], 10)
        self.assertEqual(recs["Fewest wins in a season"]["value"], 2)

    def test_careers_count_only_the_managers_own_seasons(self):
        career = {c["team"]: c for c in self.h["career"]}
        self.assertEqual((career["Bravo"]["seasons"], career["Bravo"]["titles"]), (3, 1))
        self.assertEqual(career["Charlie"]["seasons"], 1)  # Cy's seat had another manager before
        self.assertEqual([c["season"] for c in self.h["champions"]], ["2024", "2025"])

    def test_no_all_time_series_without_earlier_sleeper_games(self):
        self.assertTrue(all(not (g["series"] or {}).get("all_time") for g in self.d["games"]))
        html = render_html(self.d, "The Sample League")
        self.assertIn("League record book", html)
        self.assertIn("Sample note.", html)
        self.assertLess(len(html), 100_000)

    def test_on_pace_to_tie_and_a_finished_tie(self):
        from recap.history import _season_records
        arch = {"seasons": [{"team": "Old", "manager": "Al", "season": 2025, "w": 11, "l": 3, "t": 0,
                             "pf": 1500.0}], "ppr_from": 0}
        running = {(2026, "x"): {"w": 10, "pf": 1300.0, "games": 13}}
        most = next(r for r in _season_records(arch, running, {"x": "X"}, 2026, 13, 14)
                    if r["label"] == "Most wins in a season")
        self.assertTrue(most["chase"]["tie_pace"])
        self.assertFalse(most["chase"]["on_pace"])
        done = {(2026, "x"): {"w": 11, "pf": 1400.0, "games": 14}}
        most = next(r for r in _season_records(arch, done, {"x": "X"}, 2026, 14, 14)
                    if r["label"] == "Most wins in a season")
        self.assertEqual((most["tied"], most["new"]), (True, False))
