"""Checks on the page's structure that the Node tests can't see."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
INDEX_HTML = os.path.join(DOCS, "index.html")
CORE_JS = os.path.join(DOCS, "core.js")
DEPLOY_YML = os.path.join(ROOT, ".github", "workflows", "deploy.yml")
TESTS_YML = os.path.join(ROOT, ".github", "workflows", "tests.yml")
BUILD_SH = os.path.join(ROOT, "scripts", "build.sh")
CORE_TAG = '<script src="core.js?v=__BUILD__" defer></script>'
FONTS_DIR = os.path.join(ROOT, "docs", "fonts")
SOURCES_MD = os.path.join(FONTS_DIR, "SOURCES.md")
# (family, weight) -> file, for every face the CSS uses.
FACES = {
    ("Bebas Neue", 400): "bebas-neue-400.woff2",
    ("Barlow", 400): "barlow-400.woff2",
    ("Barlow", 600): "barlow-600.woff2",
    ("Barlow", 700): "barlow-700.woff2",
    ("Barlow Condensed", 600): "barlow-condensed-600.woff2",
    ("Barlow Condensed", 700): "barlow-condensed-700.woff2",
}
FAMILIES = {family for family, _ in FACES}
LICENSES = {"bebas-neue-OFL.txt", "barlow-OFL.txt", "barlow-condensed-OFL.txt"}
# Files whose text ends up in the page, so must be covered by the fonts.
PAGE_SOURCES = ["docs/index.html", "docs/core.js", "prerender.py"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def parse_unicode_range(value):
    """Turn "U+0000-00FF, U+0131" into [(0x0, 0xFF), (0x131, 0x131)]."""
    ranges = []
    for entry in value.split(","):
        m = re.fullmatch(r"\s*U\+([0-9A-Fa-f]{1,6})(?:-([0-9A-Fa-f]{1,6}))?\s*", entry)
        if not m:
            raise ValueError(f"can't parse unicode-range entry {entry!r}")
        lo = int(m.group(1), 16)
        hi = int(m.group(2), 16) if m.group(2) else lo
        if hi < lo:
            raise ValueError(f"backwards unicode-range entry {entry!r}")
        ranges.append((lo, hi))
    return ranges


def first_match(pattern, lines):
    """The index of the first line that starts with a match for pattern."""
    return next(i for i, line in enumerate(lines) if re.match(pattern, line))


def in_ranges(char, ranges):
    return any(lo <= ord(char) <= hi for lo, hi in ranges)


def is_covered(char, ranges):
    """Whether char is ASCII, or in every one of the fonts' ranges."""
    return ord(char) <= 127 or all(in_ranges(char, r) for r in ranges)


def uncovered_characters(rel, ranges):
    """Where file rel uses characters the fonts don't have, as messages."""
    problems = []
    for lineno, line in enumerate(read(os.path.join(ROOT, rel)).splitlines(), 1):
        for char in sorted(set(line)):
            if not is_covered(char, ranges):
                problems.append(f"{rel}:{lineno}: {char!r} (U+{ord(char):04X})")
    return problems


def parse_sources():
    """SOURCES.md's "### <file>.woff2" sections, as {file: {"url", "sha256", "range"}}."""
    sources = {}
    for section in re.split(r"^### ", read(SOURCES_MD), flags=re.MULTILINE)[1:]:
        name, _, body = section.partition("\n")
        if not name.endswith(".woff2"):
            continue
        fields = dict(re.findall(r"^- ([\w-]+): (.*)$", body, re.MULTILINE))
        sources[name] = {
            "url": fields["URL"],
            "sha256": fields["SHA-256"].strip("`"),
            "range": fields["unicode-range"].strip("`"),
        }
    return sources


def font_face_rules(page, local=False):
    """The declarations of each @font-face rule for our own font files, or
    with local=True, each one for a stand-in, as {property: value}."""
    rules = []
    for body in re.findall(r"@font-face\s*\{([^}]*)\}", page):
        decls = {}
        for decl in body.split(";"):
            prop, sep, value = decl.partition(":")
            if sep:
                decls[prop.strip()] = value.strip()
        if decls.get("src", "").startswith("local(") == local:
            rules.append(decls)
    return rules


def stand_in_rules(page):
    """The @font-face rules for the fonts' stand-ins, by (family, weight)."""
    return {(r["font-family"].strip('"'), int(r["font-weight"])): r
            for r in font_face_rules(page, local=True)}


