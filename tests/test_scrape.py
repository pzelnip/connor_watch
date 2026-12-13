"""Tests for scrape.py, using API-shaped fixtures and no network."""
import contextlib
import http.client
import io
import json
import os
import stat
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from unittest import mock

import scrape

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)


def iso(dt):
    """A datetime in the API's startTimeUTC format."""
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    for. `stats` maps game id to his box-score line; others give None.
    Games in `unavailable` raise BoxscoreUnavailable."""

    def __init__(self, stats=None, unavailable=()):
        self.stats = stats or {}
        self.unavailable = set(unavailable)
        self.calls = []

    def __call__(self, game_id):
        self.calls.append(game_id)
        if game_id in self.unavailable:
            raise scrape.BoxscoreUnavailable("timed out")
        return self.stats.get(game_id)


def build(schedule, game_log=(), boxscore=None, now=NOW, known_missed=frozenset()):
    boxscore = boxscore or FakeBoxscore()
    games, tentative, pending = scrape.build_games(
        schedule, list(game_log), now=now, boxscore=boxscore,
        known_missed=known_missed)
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
            "id": 1,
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
            "id": 1,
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
        self.assertEqual(pending, [(game, "log lag", None)])
        self.assertEqual(tentative, [])
        self.assertEqual(box.calls, [1])

    def test_final_boxscore_unavailable_beyond_log_lag(self):
        box = FakeBoxscore(unavailable={1})
        games, tentative, pending, box = build([sched(1, NOW - 2 * DAY)], [], box)
        game = games[0]
        self.assertFalse(game["played"])
        for key in ("edm_score", "opp_score", "ot", "g", "tentative"):
            self.assertNotIn(key, game)
        self.assertEqual(len(pending), 1)
        pending_game, reason, error = pending[0]
        self.assertIs(pending_game, game)
        self.assertEqual(reason, "box score unavailable")
        self.assertIsInstance(error, scrape.BoxscoreUnavailable)
        self.assertEqual(tentative, [])
        summary = scrape._summary(games)
        self.assertEqual((len(summary["completed"]), summary["missed"]), (0, 0))

    def test_known_missed_boxscore_unavailable_kept_as_missed(self):
        for age in (2 * DAY, timedelta(hours=1)):  # beyond and inside LOG_LAG
            with self.subTest(age=age):
                box = FakeBoxscore(unavailable={1})
                games, tentative, pending, box = build(
                    [sched(1, NOW - age, edm_score=1, opp_score=4)], [], box,
                    known_missed={1})
                game = games[0]
                self.assertFalse(game["played"])
                self.assertEqual((game["edm_score"], game["opp_score"]), (1, 4))
                for key in ("g", "tentative"):
                    self.assertNotIn(key, game)
                self.assertEqual(len(pending), 1)
                pending_game, reason, error = pending[0]
                self.assertIs(pending_game, game)
                self.assertEqual(reason, "box score unavailable, kept as missed")
                self.assertIsInstance(error, scrape.BoxscoreUnavailable)
                self.assertEqual(tentative, [])
                summary = scrape._summary(games)
                self.assertEqual((len(summary["completed"]), summary["missed"]),
                                 (1, 1))

    def test_known_missed_in_log_is_played(self):
        box = FakeBoxscore(unavailable={1})
        games, tentative, pending, box = build(
            [sched(1, NOW - 2 * DAY)], [log_entry(1, goals=3)], box,
            known_missed={1})
        self.assertTrue(games[0]["played"])
        self.assertEqual(games[0]["g"], 3)
        self.assertNotIn("tentative", games[0])
        self.assertEqual((tentative, pending, box.calls), ([], [], []))

    def test_known_missed_in_boxscore_is_tentative(self):
        box = FakeBoxscore({1: {"goals": 1, "assists": 0, "shots": 2,
                                "plusMinus": 0, "toi": "18:00"}})
        games, tentative, pending, _ = build(
            [sched(1, NOW - 2 * DAY)], [], box, known_missed={1})
        self.assertTrue(games[0]["played"])
        self.assertTrue(games[0]["tentative"])
        self.assertEqual((tentative, pending), ([games[0]], []))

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


class KnownMissedTest(unittest.TestCase):
    def test_only_completed_untentative_missed_games_with_ids(self):
        old = season(missed=2, played=40, tentative=1)
        del old[1]["id"]  # a missed game with no id
        self.assertEqual(scrape.known_missed(old, None), {FIRST_ID})

    def test_unusable_old_file_gives_nothing(self):
        self.assertEqual(scrape.known_missed(season(missed=1), "it is missing"),
                         set())
        self.assertEqual(
            scrape.known_missed(season(missed=1, total=scrape.MIN_GAMES - 1),
                                None),
            set())


class ValidSeasonTest(unittest.TestCase):
    def test_valid_and_invalid(self):
        self.assertTrue(scrape.valid_season("20262027"))
        for s in ("2026-27", "20262026", "20262028", "2027", 20262027, None):
            with self.subTest(season=s):
                self.assertFalse(scrape.valid_season(s))


class ReadSeasonTest(unittest.TestCase):
    def test_files(self):
        cases = {
            "missing": (None, (None, "it is missing")),
            "not json": ("{", (None, "it doesn't parse")),
            "list": ("[]", (None, "it is not an object")),
            "no season": ('{"games": []}', (None, "it has no season")),
            "short season": ('{"season": "2027"}',
                             (None, "its season '2027' is not YYYYYYYY")),
            "not consecutive": ('{"season": "20262028"}',
                                (None, "its season '20262028' is not")),
            "bad games": ('{"season": "20262027", "games": "nope"}',
                          ("20262027", None)),
            "valid": (json.dumps({"season": "20262027", "games": season()}),
                      ("20262027", None)),
        }
        with tempfile.TemporaryDirectory() as d:
            for name, (text, (want_season, want_problem)) in cases.items():
                with self.subTest(name):
                    path = os.path.join(d, name + ".json")
                    if text is not None:
                        with open(path, "w") as f:
                            f.write(text)
                    got_season, problem = scrape.read_season(path)
                    self.assertEqual(got_season, want_season)
                    if want_problem is None:
                        self.assertIsNone(problem)
                    else:
                        self.assertTrue(problem.startswith(want_problem), problem)


class CheckSeasonTest(unittest.TestCase):
    def test_cases(self):
        self.assertEqual(scrape.check_season("20262027", None), ([], []))
        self.assertEqual(scrape.check_season("20262027", "20262027"), ([], []))
        self.assertEqual(scrape.check_season("20252026", "20262027"),
                         (["season goes backwards: 20262027 -> 20252026"], []))
        self.assertEqual(scrape.check_season("20272028", "20262027"),
                         ([], ["season changed: 20262027 -> 20272028"]))


class FetchBoxscoreStatsTest(unittest.TestCase):
    def test_transport_and_decode_failures_are_unavailable(self):
        for exc in (OSError("timed out"),
                    http.client.IncompleteRead(b""),
                    json.JSONDecodeError("Expecting value", "", 0)):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(scrape, "fetch_json", side_effect=exc), \
                        self.assertRaises(scrape.BoxscoreUnavailable) as cm:
                    scrape.fetch_boxscore_stats(1)
                self.assertIs(cm.exception.__cause__, exc)

    def test_missing_player_by_game_stats_fails_loudly(self):
        with mock.patch.object(scrape, "fetch_json", return_value={}), \
                self.assertRaises(KeyError):
            scrape.fetch_boxscore_stats(1)

    def test_loaded_without_him_is_none(self):
        box = {"playerByGameStats": {"homeTeam": {"forwards": [{"playerId": 1}]}}}
        with mock.patch.object(scrape, "fetch_json", return_value=box):
            self.assertIsNone(scrape.fetch_boxscore_stats(1))


class ReadFails:
    """A FetchJsonTest effect: urlopen returns a response, but reading its
    body raises `exc`."""

    def __init__(self, exc):
        self.exc = exc

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def read(self, *args):
        raise self.exc


class FetchJsonTest(unittest.TestCase):
    def fetch(self, *effects):
        """fetch_json with urlopen giving `effects` in turn (an exception is
        raised, a ReadFails is a response whose body can't be read, anything
        else is the response body), as (result or exception, urlopen calls,
        sleeps). What it writes to stderr is kept in self.stderr."""
        def response(effect):
            if isinstance(effect, BaseException):
                raise effect
            if isinstance(effect, ReadFails):
                return effect
            if isinstance(effect, bytes):
                return io.BytesIO(effect)
            return io.BytesIO(json.dumps(effect).encode())

        urlopen = mock.Mock(side_effect=lambda *a, **kw: response(next(it)))
        it = iter(effects)
        self.stderr = io.StringIO()
        with mock.patch.object(scrape.urllib.request, "urlopen", urlopen), \
                mock.patch.object(scrape.time, "sleep") as sleep, \
                contextlib.redirect_stderr(self.stderr):
            try:
                result = scrape.fetch_json("https://example.test/x")
            # What fetch_json can raise here.
            except (OSError, ValueError, http.client.HTTPException) as e:
                result = e
        return result, urlopen.call_count, [c.args[0] for c in sleep.call_args_list]

    def http_error(self, code):
        error = scrape.urllib.error.HTTPError("https://example.test/x", code,
                                              "err", {}, io.BytesIO())
        self.addCleanup(error.close)
        return error

    def test_server_error_then_success(self):
        self.assertEqual(self.fetch(self.http_error(503), {"ok": 1}),
                         ({"ok": 1}, 2, [5]))

    def test_rate_limited_and_connection_errors_retried(self):
        for exc in (self.http_error(429),
                    scrape.urllib.error.URLError("refused")):
            with self.subTest(exc=exc):
                self.assertEqual(self.fetch(exc, {"ok": 1})[1:], (2, [5]))

    def test_client_error_not_retried(self):
        error = self.http_error(404)
        self.assertEqual(self.fetch(error, {"ok": 1}), (error, 1, []))

    def test_bad_json_not_retried(self):
        result, calls, sleeps = self.fetch(b"<html>", {"ok": 1})
        self.assertIsInstance(result, json.JSONDecodeError)
        self.assertEqual((calls, sleeps), (1, []))

    def test_persistent_timeout_raises_after_four_attempts(self):
        errors = [TimeoutError(f"t{i}") for i in range(4)]
        self.assertEqual(self.fetch(*errors), (errors[3], 4, [5, 30, 120]))

    def test_each_retry_noted_on_stderr(self):
        self.fetch(TimeoutError("The read operation timed out"), {"ok": 1})
        self.assertEqual(self.stderr.getvalue(),
                         "https://example.test/x: TimeoutError: The read "
                         "operation timed out; retrying in 5s\n")

    def test_failure_reading_body_retried(self):
        for exc in (ConnectionResetError(), http.client.IncompleteRead(b"")):
            with self.subTest(exc=type(exc).__name__):
                self.assertEqual(self.fetch(ReadFails(exc), {"ok": 1}),
                                 ({"ok": 1}, 2, [5]))

    def test_other_http_exception_not_retried(self):
        error = http.client.InvalidURL("x")
        self.assertEqual(self.fetch(error, {"ok": 1}), (error, 1, []))

    def test_persistent_reset_raises_after_four_attempts(self):
        errors = [ConnectionResetError(f"r{i}") for i in range(4)]
        self.assertEqual(self.fetch(*map(ReadFails, errors)),
                         (errors[3], 4, [5, 30, 120]))


# ---- check_games ----

FIRST_ID = 2026020001


def game(i, state):
    """Game i of a season as it appears in games.json. state is "played",
    "tentative" (played, stats from the box score), "missed" or "upcoming"."""
    start = NOW + (i - 40) * DAY
    entry = {"id": FIRST_ID + i, "date": start.strftime("%Y-%m-%d"),
             "start": iso(start), "oppon": "VAN", "home": True, "played": False}
    if state == "upcoming":
        return entry
    entry.update(edm_score=4, opp_score=2)
    if state in ("played", "tentative"):
        entry.update({"played": True, "g": 1, "a": 2, "sog": 5, "+/-": 1,
                      "toi": "21:30"})
        if state == "tentative":
            entry["tentative"] = True
        else:
            entry["ppp"] = 1
    return entry


def season(played=40, tentative=0, missed=0, total=84):
    """A games.json season: missed games, then played, then tentative, then
    upcoming games to make up `total`."""
    states = (["missed"] * missed + ["played"] * played
              + ["tentative"] * tentative)
    states += ["upcoming"] * (total - len(states))
    return [game(i, state) for i, state in enumerate(states)]


def refused(new, old, force=False, problem=None):
    """The reasons main() would refuse to write `new` over `old` for."""
    always, overridable = scrape.check_games(new, old, problem)
    return always if force else always + overridable


class CheckGamesTest(unittest.TestCase):
    def assertReason(self, reasons, prefix):
        self.assertTrue(any(r.startswith(prefix) for r in reasons),
                        f"no {prefix!r} reason in {reasons}")

    def assertOverridable(self, new, old, prefix, problem=None):
        """Refused for `prefix` without force, and allowed with it."""
        self.assertReason(refused(new, old, problem=problem), prefix)
        self.assertEqual(refused(new, old, force=True, problem=problem), [])

    def test_normal_update_passes(self):
        old = season(played=40)
        new = season(played=41)
        new[0]["a"] += 1
        self.assertEqual(scrape.check_games(new, old), ([], []))

    def test_too_few_games_always_refused(self):
        for n in (0, scrape.HARD_MIN_GAMES - 1):
            for force in (False, True):
                with self.subTest(games=n, force=force):
                    new = season(played=min(n, 10), total=n)
                    self.assertReason(refused(new, season(), force), "too few games")

    def test_missing_and_null_id_always_refused(self):
        for how in ("missing", "null"):
            new = season()
            if how == "missing":
                del new[3]["id"], new[7]["id"]
            else:
                new[3]["id"] = new[7]["id"] = None
            for force in (False, True):
                with self.subTest(how=how, force=force):
                    reasons = refused(new, season(), force)
                    self.assertReason(reasons, "missing id")
                    self.assertFalse(any(r.startswith("duplicate id") for r in reasons))

    def test_duplicate_id_always_refused(self):
        new = season()
        new[5]["id"] = new[4]["id"]
        for force in (False, True):
            with self.subTest(force=force):
                self.assertReason(refused(new, season(), force), "duplicate id")

    def test_old_file_without_season_is_usable(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "games.json")
            with open(path, "w") as f:
                json.dump({"games": season()}, f)
            old, problem = scrape.read_old(path)
        self.assertIsNone(problem)
        self.assertEqual(old, season())
        self.assertEqual(scrape.check_games(season(), old, problem), ([], []))

    def test_unusable_old_files(self):
        cases = {
            "missing": None,
            "unparseable": '{"games": [',
            "wrong shape": "[]",
            "no games": '{"games": []}',
            "truncated": json.dumps({"games": season(total=2)}),
        }
        with tempfile.TemporaryDirectory() as d:
            for name, text in cases.items():
                path = os.path.join(d, name + ".json")
                if text is not None:
                    with open(path, "w") as f:
                        f.write(text)
                old, problem = scrape.read_old(path)
                with self.subTest(old=name):
                    self.assertOverridable(season(), old, "old file unusable:", problem)
                    reasons = refused(season(), old, problem=problem)
                    self.assertFalse(any(r.startswith("old file unusable and")
                                         for r in reasons))
                with self.subTest(old=name, new_games=50):
                    reasons = refused(season(total=50), old, problem=problem)
                    self.assertReason(reasons, "old file unusable:")
                    self.assertReason(reasons, "old file unusable and too few games")
                    self.assertEqual(refused(season(total=50), old, True, problem), [])

    def test_fewer_games(self):
        self.assertOverridable(season(total=83), season(), "fewer games")

    def test_completed_game_missing(self):
        new = season()
        new[10]["id"] = FIRST_ID + 500  # a different game in its place
        self.assertOverridable(new, season(), "completed game missing")
        new = season()
        new[10] = game(10, "upcoming")  # no longer completed
        self.assertOverridable(new, season(), "completed game missing")

    def test_fewer_played_games(self):
        new = season()
        new[39] = game(39, "missed")
        self.assertOverridable(new, season(), "fewer played games")

    def test_total_points(self):
        old = season(missed=1, played=38, tentative=1)
        lost_assist = season(missed=1, played=38, tentative=1)
        lost_assist[39]["a"] -= 1
        self.assertOverridable(lost_assist, old, "lower total points")
        self.assertEqual(scrape.check_games(lost_assist, old)[1],
                         ["lower total points: 116, was 117"])

        extra_missed = season(missed=1, played=38, tentative=1)
        extra_missed[40] = game(40, "missed")
        self.assertEqual(scrape.check_games(extra_missed, old), ([], []))

    def test_no_official_games(self):
        new = season(played=0, tentative=1)
        for name, old in (("normal", season()),
                          ("all tentative", season(played=0, tentative=1)),
                          ("empty", season(played=0))):
            with self.subTest(old=name):
                self.assertOverridable(new, old, "no official games")

    def test_tentative(self):
        for before, after, ok in ((0, 2, False), (3, 4, False),
                                  (1, 2, True), (3, 3, True)):
            with self.subTest(before=before, after=after):
                old = season(played=40, tentative=before)
                new = season(played=40, tentative=after)
                if ok:
                    self.assertEqual(scrape.check_games(new, old), ([], []))
                else:
                    self.assertOverridable(new, old, "too many tentative games")

    def test_missed(self):
        old = season(played=40)
        two = season(played=40)
        two[40], two[41] = game(40, "missed"), game(41, "missed")
        self.assertOverridable(two, old, "too many new missed games")
        one = season(played=40)
        one[40] = game(40, "missed")
        self.assertEqual(scrape.check_games(one, old), ([], []))

    def test_old_file_without_ids(self):
        old = season()
        for g in old:
            del g["id"]
        new = season()
        new[12]["oppon"] = "CGY"
        self.assertOverridable(new, old, "old file has no ids")


class ValidateGamesTest(unittest.TestCase):
    def test_bad_fields_refused_even_with_force(self):
        def bad(i, **fields):
            new = season()
            new[i].update(fields)
            return new

        cases = {
            "oppon": bad(3, oppon="E<D"),
            "toi": bad(3, toi="x"),
            "ot": bad(3, ot="2OT"),
            "g": bad(60, g=1),  # an upcoming game with stats
            "date": bad(3, date="Dec 7"),
            "start": bad(3, start="2026-12-07 18:00"),
            "home": bad(3, home="yes"),
            "tentative": bad(3, tentative=False),
            "edm_score": bad(3, edm_score=-1),
            "+/-": bad(3, **{"+/-": "1"}),
            "ppp": bad(3, ppp=True),
        }
        for key, new in cases.items():
            with self.subTest(key=key):
                reasons = scrape.validate_games(new)
                self.assertEqual(len(reasons), 1, reasons)
                self.assertTrue(reasons[0].startswith(f"invalid {key} in game"),
                                reasons)
                always, _ = scrape.check_games(new, season())
                self.assertIn(reasons[0], always)

    def test_valid_games_accepted(self):
        new = season(missed=1, played=38, tentative=1)
        self.assertEqual(scrape.validate_games(new), [])
        self.assertEqual(scrape.validate_games([game(0, "missed"),
                                                game(1, "upcoming")]), [])

    def test_stats_on_unfinished_game_he_played_accepted(self):
        # build_games writes this for a game in his log that the schedule
        # doesn't show as final yet.
        g = game(0, "played")
        del g["edm_score"], g["opp_score"]
        self.assertEqual(scrape.validate_games([g]), [])

    def test_reasons_capped(self):
        new = season()
        for g in new[:8]:
            g["oppon"] = "x"
        reasons = scrape.validate_games(new)
        self.assertEqual(len(reasons), scrape.MAX_INVALID + 1)
        self.assertEqual(reasons[-1], "and 3 more invalid field(s)")

    def test_current_data_is_valid(self):
        path = os.path.join(os.path.dirname(__file__), "..", "docs", "games.json")
        with open(path) as f:
            self.assertEqual(scrape.validate_games(json.load(f)["games"]), [])


# ---- write_games ----

class WriteGamesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.path = os.path.join(self.dir, "games.json")
        with open(self.path, "w") as f:
            f.write("original\n")
        os.chmod(self.path, 0o600)

    def assertOriginalOnly(self):
        self.assertEqual(os.listdir(self.dir), ["games.json"])
        with open(self.path) as f:
            self.assertEqual(f.read(), "original\n")

    def test_success(self):
        games = season(total=3)
        scrape.write_games(games, self.path, "20262027")
        self.assertEqual(os.listdir(self.dir), ["games.json"])
        with open(self.path) as f:
            self.assertEqual(json.load(f), {"season": "20262027", "games": games})
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o644)

    def test_failure_in_dump(self):
        with mock.patch.object(scrape.json, "dump", side_effect=ValueError("boom")), \
                self.assertRaises(ValueError):
            scrape.write_games(season(total=3), self.path, "20262027")
        self.assertOriginalOnly()

    def test_failure_in_replace(self):
        with mock.patch.object(scrape.os, "replace", side_effect=OSError("boom")), \
                self.assertRaises(OSError):
            scrape.write_games(season(total=3), self.path, "20262027")
        self.assertOriginalOnly()


# ---- main ----

class FakeApi:
    """Stands in for fetch_json, answering by URL and recording the URLs in
    `urls`. `box` is his box-score line for every game, or None for box
    scores that can't be fetched."""

    def __init__(self, schedule, game_log, box=None):
        self.schedule, self.game_log, self.box = schedule, game_log, box
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "club-schedule-season/" in url:
            return {"games": self.schedule}
        if "game-log/" in url:
            return {"gameLog": self.game_log}
        if url.endswith("/boxscore"):
            if self.box is None:
                raise OSError("no box score")
            line = {"playerId": scrape.PLAYER_ID, "goals": 1, "assists": 1,
                    "sog": 3, "plusMinus": 0, "toi": "20:00"}
            return {"playerByGameStats": {"homeTeam": {"forwards": [line]}}}
        raise AssertionError(f"unexpected URL {url}")


