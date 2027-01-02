"""Browser smoke test: loads the page in Chromium and uses it as a visitor would.

    make smoke        (or: uv run --no-project --with playwright
                       tests/smoke/smoke_page.py, once Chromium is installed)

It needs Playwright, so it isn't named test_*.py: ./run_tests.sh, which uses
only the standard library, must not pick it up.

It tests a built copy of the site (scripts/build.sh), minified as it goes
live, so it needs Node too.

games.json changes all season, so the page gets a made-up season instead
(see make_season), and its clock is set to a day in that season.
"""
import functools
import http.server
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from datetime import UTC, date, datetime, timedelta

from playwright.sync_api import expect, sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOCS = os.path.join(ROOT, "docs")

GAMES = 84
COMPLETED = 40
MISSED = 17     # number of the game he didn't play
POINTLESS = 9   # number of a game he played without a point
OPENER = date(2026, 10, 6)  # then a game every second day
OPPONENTS = ["VAN", "CGY", "SEA", "LAK", "TOR", "MTL", "BOS"]
TEAM_NAMES = {
    "VAN": "Vancouver Canucks", "CGY": "Calgary Flames", "SEA": "Seattle Kraken",
    "LAK": "Los Angeles Kings", "TOR": "Toronto Maple Leafs",
    "MTL": "Montréal Canadiens", "BOS": "Boston Bruins",
}
# (goals, assists), repeated through the season.
LINES = [(1, 1), (0, 2), (2, 1), (1, 0), (0, 3), (1, 2)]
# The day before game 41, which starts at 02:00 UTC on December 26.
NOW = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)


def make_result(n):
    """Completed game n's score."""
    won = n % 4 != 0
    result = {"edm_score": 5 if won else 2, "opp_score": 4 if won else 3}
    if n % 10 == 0:
        result["ot"] = "OT"
    return result


def make_stats(n):
    """His stats in game n, which he played."""
    g, a = (0, 0) if n == POINTLESS else LINES[n % len(LINES)]
    # The latest game's stats are still from the box score.
    source = {"tentative": True} if n == COMPLETED else {"ppp": min(g + a, 1)}
    return {"g": g, "a": a, "sog": 4, "+/-": 1, "toi": "22:10", **source}


def make_game(n):
    day = OPENER + timedelta(days=2 * (n - 1))
    game = {
        "id": 2026020000 + n,
        "date": day.isoformat(),
        "start": f"{day + timedelta(days=1)}T02:00:00Z",
        "oppon": OPPONENTS[n % len(OPPONENTS)],
        "home": n % 3 != 0,
        "played": n <= COMPLETED and n != MISSED,
    }
    if n <= COMPLETED:
        game |= make_result(n)
    if game["played"]:
        game |= make_stats(n)
    return game


def make_season():
    """A season in games.json's format (see scrape.py), 40 games in."""
    return {"season": "20262027", "games": [make_game(n) for n in range(1, GAMES + 1)]}


SEASON = make_season()
PLAYED = [g for g in SEASON["games"] if g["played"]]
GOALS = sum(g["g"] for g in PLAYED)
ASSISTS = sum(g["a"] for g in PLAYED)
POINTS = GOALS + ASSISTS
REMAINING = GAMES - COMPLETED
PER_GAME = POINTS / len(PLAYED)
PACE = round(PER_GAME, 2)  # as the slider holds it


def js_round(x):
    return math.floor(x + 0.5)


def projected(total):
    """`total` so far, plus the same rate over the remaining games."""
    return js_round(total + total / len(PLAYED) * REMAINING)


def what_if(rate):
    return js_round(POINTS + rate * REMAINING)


