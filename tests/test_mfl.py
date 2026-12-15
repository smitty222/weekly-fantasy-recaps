"""The MFL reader, against made-up data in MFL's export shape (the real league isn't
reachable from tests). Week 2 is a week where every team plays two games."""

import io
import tempfile
import urllib.error
import unittest
from pathlib import Path
from unittest import mock

from recap.dashboard import best_lineup, build_dashboard
from recap.mfl import MFLClient, MFLStopped, lineup_slots
from recap.render import render_html
from recap.share import publish_cards
from recap.sleeper import week_view
from recap.storylines import build_facts

TEAMS = [("0001", "Felons"), ("0002", "Replacements"), ("0003", "Chalk"), ("0004", "Bishops")]
LEAGUE = {"league": {
    "name": "Sample MFL League", "lastRegularSeasonWeek": "14",
    "franchises": {"franchise": [{"id": i, "name": n} for i, n in TEAMS]},
    "starters": {"count": "4", "position": [
        {"name": "QB", "limit": "1"}, {"name": "RB", "limit": "1-2"},
        {"name": "WR", "limit": "1-2"}, {"name": "PK", "limit": "1"}]},
}}
PLAYERS = {f"{t}{k}": (f"Player{k}, {name}", pos)
           for t, name in [("1", "Ann"), ("2", "Bo"), ("3", "Cy"), ("4", "Di")]
           for k, pos in [("1", "QB"), ("2", "RB"), ("3", "WR"), ("4", "PK"), ("5", "RB")]}


def side(fid, base):
    t = fid[-1]
    pts = {f"{t}1": base, f"{t}2": 10.0, f"{t}3": 8.0, f"{t}4": 5.0, f"{t}5": 20.0}
    return {"id": fid, "score": str(base + 23.0), "starters": f"{t}1,{t}2,{t}3,{t}4,",
            "player": [{"id": p, "score": str(s),
                        "status": "starter" if p[-1] != "5" else "nonstarter"} for p, s in pts.items()]}


def results(week):
    base = {"0001": 20 + week, "0002": 15, "0003": 30 - week, "0004": 10 + 2 * week}
    pairs = [("0001", "0002"), ("0003", "0004")]
    if week == 2:
        pairs += [("0001", "0003"), ("0002", "0004")]
    return {"weeklyResults": {"week": str(week), "matchup": [
        {"franchise": [side(a, base[a]), side(b, base[b])]} for a, b in pairs]}}


def fake_export(self, type_, **params):
    if type_ == "league":
        return LEAGUE
    if type_ == "leagueStandings":
        return {"leagueStandings": {"franchise": [
            {"id": i, "h2hw": "1", "h2hl": "1", "h2ht": "0", "pf": "100.5"} for i, _ in TEAMS]}}
    if type_ == "weeklyResults":
        return results(int(params["W"]))
    if type_ == "transactions":
        if params["W"] == "3":
            return {"transactions": {"transaction": [
                {"type": "FREE_AGENT", "franchise": "0001", "transaction": "15,|99,"},
                {"type": "TRADE", "franchise": "0002", "franchise1_gave_up": "21,"}]}}
        return {"transactions": {}}
    if type_ == "schedule":
        return {"schedule": {"weeklySchedule": {"week": params["W"], "matchup": [
            {"franchise": [{"id": "0001"}, {"id": "0004"}]},
            {"franchise": [{"id": "0002"}, {"id": "0003"}]}]}}}
    if type_ == "players":
        ids = params["PLAYERS"].split(",")
        return {"players": {"player": [{"id": i, "name": PLAYERS[i][0], "position": PLAYERS[i][1]}
                                       for i in ids if i in PLAYERS]}}
    raise AssertionError(type_)