def missing_properties(rule):
    required = ["font-family", "font-style", "font-weight", "font-display", "src", "unicode-range"]
    return [p for p in required if p not in rule]


def font_file_problems(face, name, unicode_range, sources):
    """What's wrong with the file a face's rule loads."""
    problems = []
    if FACES.get(face) != name:
        problems.append(f"{face}: src is {name}, expected {FACES.get(face)}")
    if not os.path.isfile(os.path.join(FONTS_DIR, name)):
        problems.append(f"{face}: {name} doesn't exist in docs/fonts/")
    if name in sources and (parse_unicode_range(unicode_range)
                            != parse_unicode_range(sources[name]["range"])):
        problems.append(f"{face}: unicode-range differs from SOURCES.md")
    return problems


def src_problems(face, rule, sources):
    m = re.fullmatch(r'url\("fonts/([^"]+)"\) format\("woff2"\)', rule["src"])
    if not m:
        return [f"{face}: unexpected src {rule['src']}"]
    return font_file_problems(face, m.group(1), rule["unicode-range"], sources)


def font_face_problems(page, sources):
    """What's wrong with the page's @font-face rules, as a list of messages."""
    problems = []
    rules = font_face_rules(page)
    if len(rules) != len(FACES):
        problems.append(f"expected {len(FACES)} @font-face rules, found {len(rules)}")
    seen = []
    for rule in rules:
        missing = missing_properties(rule)
        if missing:
            problems.append(f"@font-face {rule} doesn't set {', '.join(missing)}")
            continue
        face = (rule["font-family"].strip("\"'"), int(rule["font-weight"]))
        seen.append(face)
        problems += src_problems(face, rule, sources)
    if sorted(seen) != sorted(FACES):
        problems.append(f"faces are {sorted(seen)}, expected {sorted(FACES)}")
    return problems


class CoreScriptTest(unittest.TestCase):
    """The Node tests load core.js directly, so they'd still pass if the page
    stopped loading it."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def test_loads_core_js_once(self):
        self.assertEqual(self.page.count(CORE_TAG), 1)
        self.assertEqual(len(re.findall(r"<script[^>]*\bsrc=[^>]*core\.js", self.page)), 1)

    def test_core_js_before_inline_script(self):
        inline = re.search(r"<script>", self.page)
        self.assertIsNotNone(inline, "no inline <script> found")
        self.assertLess(self.page.index(CORE_TAG), inline.start())

    def test_core_js_exists(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "docs", "core.js")))

    def test_says_so_if_core_js_doesnt_load(self):
        # Without the check, the first use of Core throws and the page is left
        # half drawn with no explanation.
        inline = re.search(r"<script>(.*?)</script>", self.page, re.DOTALL)
        self.assertIsNotNone(inline, "no inline <script> found")
        script = inline.group(1)
        unpack = script.find("= Core;")
        self.assertNotEqual(unpack, -1, "inline script doesn't unpack Core")
        for text in ['typeof Core === "undefined"', "Couldn\\'t load core.js"]:
            with self.subTest(text=text):
                pos = script.find(text)
                self.assertTrue(0 <= pos < unpack, f"{text!r} isn't before '= Core;'")
        # The message goes in the hero note, so it must exist by then.
        self.assertLess(self.page.index('id="hero-note"'), inline.start())

    def test_inline_script_waits_for_deferred_core_js(self):
        # core.js is deferred so it doesn't block rendering, and deferred
        # scripts only run just before DOMContentLoaded. So the inline script
        # must do nothing before then: its first statement registers the
        # handler, and everything else (the Core check included) is inside it.
        inline = re.search(r"<script>(.*?)</script>", self.page, re.DOTALL)
        self.assertIsNotNone(inline, "no inline <script> found")
        script = inline.group(1).strip()
        opener = 'document.addEventListener("DOMContentLoaded", () => {'
        self.assertTrue(script.startswith(opener),
                        "inline script's first statement isn't the DOMContentLoaded handler")
        self.assertTrue(script.endswith("main();\n});"),
                        "the handler doesn't close right after main();")
        self.assertLess(script.index(opener), script.index('typeof Core === "undefined"'))


class EarlyFetchTest(unittest.TestCase):
    """games.json is requested from the <head>, so it downloads alongside
    core.js instead of after it."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def test_head_starts_the_fetch(self):
        head = self.page[:self.page.index("</head>")]
        script = re.search(r'<script id="early-fetch">(.*?)</script>', head, re.DOTALL)
        self.assertIsNotNone(script, "no early-fetch script in <head>")
        # no-cache, or a returning visitor could see data up to 10 minutes old.
        self.assertIn('window.gamesResponse = fetch("games.json", { cache: "no-cache" });',
                      script.group(1))
        # An inline script waits for any stylesheet before it.
        self.assertLess(script.start(), head.index("<style>"))

    def test_main_uses_it(self):
        main = function_source(self.page, "main")
        self.assertIn("await window.gamesResponse", main)
        self.assertNotIn("fetch(", main)

    def test_not_a_preload(self):
        # A preload ignores no-cache: stale data in Chrome, two requests in
        # Firefox and Safari.
        for tag in re.findall(r'<link\b[^>]*\brel="preload"[^>]*>', self.page):
            self.assertNotIn("games.json", tag)