def api_season(completed=40, total=84):
    """(schedule, game log) for a season, relative to the real clock: the
    completed games ended at least a day ago, the rest are in the future."""
    now = datetime.now(UTC)
    schedule = []
    for i in range(total):
        game_id = FIRST_ID + i
        if i < completed:
            schedule.append(sched(game_id, now - (completed - i) * DAY))
        else:
            schedule.append(upcoming(game_id, now + (i - completed + 1) * DAY))
    return schedule, [log_entry(FIRST_ID + i) for i in range(completed)]


class MainTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "games.json")
        schedule, log = api_season()
        self.assertEqual(self.run_main(FakeApi(schedule, log), "--force",
                                       "--season", "20262027"), 0)
        self.assertEqual(self.err.count("can't read the season"), 0)
        self.original = self.read_bytes()

    def read_bytes(self):
        with open(self.path, "rb") as f:
            return f.read()

    def run_main(self, api, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(scrape, "fetch_json", api), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = scrape.main(["--out", self.path, *args])
        self.out, self.err = out.getvalue(), err.getvalue()
        return code

    def assertRefused(self, api, *args):
        self.assertEqual(self.run_main(api, *args), 1)
        self.assertEqual(self.read_bytes(), self.original)

    def test_empty_schedule(self):
        api = FakeApi([], [])
        self.assertRefused(api)
        self.assertRefused(api, "--force")
        self.assertIn("too few games", self.err)

    def test_unreadable_old_file_with_force_and_short_schedule(self):
        with open(self.path, "w") as f:
            f.write('{"games": [')
        self.original = self.read_bytes()
        self.assertRefused(FakeApi(*api_season(completed=3, total=3)), "--force")
        self.assertIn(f"can't read the season from {self.path}: it doesn't "
                      f"parse", self.err)
        self.assertIn(f"using {scrape.FALLBACK_SEASON}", self.err)

    def test_empty_game_log(self):
        schedule, _ = api_season()
        for name, box, reason in (
                ("box scores working", {}, "no official games"),
                ("box scores failing", None, "completed game missing")):
            with self.subTest(name):
                self.assertRefused(FakeApi(schedule, [], box))
                self.assertIn(reason, self.err)

    def test_completed_game_missing(self):
        schedule, log = api_season()
        del schedule[5], log[5]
        self.assertRefused(FakeApi(schedule, log))
        self.assertIn("completed game missing", self.err)
        self.assertEqual(self.run_main(FakeApi(schedule, log), "--force"), 0)
        self.assertIn("skipped check: completed game missing", self.err)
        with open(self.path) as f:
            self.assertEqual(len(json.load(f)["games"]), 83)

    def test_boxscore_unavailable_left_as_upcoming(self):
        schedule, log = api_season(completed=41)
        self.assertEqual(self.run_main(FakeApi(schedule, log[:40], box=None)), 0)
        self.assertIn("box score couldn't be fetched (no box score); "
                      "left as upcoming", self.out)
        with open(self.path) as f:
            games = json.load(f)["games"]
        self.assertNotIn("edm_score", games[40])

    def make_game_5_missed(self):
        """Rewrite the old file with game 5 as a missed game."""
        with open(self.path) as f:
            games = json.load(f)["games"]
        games[5]["played"] = False
        for key in ("g", "a", "sog", "+/-", "toi", "ppp"):
            del games[5][key]
        scrape.write_games(games, self.path, "20262027")
        self.original = self.read_bytes()

    def test_known_missed_kept_when_boxscore_unavailable(self):
        self.make_game_5_missed()
        schedule, log = api_season()
        del log[5]
        self.assertEqual(self.run_main(FakeApi(schedule, log, box=None)), 0,
                         self.err)
        self.assertIn("box score couldn't be fetched (no box score); "
                      "kept as missed, as before", self.out)
        with open(self.path) as f:
            game = json.load(f)["games"][5]
        self.assertFalse(game["played"])
        self.assertIn("edm_score", game)

    def test_known_missed_in_log_is_played(self):
        self.make_game_5_missed()
        schedule, log = api_season()
        self.assertEqual(self.run_main(FakeApi(schedule, log, box=None)), 0,
                         self.err)
        with open(self.path) as f:
            self.assertTrue(json.load(f)["games"][5]["played"])

    def assertSeasonFetched(self, api, season):
        """Both the game log and the schedule were fetched for season."""
        self.assertEqual(len(api.urls), 2, api.urls)
        for url in api.urls:
            self.assertIn(season, url)

    def set_old_season(self, season):
        with open(self.path) as f:
            data = json.load(f)
        scrape.write_games(data["games"], self.path, season)
        self.original = self.read_bytes()

    def test_season_from_old_file(self):
        api = FakeApi(*api_season())
        self.assertEqual(self.run_main(api), 0, self.err)
        self.assertSeasonFetched(api, "20262027")
        self.set_old_season("20252026")
        api = FakeApi(*api_season())
        self.assertEqual(self.run_main(api), 0, self.err)
        self.assertSeasonFetched(api, "20252026")
        self.assertNotIn("can't read the season", self.err)

    def test_season_fallback_without_old_file(self):
        os.remove(self.path)
        api = FakeApi(*api_season())
        self.assertEqual(self.run_main(api, "--force"), 0)
        self.assertSeasonFetched(api, scrape.FALLBACK_SEASON)
        self.assertIn(f"can't read the season from {self.path}: it is missing; "
                      f"using {scrape.FALLBACK_SEASON}", self.err)

    def test_invalid_season_argument(self):
        api = FakeApi(*api_season())
        with self.assertRaises(SystemExit) as cm:
            self.run_main(api, "--season", "2027")
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(api.urls, [])
        self.assertEqual(self.read_bytes(), self.original)

    def test_later_season_needs_force(self):
        api = FakeApi(*api_season())
        self.assertRefused(api, "--season", "20272028")
        self.assertIn("season changed: 20262027 -> 20272028", self.err)
        self.assertSeasonFetched(api, "20272028")
        self.assertEqual(self.run_main(FakeApi(*api_season()), "--season",
                                       "20272028", "--force"), 0)
        with open(self.path) as f:
            self.assertEqual(json.load(f)["season"], "20272028")

    def test_earlier_season_refused_even_with_force(self):
        self.assertRefused(FakeApi(*api_season()), "--season", "20252026",
                           "--force")
        self.assertIn("season goes backwards: 20262027 -> 20252026", self.err)

    def test_unpublished_season_refused_even_with_force(self):
        self.assertRefused(FakeApi([], []), "--season", "20282029", "--force")
        self.assertIn("too few games", self.err)

    def test_normal_update(self):
        self.assertEqual(self.run_main(FakeApi(*api_season(completed=41))), 0)
        self.assertEqual(self.err, "")
        with open(self.path) as f:
            games = json.load(f)["games"]
        self.assertEqual(len(games), 84)
        self.assertEqual(sum("edm_score" in g for g in games), 41)
        with open(self.path) as f:
            self.assertEqual(json.load(f)["season"], "20262027")
        self.assertTrue(all(isinstance(g.get("id"), int) for g in games))


if __name__ == "__main__":
    unittest.main()
