"""Tests for prerender.py: the summary, rounding, and the page substitutions."""
import os
import unittest

import prerender

INDEX_HTML = os.path.join(prerender.HERE, "docs", "index.html")


def played(g, a):
    return {"played": True, "edm_score": 3, "opp_score": 2, "g": g, "a": a}


MISSED = {"played": False, "edm_score": 1, "opp_score": 4}
UPCOMING = {"played": False}

PAGE = """<head>
<meta name="description" content="old description">
<meta property="og:description" content="old og description">
<meta property="og:title" content="Connor Watch">
</head>
<div class="big" id="proj-points">–</div>
<div class="sb-sub" id="hero-note"></div>
"""

SUMMARY = {"points": 30, "gp": 12, "remaining": 70, "total": 84,
           "missed": 2, "projected": 205}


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
            "points": 4, "gp": 2, "remaining": 4, "total": 8, "missed": 2,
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
             "missed": 0, "projected": 1}
        out = prerender.render(PAGE, s)
        self.assertIn('id="hero-note">1 point in 1 game played (1.00 per game)'
                      ' · 0 of 1 game remaining</div>', out)

    def test_missing_pattern_exits(self):
        for target in ('id="proj-points"', 'id="hero-note"', 'name="description"',
                       'property="og:description"', 'property="og:title"'):
            with self.subTest(missing=target):
                page = PAGE.replace(target, 'id="something-else"')
                with self.assertRaises(SystemExit):
                    prerender.render(page, SUMMARY)

    def test_real_page_still_matches(self):
        # Only protects the five prerender patterns against edits to the page.
        with open(INDEX_HTML, encoding="utf-8") as f:
            page = f.read()
        out = prerender.render(page, SUMMARY)
        self.assertIn('<div class="big" id="proj-points">205</div>', out)
        self.assertIn('content="Connor Watch: on pace for 205 points"', out)


if __name__ == "__main__":
    unittest.main()
