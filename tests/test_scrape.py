"""Tests for scrape.build_games, using API-shaped fixtures and no network."""
import unittest
from datetime import datetime, timedelta, timezone

import scrape

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc)


def iso(dt):
    """A datetime in the API's startTimeUTC format."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sched(game_id, start, *, home=True, opp="VAN", state="OFF",
          edm_score=4, opp_score=2, period="REG", game_type=2):
    """One schedule entry in the shape of club-schedule-season's `games`."""
    us = {"abbrev": "EDM", "score": edm_score}
    them = {"abbrev": opp, "score": opp_score}
    entry = {
        "id": game_id,
        "gameType": game_type,
        "gameDate": start.strftime("%Y-%m-%d"),
        "startTimeUTC": iso(start),
        "gameState": state,
        "homeTeam": us if home else them,
        "awayTeam": them if home else us,
    }
    if period is not None:
        entry["gameOutcome"] = {"lastPeriodType": period}
    return entry


def upcoming(game_id, start, **kw):
    """A future game: no scores or outcome yet."""
    entry = sched(game_id, start, state="FUT", period=None, **kw)
    del entry["homeTeam"]["score"], entry["awayTeam"]["score"]
    return entry


def log_entry(game_id, goals=1, assists=2, shots=5, plus_minus=1,
              toi="21:30", ppp=1):
    """One entry in the shape of the player game log's `gameLog`."""
    return {
        "gameId": game_id,
        "goals": goals,
        "assists": assists,
        "shots": shots,
        "plusMinus": plus_minus,
        "toi": toi,
        "powerPlayPoints": ppp,
    }


class FakeBoxscore:
    """Stands in for fetch_boxscore_stats and records which games it was asked
    for. `stats` maps game id to his box-score line; others give None."""

    def __init__(self, stats=None):
        self.stats = stats or {}
        self.calls = []

    def __call__(self, game_id):
        self.calls.append(game_id)
        return self.stats.get(game_id)


def build(schedule, game_log=(), boxscore=None, now=NOW):
    boxscore = boxscore or FakeBoxscore()
    games, tentative, pending = scrape.build_games(
        schedule, list(game_log), now=now, boxscore=boxscore)
    return games, tentative, pending, boxscore


DAY = timedelta(days=1)


