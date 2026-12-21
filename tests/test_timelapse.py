"""Tests for which commits scripts/timelapse.py puts in the video."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "timelapse", os.path.join(HERE, "scripts", "timelapse.py"))
timelapse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(timelapse)


class WantedTest(unittest.TestCase):
    def test_page_changes_are_wanted(self):
        for path in ("index.html", "docs/index.html", "docs/core.js",
                     "docs/logos/BOS_dark.svg", "logos/BOS_dark.svg",
                     "docs/fonts/x.woff2", "favicon.png"):
            with self.subTest(path=path):
                self.assertTrue(timelapse.wanted("Tweak the page", [path]))

    def test_data_only_changes_are_not(self):
        for path in ("games.json", "docs/games.json"):
            with self.subTest(path=path):
                self.assertFalse(timelapse.wanted("After game 24", [path]))

    def test_changes_off_the_site_are_not(self):
        files = ["README.md", "scrape.py", "tests/test_page.py",
                 ".github/workflows/deploy.yml", "scripts/build.sh"]
        self.assertFalse(timelapse.wanted("Add tests", files))

    def test_update_game_data_commits_are_never_wanted(self):
        self.assertFalse(timelapse.wanted("Update game data", ["docs/index.html"]))
        self.assertFalse(timelapse.wanted("update game data (auto)", ["docs/core.js"]))

    def test_one_site_file_is_enough(self):
        self.assertTrue(timelapse.wanted("Refactor", ["scrape.py", "docs/index.html"]))


class SampleTest(unittest.TestCase):
    def test_takes_every_nth_from_the_first(self):
        self.assertEqual(timelapse.sample(list(range(7)), 3), [0, 3, 6])

    def test_always_ends_with_the_last(self):
        self.assertEqual(timelapse.sample(list(range(8)), 3), [0, 3, 6, 7])

    def test_every_one_keeps_them_all(self):
        self.assertEqual(timelapse.sample(list(range(4)), 1), [0, 1, 2, 3])

    def test_empty(self):
        self.assertEqual(timelapse.sample([], 3), [])


class CaptionTest(unittest.TestCase):
    def test_version_number_and_commit_date(self):
        self.assertEqual(timelapse.caption_text(1, "2026-11-16T20:05:00-08:00"),
                         ("v1", "Nov 16, 2026"))

    def test_day_has_no_leading_zero(self):
        self.assertEqual(timelapse.caption_text(12, "2026-12-07T09:00:00-08:00"),
                         ("v12", "Dec 7, 2026"))


if __name__ == "__main__":
    unittest.main()