class DeployTest(unittest.TestCase):
    def test_deploy_stamps_build_placeholder(self):
        # Otherwise the literal placeholder reaches the live site, and browsers
        # could pair a new page with a cached core.js.
        build = read(BUILD_SH)
        self.assertIn('"s|__BUILD__|${SHA}|g"', build)
        self.assertIn('"s|__GIT_SHA__|${LINK}|g"', build)
        self.assertIn('prerender.py', build)

    def test_deploy_runs_build_script(self):
        # Deploy and `make preview` must apply the same transforms.
        self.assertRegex(read(DEPLOY_YML), r"run: scripts/build\.sh docs\b")

    def test_deploy_waits_for_smoke_test(self):
        deploy = read(DEPLOY_YML)
        self.assertIn("uses: ./.github/workflows/smoke.yml", deploy)
        job = deploy.split("\n  build-and-deploy:\n")[1].split("\n    steps:")[0]
        self.assertRegex(job, r"needs: \[.*\bsmoke\b.*\]")
        self.assertIn("needs.smoke.result == 'success'", job)
        # `!cancelled()` stops a failed job from skipping this one by itself.
        self.assertIn("needs.tests.result == 'success'", job)

    def test_smoke_test_paths_agree(self):
        # smoke.yml's own paths are for branches; deploy.yml decides on main.
        page = re.search(r'PAGE="([^"]+)"', read(DEPLOY_YML)).group(1).split()
        smoke = read(os.path.join(ROOT, ".github", "workflows", "smoke.yml"))
        paths = re.search(r"    paths:\n((?:      - .*\n)+)", smoke).group(1)
        paths = [p.strip()[2:].strip('"') for p in paths.splitlines()]
        self.assertEqual([p.replace("**", "").replace("!", ":!", 1) for p in paths], page)

    def notify_script(self):
        """The run: script of the Slack notify step, as a list of lines."""
        m = re.search(r"- name: Notify Slack.*?\n        run: \|\n(.*?)(?=\n\S|\n    \S|\Z)",
                      read(DEPLOY_YML), re.DOTALL)
        self.assertIsNotNone(m, "no Notify Slack step with a run: | script")
        return [line.strip() for line in m.group(1).splitlines()]

    def test_notify_skips_without_webhook(self):
        # Otherwise curl fails on the empty URL and the run shows red even
        # though the deploy succeeded (e.g. on a fork).
        lines = self.notify_script()
        guard = first_match(r'\[ -n "\$SLACK_WEBHOOK_URL" \] \|\|.*exit 0', lines)
        jq = first_match(r".*jq ", lines)
        curl = first_match(r"curl ", lines)
        self.assertLess(guard, jq)
        self.assertLess(guard, curl)

    def test_notify_curl_has_timeout(self):
        curl = [line for line in self.notify_script() if line.startswith("curl ")]
        self.assertEqual(len(curl), 1)
        self.assertIn(" -m 20 ", curl[0])

    def test_headline_skips_merges_and_commits_already_on_main(self):
        m = re.search(r"        id: headline\n.*?        run: \|\n(.*?)\n\n",
                      read(DEPLOY_YML), re.DOTALL)
        self.assertIsNotNone(m, "no headline step with a run: | script")
        with tempfile.TemporaryDirectory() as repo:
            env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                   "GITHUB_OUTPUT": os.path.join(repo, "output")}
            for role in ("AUTHOR", "COMMITTER"):
                env.update({f"GIT_{role}_NAME": "t", f"GIT_{role}_EMAIL": "t@example.invalid"})

            def git(*args, day=1):
                date = f"2026-01-0{day}T00:00:00Z"
                return subprocess.run(
                    ["git", *args], cwd=repo, check=True, capture_output=True, text=True,
                    env={**env, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
                ).stdout.strip()

            def headline(before, sha):
                open(env["GITHUB_OUTPUT"], "w").close()
                subprocess.run(["bash", "-e", "-c", m.group(1)], cwd=repo, check=True,
                               capture_output=True,
                               env={**env, "BEFORE": before, "GITHUB_SHA": sha})
                return read(env["GITHUB_OUTPUT"])

            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "Base")
            git("switch", "-q", "-c", "work")
            git("commit", "-q", "--allow-empty", "-m", "Real change\n\nBody.", day=2)
            work = git("rev-parse", "HEAD")
            git("switch", "-q", "main")
            # Newer than the real change, but already on main before the push.
            git("commit", "-q", "--allow-empty", "-m", "Update game data", day=3)
            before = git("rev-parse", "HEAD")
            git("switch", "-q", "work")
            git("merge", "-q", "--no-ff", "-m", "Merge main", "main", day=4)
            merge = git("rev-parse", "HEAD")

            self.assertEqual(headline(before, merge), "headline=Real change\n")
            # Only a merge is new, a manual run, and a dropped or zero commit.
            self.assertEqual(headline("", merge), "headline=\n")
            self.assertEqual(headline("0" * 40, merge), "headline=\n")
            git("switch", "-q", "--detach", before)
            git("merge", "-q", "--no-ff", "-m", "Merge work", work, day=5)
            only_merge = git("rev-parse", "HEAD")
            self.assertEqual(headline(merge, only_merge), "headline=\n")

    def notify_text(self, commit_message):
        """The Slack text the notify step posts, with curl faked."""
        script = 'curl() { printf "%s" "$PAYLOAD"; }\n' + "\n".join(self.notify_script())
        env = {**os.environ, "SLACK_WEBHOOK_URL": "http://example.invalid",
               "STATUS": "success", "DEPLOY_RESULT": "success", "SLACK_USER_ID": "",
               "RUN_URL": "http://run.invalid", "SITE_URL": "http://site.invalid",
               "GITHUB_REPOSITORY": "me/repo", "GITHUB_SHA": "0123456789abcdef",
               "COMMIT_MESSAGE": commit_message}
        out = subprocess.run(["bash", "-e", "-c", script], env=env, check=True,
                             capture_output=True, text=True).stdout
        return json.loads(out)["text"]

    @unittest.skipUnless(shutil.which("jq"), "jq not available")
    def test_notify_quotes_commit_headline(self):
        text = self.notify_text('Fix <b> & "$(echo x)"\n\nThe body.')
        self.assertEqual(text.split("\n")[1:], ['> Fix &lt;b&gt; &amp; "$(echo x)"'])

    @unittest.skipUnless(shutil.which("jq"), "jq not available")
    def test_notify_without_commit_message(self):
        # A manual run has no head commit.
        self.assertNotIn("\n", self.notify_text(""))


