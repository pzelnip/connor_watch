"""Tests for prerender.py: the summary, rounding, and the page substitutions."""
import json
import os
import unittest

import prerender

INDEX_HTML = os.path.join(prerender.HERE, "docs", "index.html")
# Shared with tests/js/core.test.js, so prerender.py and the page's core.js
# are checked against the same expected numbers and text.
CASES_JSON = os.path.join(prerender.HERE, "tests", "fixtures", "prerender_cases.json")


def played(g, a):
    return {"played": True, "edm_score": 3, "opp_score": 2, "g": g, "a": a}


MISSED = {"played": False, "edm_score": 1, "opp_score": 4}
UPCOMING = {"played": False}

PAGE = """<head>
<meta name="description" content="Tracking the 2025–26 season">
<meta property="og:description" content="Following the 2025–26 season">
<meta property="og:title" content="Connor Watch">
</head>
<span class="season-tag">2025–26 season</span>
<div class="big" id="proj-points">–</div>
<div class="sb-sub" id="hero-note"></div>
<section class="card halfway" id="halfway" hidden>
"""

HALFWAY_HIDDEN = '<section class="card halfway" id="halfway" hidden>'
HALFWAY_SHOWN = '<section class="card halfway" id="halfway">'

SUMMARY = {"points": 30, "gp": 12, "remaining": 70, "total": 84,
           "completed": 14, "missed": 2, "projected": 205}


class JsRoundTest(unittest.TestCase):
    def test_halves_round_up(self):
        self.assertEqual(prerender.js_round(0.5), 1)
        self.assertEqual(prerender.js_round(1.5), 2)
        self.assertEqual(prerender.js_round(2.5), 3)
        self.assertEqual(prerender.js_round(2.4999), 2)


class SummarizeTest(unittest.TestCase):
    def test_none_before_any_game_played(self):
        self.assertIsNone(prerender.summarize([]))
        self.assertIsNone(prerender.summarize([UPCOMING, UPCOMING]))
        self.assertIsNone(prerender.summarize([MISSED, UPCOMING]))

    def test_missed_games_counted_apart_from_gp(self):
        games = [played(1, 1), MISSED, played(0, 2), MISSED] + [UPCOMING] * 4
        self.assertEqual(prerender.summarize(games), {
            "points": 4, "gp": 2, "remaining": 4, "total": 8, "completed": 4,
            "missed": 2,
            "projected": 12,  # 4 + 4 / 2 * 4
        })

    def test_projection_rounds_half_up(self):
        # 1 point in 2 games with 1 left: 1.5, which JS rounds to 2.
        games = [played(1, 0), played(0, 0), UPCOMING]
        self.assertEqual(prerender.summarize(games)["projected"], 2)