def matchup(n):
    """How the page names game n's opponent: "vs Calgary Flames"."""
    game = SEASON["games"][n - 1]
    return f"{'vs' if game['home'] else '@'} {TEAM_NAMES[game['oppon']]}"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class SmokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        site = os.path.join(tmp.name, "site")
        shutil.copytree(DOCS, site)
        subprocess.run([os.path.join(ROOT, "scripts", "build.sh"), site], check=True)
        # The build only warns if it can't minify. Here that must fail, or the
        # minified page could go live untested.
        for name in ("index.html", "core.js"):
            if os.path.getsize(os.path.join(site, name)) >= os.path.getsize(os.path.join(DOCS, name)):
                raise AssertionError(f"{name} wasn't minified; see the build's output above")
        handler = functools.partial(QuietHandler, directory=site)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.addClassCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_address[1]}/"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.errors = []

    def tearDown(self):
        self.assertEqual(self.errors, [], "errors in the browser")

    def open_page(self, reduced_motion="no-preference", run_clock=False, init_script=None):
        """Load the page in a fresh context, and wait until it's filled in.

        The page sees NOW as the time. Its timers and animations run normally,
        unless run_clock is set: then the test can move time on with
        page.clock.
        """
        context = self.browser.new_context(
            viewport={"width": 1280, "height": 900}, reduced_motion=reduced_motion,
            locale="en-US", timezone_id="America/Edmonton")
        self.addCleanup(context.close)
        page = context.new_page()
        page.on("pageerror", lambda e: self.errors.append(f"uncaught: {e}"))
        page.on("console", lambda m: self.errors.append(f"console: {m.text}")
                if m.type == "error" else None)
        page.route("**/games.json", lambda route: route.fulfill(
            content_type="application/json", body=json.dumps(SEASON)))
        if run_clock:
            page.clock.install(time=NOW)
        else:
            page.clock.set_fixed_time(NOW)
        if init_script:
            page.add_init_script(init_script)
        page.goto(self.url)
        # The footer is the last thing written.
        expect(page.locator("#footer")).to_contain_text("Last game:")
        page.evaluate("async () => { await document.fonts.ready; }")
        return page

    # ---- What the visitor sees ----

    def assert_real_pace(self, page):
        expect(page.locator("#proj-label")).to_have_text("Projected points")
        expect(page.locator("#proj-points")).to_have_text(str(projected(POINTS)))
        expect(page.locator("#whatif-reset")).to_be_hidden()

    def assert_what_if(self, page, rate):
        expect(page.locator("#proj-label")).to_have_text(f"If he scores {rate:.2f} a game")
        expect(page.locator("#proj-points")).to_have_text(str(what_if(rate)))
        expect(page.get_by_role("button", name="Back to his pace")).to_be_visible()

    def assert_open_game(self, page, n):
        """The game log's card and its dropdown both show game n."""
        expect(page.locator("#gl-body .gl-meta")).to_contain_text(f"Game {n} ·")
        expect(page.locator("#gl-body .gl-opp")).to_contain_text(matchup(n))
        expect(page.locator("#gl-select option:checked")).to_contain_text(f"Game {n} ·")

    # ---- Loading ----

    def check_load(self, page):
        self.assert_real_pace(page)
        expect(page.locator("#hero-note")).to_have_text(
            f"{POINTS} points in {len(PLAYED)} games played ({PER_GAME:.2f} per game), "
            f"missed 1 · {REMAINING} of {GAMES} games remaining")

        # Assists are what's left of the rounded points, so the cards add up.
        goals = projected(GOALS)
        cards = [("Goals", goals, GOALS),
                 ("Assists", projected(POINTS) - goals, ASSISTS),
                 ("Points", projected(POINTS), POINTS)]
        expect(page.locator("#cards .card")).to_have_count(len(cards))
        for i, (title, total, so_far) in enumerate(cards):
            card = page.locator("#cards .card").nth(i)
            expect(card.locator("h2")).to_have_text(title)
            expect(card.locator(".proj")).to_have_text(str(total))
            expect(card.locator("dd")).to_have_text(
                [str(so_far), f"{so_far / len(PLAYED):.2f}"])

        rows = page.locator("#history-body tr")
        expect(rows).to_have_count(17)  # 16 past seasons and this one
        row = rows.filter(has_text="Projected")
        expect(row).to_have_count(1)
        expect(row).to_contain_text("Connor McDavid")
        expect(row).to_contain_text("2026–27")
        expect(row.locator(".pts")).to_have_text(str(projected(POINTS)))

        self.assert_open_game(page, COMPLETED)
        expect(page.locator("#gl-body")).to_contain_text("Provisional")
        expect(page.locator("#gl-select option")).to_have_count(COMPLETED)
        expect(page.locator("#strip > span")).to_have_count(GAMES)

        chart = page.locator("#pace-chart > svg")
        chart.scroll_into_view_if_needed()
        expect(chart).to_be_visible()
        expect(chart).to_have_attribute(
            "aria-label", re.compile(rf"currently {projected(POINTS)}\b"))
        expect(chart.locator(".result-strip rect")).to_have_count(GAMES)

    def test_page_loads(self):
        self.check_load(self.open_page())

    def test_page_loads_with_reduced_motion(self):
        self.check_load(self.open_page(reduced_motion="reduce"))

    # ---- What if? ----

    def test_slider_arrow_key_and_reset(self):
        page = self.open_page()
        slider = page.locator("#whatif")
        slider.focus()
        slider.press("ArrowRight")
        self.assert_what_if(page, PACE + 0.05)
        page.get_by_role("button", name="Back to his pace").click()
        self.assert_real_pace(page)
        expect(slider).to_have_value(f"{PACE:.2f}")

    def slider_point(self, page, rate):
        """Where the middle of the slider's thumb is, at `rate`."""
        slider = page.locator("#whatif")
        slider.scroll_into_view_if_needed()
        box = slider.bounding_box()
        thumb = 28  # px wide; it stops at the track's ends
        low, high = (float(slider.get_attribute(k)) for k in ("min", "max"))
        x = box["x"] + thumb / 2 + (rate - low) / (high - low) * (box["width"] - thumb)
        return x, box["y"] + box["height"] / 2

    def test_step_after_tapping_the_thumb(self):
        # A tap that doesn't move the thumb must not leave the slider thinking
        # a pointer still has hold of it, or it snaps small steps back.
        page = self.open_page()
        slider = page.locator("#whatif")
        page.mouse.click(*self.slider_point(page, PACE))
        expect(slider).to_have_value(f"{PACE:.2f}")
        self.assert_real_pace(page)
        # Assistive tech sets the value without a key press. The wait stands in
        # for the moment that always passes between the tap and the step.
        slider.evaluate("""async (el, value) => {
            await new Promise(r => setTimeout(r, 50));
            el.value = value;
            el.dispatchEvent(new Event("input", { bubbles: true }));
            el.dispatchEvent(new Event("change", { bubbles: true }));
        }""", f"{PACE + 0.01:.2f}")
        self.assert_what_if(page, PACE + 0.01)

    def test_drag_released_near_his_pace_snaps_to_it(self):
        page = self.open_page()
        slider = page.locator("#whatif")
        page.mouse.move(*self.slider_point(page, PACE))
        page.mouse.down()
        page.mouse.move(*self.slider_point(page, PACE + 0.5), steps=5)
        expect(page.locator("#proj-label")).to_contain_text("If he scores")
        page.mouse.move(*self.slider_point(page, PER_GAME + 0.015), steps=5)
        # Near his pace but not on it, or there would be nothing to snap.
        held = float(slider.input_value())
        self.assertNotEqual(held, PACE)
        self.assertLessEqual(abs(held - PER_GAME), 0.03)
        page.mouse.up()
        expect(slider).to_have_value(f"{PACE:.2f}")
        self.assert_real_pace(page)

    # ---- Next game ----

    def test_next_game_arrows(self):
        page = self.open_page()
        card = page.locator("#next-game")
        earlier = card.get_by_role("button", name="Earlier upcoming game")
        later = card.get_by_role("button", name="Later upcoming game")
        home = card.get_by_role("button", name="Back to the next game")

        def assert_showing(n):
            is_next = n == COMPLETED + 1
            expect(card.locator(".ng-opp")).to_have_text(matchup(n))
            expect(card.locator(".ng-label")).to_have_text(
                f"{'Next game' if is_next else 'Upcoming'} · Game {n}")
            expect(earlier).to_be_enabled(enabled=not is_next)
            expect(home).to_be_enabled(enabled=not is_next)
            expect(later).to_be_enabled(enabled=n != GAMES)
            expect(card.locator("#ng-tiles")).to_be_visible(visible=is_next)

        assert_showing(COMPLETED + 1)
        expect(card.locator(".ng-when")).to_have_text("Tomorrow")
        later.click()
        assert_showing(COMPLETED + 2)
        later.click()
        assert_showing(COMPLETED + 3)
        earlier.click()
        assert_showing(COMPLETED + 2)
        home.click()
        assert_showing(COMPLETED + 1)
        for _ in range(REMAINING - 1):
            later.click()
        assert_showing(GAMES)

    def countdown_seconds(self, page):
        """The time the countdown shows, in seconds."""
        d, h, m, s = (int(t) for t in page.locator("#ng-tiles .v").all_text_contents())
        return ((d * 24 + h) * 60 + m) * 60 + s

    def test_countdown_waits_for_a_hidden_tab(self):
        page = self.open_page(run_clock=True, init_script="""
            window.tabHidden = true;
            Object.defineProperty(document, "hidden", { get: () => window.tabHidden });
            Object.defineProperty(document, "visibilityState",
                { get: () => (window.tabHidden ? "hidden" : "visible") });
        """)
        # From here time moves only when the test says so.
        paused = NOW + timedelta(minutes=5)
        page.clock.pause_at(paused)
        shown = self.countdown_seconds(page)
        page.clock.run_for(5000)
        self.assertEqual(self.countdown_seconds(page), shown, "it ticked in a hidden tab")

        page.evaluate("""() => {
            window.tabHidden = false;
            document.dispatchEvent(new Event("visibilitychange"));
        }""")
        start = datetime.fromisoformat(SEASON["games"][COMPLETED]["start"])
        left = (start - paused).total_seconds() - 5
        self.assertEqual(self.countdown_seconds(page), left)
        page.clock.run_for(3000)
        self.assertEqual(self.countdown_seconds(page), left - 3)

    # ---- Game log ----

    def column(self, page, n):
        """The middle of game n's column in the skyline."""
        box = page.locator("#strip > span").nth(n - 1).bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    def test_skyline(self):
        page = self.open_page()
        page.locator("#strip").scroll_into_view_if_needed()

        page.mouse.click(*self.column(page, MISSED))
        self.assert_open_game(page, MISSED)
        expect(page.locator("#gl-body")).to_contain_text("Did not play")

        page.mouse.move(*self.column(page, 12))
        page.mouse.down()
        page.mouse.move(*self.column(page, 25), steps=5)
        self.assert_open_game(page, 25)
        # On into the upcoming games, in one jump.
        page.mouse.move(*self.column(page, 70))
        self.assert_open_game(page, COMPLETED)
        page.mouse.up()
        self.assert_open_game(page, COMPLETED)

    # ---- History table ----

    def test_history_toggle(self):
        page = self.open_page()
        rows = page.locator("#history-body tr")
        names = page.locator("#history-body .player-link")
        everyone = names.all_text_contents()
        players = set(everyone)
        self.assertLess(len(players), len(everyone))

        page.get_by_role("button", name="Best per player").click()
        expect(rows).to_have_count(len(players))
        self.assertCountEqual(names.all_text_contents(), players)
        expect(rows.filter(has_text="Projected")).to_have_count(1)

        page.get_by_role("button", name="All seasons").click()
        expect(rows).to_have_count(len(everyone))
        self.assertEqual(names.all_text_contents(), everyone)

    def test_season_links(self):
        page = self.open_page()
        rows = page.locator("#history-body tr")
        for row, season in ((rows.first, "1985%E2%80%9386"),
                            (rows.filter(has_text="Projected"), "2026%E2%80%9327")):
            expect(row.locator(".season-link")).to_have_attribute(
                "href", f"https://en.wikipedia.org/wiki/{season}_NHL_season")
        expect(page.locator("#history-body .season-link")).to_have_count(17)

    def test_player_bio(self):
        page = self.open_page()
        bio = page.locator("#bio-tip")
        gretzky = page.locator("#history-body .player-link", has_text="Wayne Gretzky").first
        expect(bio).to_be_hidden()

        gretzky.hover()
        expect(bio).to_be_visible()
        expect(bio).to_contain_text("Wayne Gretzky")
        expect(bio).to_contain_text("St. Louis Blues")
        hhof = bio.get_by_role("link", name="Wayne Gretzky at the Hockey Hall of Fame")
        expect(hhof).to_have_attribute("href", re.compile(r"^https://www\.hhof\.com/.*mem=P199901"))
        expect(gretzky).to_have_attribute("aria-describedby", "bio-tip")
        page.wait_for_function(
            "[...document.querySelectorAll('#bio-tip img')].every(img => img.naturalWidth > 0)")

        # It stays open with the pointer on its link, and closes once that leaves.
        hhof.hover()
        page.wait_for_timeout(400)
        expect(bio).to_be_visible()
        page.mouse.move(0, 0)
        expect(bio).to_be_hidden()

        # McDavid is still playing, so he isn't in the Hall of Fame.
        page.locator("#history-body .player-link", has_text="Connor McDavid").first.hover()
        expect(bio).to_contain_text("Connor McDavid")
        expect(bio.locator(".bio-hof")).to_have_count(0)
        page.mouse.move(0, 0)
        expect(bio).to_be_hidden()

        # By keyboard: Tab from the button before the table.
        page.get_by_role("button", name="Best per player").focus()
        page.keyboard.press("Tab")
        expect(gretzky).to_be_focused()
        expect(bio).to_be_visible()
        # On to the popup's link, back, and through it to the row's season,
        # then the next name.
        page.keyboard.press("Tab")
        expect(hhof).to_be_focused()
        page.keyboard.press("Shift+Tab")
        expect(gretzky).to_be_focused()
        expect(bio).to_be_visible()
        page.keyboard.press("Tab")
        page.keyboard.press("Tab")
        expect(page.locator("#history-body .season-link").first).to_be_focused()
        expect(bio).to_be_hidden()
        page.keyboard.press("Tab")
        second = page.locator("#history-body .player-link").nth(1)
        expect(second).to_be_focused()
        expect(second).to_have_attribute("aria-describedby", "bio-tip")
        # Escape from the link closes the popup and goes back to the name.
        page.keyboard.press("Tab")
        expect(hhof).to_be_focused()
        page.keyboard.press("Escape")
        expect(bio).to_be_hidden()
        expect(second).to_be_focused()
        # The last name's link leads out of the table, not back into it.
        page.locator("#history-body .player-link").last.focus()
        page.keyboard.press("Tab")
        expect(bio.locator(".bio-hof")).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.locator("#history-body .season-link").last).to_be_focused()
        page.keyboard.press("Tab")
        expect(bio).to_be_hidden()
        self.assertFalse(page.evaluate(
            "document.activeElement === document.body || !!document.activeElement.closest('.history')"))

    def test_player_bio_closes_when_the_table_changes(self):
        page = self.open_page()
        bio = page.locator("#bio-tip")
        page.locator("#history-body .player-link", has_text="Phil Esposito").hover()
        expect(bio).to_contain_text("Chicago Blackhawks")
        # Clicked from script, so the pointer doesn't leave the name first.
        page.get_by_role("button", name="Best per player").evaluate("b => b.click()")
        expect(page.locator("#history-body tr")).to_have_count(5)
        expect(page.locator("#history-body [aria-describedby]")).to_have_count(0)


if __name__ == "__main__":
    unittest.main()