def section(page, id_):
    """The inner HTML of the page's <section id="id_">."""
    m = re.search(rf'<section\b[^>]*\bid="{id_}"[^>]*>(.*?)</section>', page, re.DOTALL)
    if not m:
        raise AssertionError(f'no <section id="{id_}"> in the page')
    return m.group(1)


def function_source(page, name, indent=2):
    """The source of a function in the inline script: a top-level one by
    default, or a nested one indented by `indent` spaces."""
    pad = " " * indent
    m = re.search(rf"\n{pad}(?:async )?function {name}\(.*?\n{pad}\}}\n", page, re.DOTALL)
    if not m:
        raise AssertionError(f"no function {name}() in the page")
    return m.group(0)


def tags(html_text, tag):
    return re.findall(rf"<{tag}>(.*?)</{tag}>", html_text)


class TestsWorkflowTest(unittest.TestCase):
    def test_ci_runs_run_tests_sh(self):
        # One test runner for local runs and CI, so they can't drift apart.
        self.assertRegex(read(TESTS_YML),
                         r"run: ALL_TZ=1 REQUIRE_NODE=1 \./run_tests\.sh\b")

    def test_ci_has_no_copy_of_the_runner(self):
        workflow = read(TESTS_YML)
        self.assertNotIn("unittest discover", workflow)
        self.assertNotIn("node --test", workflow)