class RenderTest(unittest.TestCase):
    def test_fills_hero_and_meta(self):
        out = prerender.render(PAGE, SUMMARY)
        desc = ("Connor McDavid is on pace for 205 points this season "
                "(30 in 12 games). Can he reach 200?")
        self.assertIn('<div class="big" id="proj-points">205</div>', out)
        self.assertIn('<div class="sb-sub" id="hero-note">30 points in 12 games played '
                      '(2.50 per game), missed 2 · 70 of 84 games remaining</div>', out)
        self.assertIn(f'<meta name="description" content="{desc}">', out)
        self.assertIn(f'<meta property="og:description" content="{desc}">', out)
        self.assertIn('<meta property="og:title" '
                      'content="Connor Watch: on pace for 205 points">', out)

    def test_note_singular_and_no_missed(self):
        s = {"points": 1, "gp": 1, "remaining": 0, "total": 1,
             "completed": 1, "missed": 0, "projected": 1}
        out = prerender.render(PAGE, s)
        self.assertIn('id="hero-note">1 point in 1 game played (1.00 per game)'
                      ' · 0 of 1 game remaining</div>', out)

    def test_halfway_card_hidden_until_game_42(self):
        out = prerender.render(PAGE, {**SUMMARY, "completed": 41})
        self.assertIn(HALFWAY_HIDDEN, out)

    def test_halfway_card_shown_from_game_42(self):
        for completed in (42, 84):
            with self.subTest(completed=completed):
                out = prerender.render(PAGE, {**SUMMARY, "completed": completed})
                self.assertIn(HALFWAY_SHOWN, out)
                self.assertNotIn(HALFWAY_HIDDEN, out)

    def test_halfway_card_already_shown(self):
        # Running twice on the same file (or on a page already shown) is fine.
        page = PAGE.replace(HALFWAY_HIDDEN, HALFWAY_SHOWN)
        self.assertIn(HALFWAY_SHOWN, prerender.render(page, {**SUMMARY, "completed": 50}))
        self.assertIn(HALFWAY_HIDDEN, prerender.render(page, SUMMARY))

    def test_missing_pattern_exits(self):
        for target in ('id="proj-points"', 'id="hero-note"', 'name="description"',
                       'property="og:description"', 'property="og:title"',
                       'id="halfway"'):
            with self.subTest(missing=target):
                page = PAGE.replace(target, 'id="something-else"')
                with self.assertRaises(SystemExit):
                    prerender.render(page, SUMMARY)

    def test_real_page_still_matches(self):
        # Only protects the prerender patterns against edits to the page.
        with open(INDEX_HTML, encoding="utf-8") as f:
            page = f.read()
        out = prerender.render(page, SUMMARY)
        self.assertIn('<div class="big" id="proj-points">205</div>', out)
        self.assertIn('content="Connor Watch: on pace for 205 points"', out)
        self.assertIn(HALFWAY_HIDDEN, out)
        out = prerender.render(page, {**SUMMARY, "completed": 42})
        self.assertIn(HALFWAY_SHOWN, out)
        # Same halfway game as the page's script.
        self.assertIn("const HALFWAY = SEASON_GAMES / 2;", page)
        self.assertIn("const SEASON_GAMES = 84;", page)
        self.assertEqual(prerender.HALFWAY, 84 // 2)


def case_games(c):
    """A games.json season matching a fixture case's inputs: his goals and
    assists spread over the games he played, then the missed games, then the
    remaining (upcoming) ones."""
    games = []
    for i in range(c["gp"]):
        games.append(played(c["goals"] if i == 0 else 0, c["assists"] if i == 0 else 0))
    games += [MISSED] * c["missed"] + [UPCOMING] * c["remaining"]
    assert len(games) == c["total"]
    return games


class SeasonTest(unittest.TestCase):
    def test_season_label(self):
        self.assertEqual(prerender.season_label("20262027"), "2026–27")
        for bad in ("2026", "2026202x", "202620270", "", None, 20262027):
            with self.subTest(season=bad):
                self.assertIsNone(prerender.season_label(bad))

    def test_render_fills_season_tag_and_description(self):
        out = prerender.render(PAGE, SUMMARY, "2026–27")
        self.assertIn('<span class="season-tag">2026–27 season</span>', out)
        self.assertIn('content="Connor McDavid is on pace for 205 points in 2026–27 '
                      '(30 in 12 games). Can he reach 200?"', out)

    def test_render_without_season_leaves_tag(self):
        out = prerender.render(PAGE, SUMMARY)
        self.assertIn('<span class="season-tag">2025–26 season</span>', out)
        self.assertIn("points this season (30 in 12 games)", out)

    def test_render_season_before_any_game(self):
        out = prerender.render_season(PAGE, "2026–27")
        self.assertIn('<span class="season-tag">2026–27 season</span>', out)
        self.assertIn('content="Tracking the 2026–27 season"', out)
        self.assertIn('content="Following the 2026–27 season"', out)
        self.assertIn('id="hero-note"></div>', out)

    def test_render_season_needs_the_tag(self):
        with self.assertRaises(SystemExit):
            prerender.render_season(PAGE.replace("season-tag", "other"), "2026–27")

    def test_real_page_season(self):
        with open(INDEX_HTML, encoding="utf-8") as f:
            page = f.read()
        out = prerender.render(page, SUMMARY, "2027–28")
        self.assertIn('<span class="season-tag">2027–28 season</span>', out)
        out = prerender.render_season(page, "2027–28")
        self.assertEqual(out.count("2027–28"), 3)  # the tag and both descriptions

    def test_season_length_matches_halfway(self):
        # The page and prerender.py hard-code the season length and halfway
        # game; at rollover this fails if the schedule's length changes.
        with open(os.path.join(prerender.HERE, "docs", "games.json"), encoding="utf-8") as f:
            games = json.load(f)["games"]
        self.assertEqual(len(games), 84)
        self.assertEqual(84, 2 * prerender.HALFWAY)
        with open(INDEX_HTML, encoding="utf-8") as f:
            self.assertIn("const SEASON_GAMES = 84;", f.read())


class SharedCasesTest(unittest.TestCase):
    """prerender.py against tests/fixtures/prerender_cases.json, which the
    Node tests check core.js against too."""

    def test_cases(self):
        with open(CASES_JSON, encoding="utf-8") as f:
            cases = json.load(f)
        self.assertGreaterEqual(len(cases), 5)
        for case in cases:
            with self.subTest(case["name"]):
                c = case["inputs"]
                self.assertEqual(c["goals"] + c["assists"], c["points"])
                s = prerender.summarize(case_games(c))
                self.assertEqual(s["projected"], case["projected"])
                self.assertEqual({k: s[k] for k in ("points", "gp", "missed", "remaining", "total")},
                                 {k: c[k] for k in ("points", "gp", "missed", "remaining", "total")})
                out = prerender.render(PAGE, s)
                self.assertIn(f'<div class="sb-sub" id="hero-note">{case["hero_note"]}</div>', out)
                self.assertIn(f'<meta name="description" content="{case["description"]}">', out)
                self.assertIn(f'<meta property="og:description" content="{case["description"]}">', out)
                self.assertIn(f'<meta property="og:title" content="{case["og_title"]}">', out)


if __name__ == "__main__":
    unittest.main()