class MFLSeasonTests(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(MFLClient, "export", fake_export):
            self.season = MFLClient(2026, "40558", host="www43.example.com").fetch_season(3)

    def test_lineup_rules_become_slots_with_a_flex(self):
        self.assertEqual(lineup_slots(LEAGUE["league"]["starters"]), ["QB", "RB", "WR", "K"])
        rules = {"count": "9", "position": [
            {"name": "QB", "limit": "1"}, {"name": "RB", "limit": "2-3"}, {"name": "WR", "limit": "2-4"},
            {"name": "TE", "limit": "1-2"}, {"name": "PK", "limit": "1"}, {"name": "Def", "limit": "1"}]}
        self.assertEqual(lineup_slots(rules),
                         ["QB", "RB", "RB", "WR", "WR", "TE", "K", "DEF", "RB|WR|TE"])

    def test_flex_slot_takes_any_listed_position(self):
        pos = {"a": {"RB"}, "b": {"TE"}, "c": {"QB"}}
        self.assertEqual(best_lineup({"a": 5, "b": 9, "c": 30}, ["a", "b", "c"],
                                     ["RB", "RB|WR|TE"], lambda p: pos[p]), 14.0)

    def test_season_shape(self):
        s = self.season
        self.assertEqual(s["league"]["settings"]["playoff_week_start"], 15)
        self.assertEqual(sorted(r["roster_id"] for r in s["rosters"]), [1, 2, 3, 4])
        self.assertEqual(len(s["weeks"]["2"]), 8)  # two games each
        self.assertEqual(s["players"]["11"]["full_name"], "Ann Player1")
        self.assertEqual(s["players"]["14"]["position"], "K")
        self.assertEqual(s["transactions"]["3"], [{"type": "free_agent", "status": "complete",
                                                  "adds": {"15": 1}}])
        self.assertEqual(len(s["next_week"]), 4)

    def test_full_page_and_share_cards(self):
        d = build_dashboard(self.season, 3)
        self.assertEqual(len(d["games"]), 2)
        felons = next(s for s in d["standings"] if s["team"] == "Felons")
        self.assertEqual(felons["record"].split("-")[:2], ["3", "1"])  # lost to Chalk in week 2
        # all-play counts each team once a week, even in the two-game week: 3 weeks x 3 rivals
        self.assertEqual(sum(map(int, felons["allplay"].split("-"))), 9)
        self.assertEqual([p["player"] for p in d["pickups"]], [])  # the pickup sat on the bench
        email = render_html(d, "Sample MFL League", built="Dec 15, 2026")
        self.assertIn("Sample MFL League&#x27;s MyFantasyLeague data", email.replace("'", "&#x27;"))
        self.assertNotIn("<script", email)
        with tempfile.TemporaryDirectory() as tmp:
            cards = publish_cards(d, "Sample MFL League", "sample-mfl", Path(tmp), "https://x.example")
        page = render_html(d, "Sample MFL League", web=True, index_href="/x/", cards=cards)
        self.assertIn("Week 3", page)
        self.assertTrue(cards)
        # the score chart has one bar per week, the two-game week included, with real week numbers
        self.assertEqual([w["week"] for w in felons["weekly"]], [1, 2, 3])
        self.assertEqual(len(felons["weekly"][1]["results"]), 2)
        self.assertIn("Week 2: ", page)
        self.assertNotIn("Week 4: ", page)

    def test_plain_facts_from_the_same_data(self):
        f = build_facts(week_view(self.season, 2), 2)
        self.assertEqual(len(f["matchups"]), 4)


class MFLRequestRulesTests(unittest.TestCase):
    """MFL asks API users to wait a second between requests, not retry a failed one,
    and back off when told there are too many. The key never shows in an error."""

    def client(self):
        return MFLClient(2026, "40558", apikey="SECRETKEY123", pause_seconds=0,
                         host="www43.example.com")

    def test_each_request_once_even_when_it_fails(self):
        c, calls = self.client(), []

        def opener(req, timeout):
            calls.append(req.full_url)
            raise urllib.error.URLError("boom SECRETKEY123")
        with mock.patch("urllib.request.urlopen", opener):
            for _ in range(2):
                with self.assertRaises(RuntimeError) as err:
                    c.export("league")
                self.assertNotIn("SECRETKEY123", str(err.exception))
        self.assertEqual(len(calls), 1)

    def test_too_many_requests_stops_the_run(self):
        c, calls = self.client(), []

        def opener(req, timeout):
            calls.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        with mock.patch("urllib.request.urlopen", opener):
            with self.assertRaises(MFLStopped):
                c.fetch_season(3)
            with self.assertRaises(MFLStopped):
                c.export("players", PLAYERS="1")
        self.assertEqual(len(calls), 1)

    def test_a_second_between_requests(self):
        c = MFLClient(2026, "1", pause_seconds=1.0)
        c.last_call = 100.0
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(b'{"league": {}}')
        with mock.patch("urllib.request.urlopen", return_value=resp), \
                mock.patch("time.monotonic", side_effect=[100.25, 101.0]), \
                mock.patch("time.sleep") as sleep:
            c.export("league")
        sleep.assert_called_once_with(0.75)


if __name__ == "__main__":
    unittest.main()