class PlaceholderTest(unittest.TestCase):
    """index.html holds placeholder cards where the script later writes the
    real ones, so the page doesn't shift when games.json loads. The labels
    must be the ones the script writes, or the placeholder is a different
    size and the text visibly changes."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def test_values_are_dashes(self):
        for id_ in ("cards", "streaks", "halfway"):
            with self.subTest(id=id_):
                values = tags(section(self.page, id_), "dd")
                self.assertTrue(values)
                self.assertEqual(set(values), {"–"})

    def test_cards(self):
        html_text = section(self.page, "cards")
        titles = re.findall(r'card\("(\w+)", ', function_source(self.page, "main"))
        self.assertEqual(tags(html_text, "h2"), titles)
        self.assertEqual(titles, ["Goals", "Assists", "Points"])
        script_dts = tags(function_source(self.page, "card"), "dt")
        self.assertEqual(tags(html_text, "dt"), script_dts * len(titles))

    def test_streaks(self):
        html_text = section(self.page, "streaks")
        script = function_source(self.page, "renderStreaks")
        self.assertEqual(tags(html_text, "h2"), tags(script, "h2"))
        # The placeholders show the usual case: a streak in each card.
        current, best = re.findall(r'<div class="card">(.*?)</div>\n', html_text)
        self.assertEqual(tags(current, "dt"), ["Started", "Points in streak"])
        self.assertEqual(tags(best, "dt"), ["Games", "Points in streak"])
        for label in tags(html_text, "dt"):
            with self.subTest(label=label):
                self.assertIn(f"<dt>{label}</dt>", script)

    def test_halfway(self):
        html_text = section(self.page, "halfway")
        script = function_source(self.page, "renderHalfway")
        self.assertEqual(tags(html_text, "h2"), tags(script, "h2"))
        self.assertEqual(tags(html_text, "dt"), tags(script, "dt"))
        self.assertIn('<div class="hw-when">After game 42</div>', html_text)
        self.assertIn('<div class="hw-when">After game ${HALFWAY} · ', script)
        self.assertIn("const SEASON_GAMES = 84;", self.page)
        self.assertIn("const HALFWAY = SEASON_GAMES / 2;", self.page)
        self.assertIn('<p class="hw-note">', html_text)
        self.assertIn('<p class="hw-note">', script)

    def test_halfway_hidden_until_prerender_shows_it(self):
        # prerender.py removes `hidden` from game 42 on; see test_prerender.py.
        self.assertIn('<section class="card halfway" id="halfway" hidden>', self.page)

    def test_next_game(self):
        # Shown from the start (not `hidden`), never prerendered.
        self.assertIn('<section class="card next-game" id="next-game">', self.page)
        html_text = section(self.page, "next-game")
        script = function_source(self.page, "showUpcoming")
        self.assertIn('<div class="ng-label">Next game</div>', html_text)
        self.assertIn('<div class="ng-label">${label} · Game ${g.game_num}</div>', script)
        self.assertIn('const label = upcomingIdx === 0 ? "Next game" : "Upcoming";', script)
        for id_ in ("ng-prev", "ng-home", "ng-next"):
            with self.subTest(id_=id_):
                self.assertIn(f'id="{id_}"', html_text)
                self.assertIn(f'getElementById("{id_}")', script)
        for cls in ("ng-opp", "gl-meta"):
            with self.subTest(cls=cls):
                self.assertIn(f'<div class="{cls}">–</div>', html_text)
                self.assertIn(f'<div class="{cls}">', script)

    def test_cleared_when_there_is_no_data(self):
        # main() stops early if games.json fails or the season hasn't
        # started; the placeholders mustn't stay on the page then.
        main = function_source(self.page, "main")
        before_cards = main[:main.index('getElementById("cards").innerHTML')]
        self.assertEqual(before_cards.count("return;"), 3)
        self.assertEqual(before_cards.count("clearPlaceholders(); return;")
                         + before_cards.count("clearPlaceholders();\n      return;"), 3)


class DataWatcherTest(unittest.TestCase):
    """A tab left open reloads when games.json changes; see startDataWatcher."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def test_main_keeps_the_response_text(self):
        main = function_source(self.page, "main")
        self.assertIn(".text()", main)
        self.assertNotIn("resp.json()", main)

    def test_watcher_starts_once_after_every_early_return(self):
        main = function_source(self.page, "main")
        self.assertEqual(main.count("startDataWatcher()"), 1)
        self.assertGreater(main.index("startDataWatcher()"),
                           main.index('getElementById("cards").innerHTML'))

    def test_check_reloads(self):
        self.assertIn("location.reload()", function_source(self.page, "checkForNewData"))

    def test_watcher_triggers(self):
        watcher = function_source(self.page, "startDataWatcher")
        for text in ['"visibilitychange"', "setInterval", "document.hidden"]:
            with self.subTest(text=text):
                self.assertIn(text, watcher)