class BuildGamesTest(unittest.TestCase):
    def test_played_game_in_log(self):
        start = NOW - 3 * DAY
        games, tentative, pending, box = build(
            [sched(1, start, edm_score=5, opp_score=3)],
            [log_entry(1, goals=2, assists=1, shots=6, plus_minus=-1,
                       toi="22:10", ppp=1)])
        self.assertEqual(games, [{
            "date": start.strftime("%Y-%m-%d"),
            "start": iso(start),
            "oppon": "VAN",
            "home": True,
            "played": True,
            "edm_score": 5,
            "opp_score": 3,
            "g": 2,
            "a": 1,
            "sog": 6,
            "+/-": -1,
            "toi": "22:10",
            "ppp": 1,
        }])
        self.assertEqual((tentative, pending), ([], []))
        self.assertEqual(box.calls, [])

    def test_home_and_away(self):
        home_start, away_start = NOW - 4 * DAY, NOW - 2 * DAY
        games, *_ = build(
            [sched(1, home_start, home=True, opp="CGY", edm_score=3, opp_score=1),
             sched(2, away_start, home=False, opp="TOR", edm_score=2, opp_score=6)],
            [log_entry(1), log_entry(2)])
        home, away = games
        self.assertEqual((home["home"], home["oppon"]), (True, "CGY"))
        self.assertEqual((home["edm_score"], home["opp_score"]), (3, 1))
        self.assertEqual((away["home"], away["oppon"]), (False, "TOR"))
        self.assertEqual((away["edm_score"], away["opp_score"]), (2, 6))

    def test_overtime_and_shootout(self):
        for period, expected in (("OT", "OT"), ("SO", "SO"), ("REG", None)):
            with self.subTest(period=period):
                games, *_ = build([sched(1, NOW - DAY, period=period)], [log_entry(1)])
                self.assertEqual(games[0].get("ot"), expected)
                if expected is None:
                    self.assertNotIn("ot", games[0])

    def test_upcoming_game(self):
        start = NOW + 2 * DAY
        games, tentative, pending, box = build([upcoming(1, start, home=False, opp="SEA")])
        self.assertEqual(games, [{
            "date": start.strftime("%Y-%m-%d"),
            "start": iso(start),
            "oppon": "SEA",
            "home": False,
            "played": False,
        }])
        self.assertEqual((tentative, pending), ([], []))
        self.assertEqual(box.calls, [])

    def test_in_log_but_not_final_in_schedule(self):
        # Records today's behaviour: stats but no scores, which the page treats
        # as not yet completed. Changing this should be a deliberate choice.
        games, tentative, pending, box = build(
            [sched(1, NOW - timedelta(hours=2), state="LIVE")], [log_entry(1)])
        game = games[0]
        self.assertTrue(game["played"])
        self.assertEqual((game["g"], game["a"]), (1, 2))
        self.assertNotIn("edm_score", game)
        self.assertNotIn("opp_score", game)
        self.assertNotIn("tentative", game)
        self.assertEqual((tentative, pending), ([], []))
        self.assertEqual(box.calls, [])

    def test_final_not_in_log_but_in_boxscore(self):
        box = FakeBoxscore({1: {"goals": 1, "assists": 1, "shots": 4,
                                "plusMinus": 2, "toi": "20:05"}})
        games, tentative, pending, box = build(
            [sched(1, NOW - timedelta(hours=4), edm_score=6, opp_score=5)], [], box)
        game = games[0]
        self.assertTrue(game["played"])
        self.assertTrue(game["tentative"])
        self.assertEqual((game["edm_score"], game["opp_score"]), (6, 5))
        self.assertEqual((game["g"], game["a"], game["sog"], game["+/-"], game["toi"]),
                         (1, 1, 4, 2, "20:05"))
        self.assertNotIn("ppp", game)
        self.assertEqual(tentative, [game])
        self.assertEqual(pending, [])
        self.assertEqual(box.calls, [1])

    def test_final_in_neither_inside_log_lag(self):
        start = NOW - scrape.LOG_LAG + timedelta(seconds=1)
        games, tentative, pending, box = build([sched(1, start)])
        game = games[0]
        self.assertFalse(game["played"])
        self.assertNotIn("edm_score", game)
        self.assertNotIn("opp_score", game)
        self.assertEqual(pending, [game])
        self.assertEqual(tentative, [])
        self.assertEqual(box.calls, [1])

    def test_final_in_neither_at_and_beyond_log_lag(self):
        for age in (scrape.LOG_LAG, scrape.LOG_LAG + timedelta(seconds=1), 5 * DAY):
            with self.subTest(age=age):
                games, tentative, pending, _ = build(
                    [sched(1, NOW - age, edm_score=1, opp_score=4)])
                game = games[0]
                self.assertFalse(game["played"])
                self.assertEqual((game["edm_score"], game["opp_score"]), (1, 4))
                self.assertNotIn("g", game)
                self.assertNotIn("tentative", game)
                self.assertEqual((tentative, pending), ([], []))

    def test_preseason_dropped_and_sorted_by_start(self):
        schedule = [
            upcoming(3, NOW + 3 * DAY),
            sched(1, NOW - 5 * DAY),
            sched(99, NOW - 20 * DAY, game_type=1),  # preseason
            sched(2, NOW - 2 * DAY),
        ]
        games, *_ = build(schedule, [log_entry(1), log_entry(2)])
        self.assertEqual([g["start"] for g in games],
                         [iso(NOW - 5 * DAY), iso(NOW - 2 * DAY), iso(NOW + 3 * DAY)])


if __name__ == "__main__":
    unittest.main()
