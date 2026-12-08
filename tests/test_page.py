"""Checks on the page's structure that the Node tests can't see."""
import hashlib
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
DEPLOY_YML = os.path.join(ROOT, ".github", "workflows", "deploy.yml")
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


def in_ranges(char, ranges):
    return any(lo <= ord(char) <= hi for lo, hi in ranges)


def parse_sources():
    """SOURCES.md's "### <file>.woff2" sections, as {file: {"url", "sha256", "range"}}."""
    sources = {}
    for section in re.split(r"^### ", read(SOURCES_MD), flags=re.M)[1:]:
        name, _, body = section.partition("\n")
        if not name.endswith(".woff2"):
            continue
        fields = dict(re.findall(r"^- ([\w-]+): (.*)$", body, re.M))
        sources[name] = {
            "url": fields["URL"],
            "sha256": fields["SHA-256"].strip("`"),
            "range": fields["unicode-range"].strip("`"),
        }
    return sources


def font_face_rules(page):
    """Each @font-face rule's declarations, as {property: value}."""
    rules = []
    for body in re.findall(r"@font-face\s*\{([^}]*)\}", page):
        decls = {}
        for decl in body.split(";"):
            prop, sep, value = decl.partition(":")
            if sep:
                decls[prop.strip()] = value.strip()
        rules.append(decls)
    return rules


def font_face_problems(page, sources):
    """What's wrong with the page's @font-face rules, as a list of messages."""
    problems = []
    rules = font_face_rules(page)
    if len(rules) != len(FACES):
        problems.append(f"expected {len(FACES)} @font-face rules, found {len(rules)}")
    seen = []
    required = ["font-family", "font-style", "font-weight", "font-display", "src", "unicode-range"]
    for rule in rules:
        missing = [p for p in required if p not in rule]
        if missing:
            problems.append(f"@font-face {rule} doesn't set {', '.join(missing)}")
            continue
        face = (rule["font-family"].strip("\"'"), int(rule["font-weight"]))
        seen.append(face)
        m = re.fullmatch(r'url\("fonts/([^"]+)"\) format\("woff2"\)', rule["src"])
        if not m:
            problems.append(f"{face}: unexpected src {rule['src']}")
            continue
        name = m.group(1)
        if FACES.get(face) != name:
            problems.append(f"{face}: src is {name}, expected {FACES.get(face)}")
        if not os.path.isfile(os.path.join(FONTS_DIR, name)):
            problems.append(f"{face}: {name} doesn't exist in docs/fonts/")
        if name in sources and (parse_unicode_range(rule["unicode-range"])
                                != parse_unicode_range(sources[name]["range"])):
            problems.append(f"{face}: unicode-range differs from SOURCES.md")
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
        inline = re.search(r"<script>(.*?)</script>", self.page, re.S)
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
        inline = re.search(r"<script>(.*?)</script>", self.page, re.S)
        self.assertIsNotNone(inline, "no inline <script> found")
        script = inline.group(1).strip()
        opener = 'document.addEventListener("DOMContentLoaded", () => {'
        self.assertTrue(script.startswith(opener),
                        "inline script's first statement isn't the DOMContentLoaded handler")
        self.assertTrue(script.endswith("main();\n});"),
                        "the handler doesn't close right after main();")
        self.assertLess(script.index(opener), script.index('typeof Core === "undefined"'))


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
            for lineno, line in enumerate(read(os.path.join(ROOT, rel)).splitlines(), 1):
                for char in sorted(set(line)):
                    if ord(char) > 127 and not all(in_ranges(char, r) for r in ranges):
                        problems.append(f"{rel}:{lineno}: {char!r} (U+{ord(char):04X})")
        self.assertEqual(problems, [], (
            "these characters are outside the fonts' unicode-range (see "
            "docs/fonts/SOURCES.md), so they'd render in a fallback font. "
            "Comments count too: use ASCII there."))


if __name__ == "__main__":
    unittest.main()