class AnnounceTest(unittest.TestCase):
    """The chart and the arrow buttons change content a screen reader doesn't
    hear, so user actions on them go through announce()'s live region."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def test_one_polite_hidden_live_region(self):
        regions = re.findall(r'<[^>]*\brole="status"[^>]*>', self.page)
        self.assertEqual(len(regions), 1, regions)
        self.assertIn('aria-live="polite"', regions[0])
        self.assertRegex(regions[0], r'\bclass="visually-hidden"')

    def test_announce_defined_once_at_top_level(self):
        self.assertEqual(self.page.count("function announce("), 1)
        function_source(self.page, "announce")  # top level, so not in draw()
        self.assertNotIn("function announce(", function_source(self.page, "renderPaceChart"))

    def test_chart_announces_only_from_the_keyboard(self):
        # showAt runs on hover too, so it never announces by itself.
        self.assertNotIn("announce(", function_source(self.page, "showAt", indent=6))
        self.assertIn("announce(showAt(", function_source(self.page, "renderPaceChart"))

    def test_arrow_buttons_announce(self):
        for name in ("renderNextGame", "setupGameLog"):
            with self.subTest(name=name):
                self.assertIn("announce(", function_source(self.page, name))


class LogoTest(unittest.TestCase):
    """The page builds logo paths from data, so a typo or a new franchise
    would otherwise ship as a broken image. games.json's opponents aren't
    checked here: a new one would block every hourly data deploy, and the
    page already falls back to the alt text."""

    def setUp(self):
        self.page = read(INDEX_HTML)

    def missing(self, paths):
        return [p for p in paths if not os.path.isfile(os.path.join(DOCS, p))]

    def test_every_team_has_a_logo(self):
        block = re.search(r"\bconst TEAMS = \{(.*?)\};", read(CORE_JS), re.DOTALL)
        self.assertIsNotNone(block, "no `const TEAMS = { ... };` in core.js")
        teams = re.findall(r"\b([A-Z]{3}): \"", block.group(1))
        self.assertGreaterEqual(len(teams), 32)
        self.assertEqual(self.missing(f"logos/{t}_dark.svg" for t in teams), [])

    def test_every_history_row_has_a_logo(self):
        block = re.search(r"\bconst HISTORY = \[(.*?)\];", self.page, re.DOTALL)
        self.assertIsNotNone(block, "no `const HISTORY = [ ... ];` in index.html")
        logos = re.findall(r'\blogo: "([^"]+)"', block.group(1))
        self.assertEqual(len(logos), 16)  # the "Top 16" its comment names
        self.assertEqual(self.missing(f"logos/{logo}_dark.svg" for logo in logos), [])

    def test_every_history_player_has_a_bio(self):
        history = re.search(r"\bconst HISTORY = \[(.*?)\];", self.page, re.DOTALL).group(1)
        names = set(re.findall(r'\bplayer: "([^"]+)"', history))
        block = re.search(r"\bconst PLAYERS = \{(.*?)\n  \};", self.page, re.DOTALL)
        self.assertIsNotNone(block, "no `const PLAYERS = { ... };` in index.html")
        self.assertEqual(set(re.findall(r'^    "([^"]+)": \{', block.group(1), re.MULTILINE)), names)
        photos = re.findall(r'\bphoto: "([^"]+)"', block.group(1))
        self.assertEqual(len(photos), len(names))
        self.assertEqual(self.missing([*photos, "logos/HHOF.svg"]), [])

    def test_icons_exist(self):
        links = re.findall(r'<link\b[^>]*\brel="(?:icon|apple-touch-icon)"[^>]*>', self.page)
        hrefs = [re.search(r'\bhref="([^"]+)"', tag).group(1) for tag in links]
        self.assertEqual(len(hrefs), 3, links)
        local = [h for h in hrefs if not re.match(r"[a-z]+:", h)]
        self.assertEqual(self.missing(local), [])


class UnicodeRangeParseTest(unittest.TestCase):
    def test_single_points_and_ranges(self):
        self.assertEqual(parse_unicode_range("U+0000-00FF, U+0131,U+2000-206F"),
                         [(0x0, 0xFF), (0x131, 0x131), (0x2000, 0x206F)])

    def test_rejects_what_it_doesnt_understand(self):
        for bad in ["U+4??", "0000-00FF", "U+00FF-0000", ""]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_unicode_range(bad)


class FontsTest(unittest.TestCase):
    """The fonts are self-hosted from docs/fonts/; see docs/fonts/SOURCES.md."""

    def setUp(self):
        self.page = read(INDEX_HTML)
        self.sources = parse_sources()

    def test_nothing_from_google(self):
        self.assertNotIn("fonts.googleapis.com", self.page)
        self.assertNotIn("fonts.gstatic.com", self.page)

    def test_font_faces(self):
        self.assertEqual(font_face_problems(self.page, self.sources), [])

    def test_missing_face_is_caught(self):
        # Drop the Barlow 600 rule: the checks above must notice.
        rule = re.search(r'@font-face\s*\{[^}]*"fonts/barlow-600\.woff2"[^}]*\}\s*', self.page)
        self.assertIsNotNone(rule)
        page = self.page[:rule.start()] + self.page[rule.end():]
        self.assertNotEqual(font_face_problems(page, self.sources), [])

    def assertResized(self, rule):
        """The rule sets each property that fits a stand-in to its font."""
        for prop in ("size-adjust", "ascent-override", "descent-override"):
            self.assertRegex(rule.get(prop, ""), r"^[\d.]+%$")

    def test_each_face_has_stand_ins(self):
        # Without them the text moves when the fonts load.
        rules = stand_in_rules(self.page)
        self.assertEqual(set(rules), {(f"{family} {base}", weight) for family, weight in FACES
                                      for base in ("Arial", "Roboto")})
        for face, rule in rules.items():
            with self.subTest(face=face):
                self.assertResized(rule)
        for family in FAMILIES:
            self.assertIn(f': "{family}", "{family} Arial", "{family} Roboto", ', self.page)

    def test_font_files(self):
        files = set(os.listdir(FONTS_DIR))
        self.assertEqual({f for f in files if f.endswith(".woff2")}, set(FACES.values()))
        self.assertEqual({f for f in files if f.endswith("-OFL.txt")}, LICENSES)

    def test_sources_lists_each_font_with_its_checksum(self):
        self.assertEqual(set(self.sources), set(FACES.values()))
        for name, source in self.sources.items():
            with self.subTest(name=name):
                self.assertRegex(source["url"], r"^https://fonts\.gstatic\.com/s/[a-z]+/v\d+/")
                with open(os.path.join(FONTS_DIR, name), "rb") as f:
                    self.assertEqual(hashlib.sha256(f.read()).hexdigest(), source["sha256"])

    def test_preload(self):
        preloads = re.findall(r'<link\b[^>]*\brel="preload"[^>]*>', self.page)
        fonts = [tag for tag in preloads if 'as="font"' in tag]
        self.assertEqual(len(fonts), 1, preloads)
        tag = fonts[0]
        href = re.search(r'\bhref="fonts/([^"]+)"', tag)
        self.assertIsNotNone(href, tag)
        self.assertIn(href.group(1), FACES.values())
        # Without crossorigin the browser fetches the font a second time.
        self.assertRegex(tag, r"\scrossorigin[\s>]")

    def test_page_characters_are_in_the_fonts(self):
        ranges = [parse_unicode_range(s["range"]) for s in self.sources.values()]
        self.assertEqual(len(ranges), len(FACES))
        problems = []
        for rel in PAGE_SOURCES:
            problems += uncovered_characters(rel, ranges)
        self.assertEqual(problems, [], (
            "these characters are outside the fonts' unicode-range (see "
            "docs/fonts/SOURCES.md), so they'd render in a fallback font. "
            "Add them to CHARS in scripts/fetch_fonts.sh if the page needs them. "
            "Comments count too: use ASCII there."))


if __name__ == "__main__":
    unittest.main()
