"""Tests for commit_message.py."""
import unittest

from commit_message import commit_message

UPCOMING = {"id": 2, "date": "2026-12-28", "start": "2026-12-29T00:00:00Z",
            "oppon": "WSH", "home": False, "played": False}
PLAYED = {**UPCOMING, "played": True, "edm_score": 2, "opp_score": 4, "g": 1,
          "a": 1, "sog": 3, "+/-": -1, "toi": "23:30", "ppp": 1}
TENTATIVE = {**{k: v for k, v in PLAYED.items() if k != "ppp"},
             "tentative": True}
FIRST = {**PLAYED, "id": 1, "oppon": "VAN", "home": True}
LINE = ("Oilers lost 4-2. Connor had 1 goal, 1 assist for 2 points "
        "in 23:30 of ice time.")


def message(old, new):
    """The message when game 2 goes from old to new."""
    return commit_message({"season": "20262027", "games": [FIRST, old]},
                          {"season": "20262027", "games": [FIRST, new]})


class CommitMessageTest(unittest.TestCase):
    def test_new_result(self):
        self.assertEqual(message(UPCOMING, PLAYED),
                         f"Game 2 (WSH): Connor 1G 1A, Oilers lost 4-2\n\n{LINE}")

    def test_home_win_and_plurals(self):
        new = {**PLAYED, "home": True, "edm_score": 4, "opp_score": 2,
               "g": 2, "a": 0}
        self.assertEqual(
            message(UPCOMING, new),
            "Game 2 (WSH): Connor 2G 0A, Oilers won 4-2\n\n"
            "Oilers won 4-2. Connor had "
            "2 goals, 0 assists for 2 points in 23:30 of ice time.")

    def test_overtime_and_shootout(self):
        for ot, words in (("OT", "in overtime"), ("SO", "in a shootout")):
            with self.subTest(ot):
                got = message(UPCOMING, {**PLAYED, "ot": ot})
                self.assertEqual(
                    got.splitlines()[0],
                    f"Game 2 (WSH): Connor 1G 1A, Oilers lost 4-2 ({ot})")
                self.assertIn(f"\nOilers lost 4-2 {words}. Connor", got)

    def test_missed_game(self):
        new = {**UPCOMING, "edm_score": 4, "opp_score": 7}
        self.assertEqual(message(UPCOMING, new),
                         "Game 2 (WSH): Connor didn't play, Oilers lost 7-4\n\n"
                         "Oilers lost 7-4. Connor didn't play.")

    def test_provisional_then_official(self):
        self.assertEqual(
            message(UPCOMING, TENTATIVE),
            "Game 2 (WSH): Connor 1G 1A, Oilers lost 4-2 (provisional)"
            f"\n\n{LINE}")
        self.assertEqual(
            message(TENTATIVE, PLAYED),
            f"Game 2 (WSH): stats now official\n\n{LINE}\n"
            "Stats are now official. Updated: power-play points 1.")

    def test_correction_says_what_it_was(self):
        self.assertEqual(message({**PLAYED, "a": 2}, PLAYED),
                         f"Game 2 (WSH): stats corrected\n\n{LINE}\n"
                         "Updated: assists 1 (was 2).")

    def test_missed_game_he_turns_out_to_have_played(self):
        missed = {**UPCOMING, "edm_score": 2, "opp_score": 4}
        self.assertEqual(message(missed, PLAYED).splitlines()[0],
                         "Game 2 (WSH): Connor 1G 1A, Oilers lost 4-2")

    def test_schedule_change(self):
        new = {**UPCOMING, "start": "2026-12-29T01:00:00Z"}
        self.assertEqual(
            message(UPCOMING, new),
            "Game 2 (WSH): new start time\n\nNow starts "
            "2026-12-29T01:00:00Z (was 2026-12-29T00:00:00Z).")

    def test_result_gets_the_headline_over_a_schedule_change(self):
        later = {**UPCOMING, "id": 3, "oppon": "BOS"}
        moved = {**later, "start": "2026-12-31T00:00:00Z"}
        got = commit_message({"season": "20262027", "games": [UPCOMING, later]},
                             {"season": "20262027", "games": [PLAYED, moved]})
        self.assertEqual(got.splitlines()[0],
                         "Game 1 (WSH): Connor 1G 1A, Oilers lost 4-2")
        self.assertIn(f"\n\nGame 1 (WSH): {LINE}\n\nGame 2 (BOS): Now starts", got)

    def test_a_few_games_are_named(self):
        for new, expected in ((PLAYED, "Update games 1 (WSH), 2 (WSH)"),
                              ({**UPCOMING, "start": "2026-12-29T01:00:00Z"},
                               "Update the schedule for games 1 (WSH), 2 (WSH)")):
            with self.subTest(expected):
                got = commit_message(
                    {"season": "20262027",
                     "games": [{**UPCOMING, "id": i} for i in range(2)]},
                    {"season": "20262027",
                     "games": [{**new, "id": i} for i in range(2)]})
                self.assertEqual(got.splitlines()[0], expected)

    def test_many_games_are_counted(self):
        old = [{**UPCOMING, "id": i} for i in range(5)]
        new = [{**PLAYED, "id": i} for i in range(5)]
        got = commit_message({"season": "20262027", "games": old},
                             {"season": "20262027", "games": new})
        self.assertEqual(got.splitlines()[0], "Update 5 games")

    def test_removed_game(self):
        got = commit_message({"season": "20262027", "games": [FIRST, UPCOMING]},
                             {"season": "20262027", "games": [FIRST]})
        self.assertEqual(got, "Update the schedule\n\n"
                              "Removed from the schedule: 2026-12-28 @ WSH.")

    def test_new_season(self):
        self.assertEqual(
            commit_message({"season": "20262027", "games": [PLAYED]},
                           {"season": "20272028", "games": [UPCOMING]}),
            "Switch to the 20272028 season")


if __name__ == "__main__":
    unittest.main()
