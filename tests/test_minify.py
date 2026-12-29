"""Tests for scripts/minify.py, with esbuild faked: the browser smoke test
covers the real thing."""
import importlib.util
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "minify.py")
spec = importlib.util.spec_from_file_location("minify", SCRIPT)
minify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(minify)

PAGE = ('<head><script id="early-fetch"> early </script><style> css </style></head>'
        '<p> kept  as is </p><script src="core.js?v=1" defer></script><script> main </script>')


class MinifyTest(unittest.TestCase):
    def test_replaces_each_block_and_nothing_else(self):
        seen = {}

        def run(sources):
            seen.update(sources)
            # A backslash must not be read as a regex group reference.
            return {name: text.strip().upper() + r"\1" for name, text in sources.items()}

        page, core = minify.minify(PAGE, "core", run)
        self.assertEqual(seen, {"core.js": "core", "block0.js": " early ",
                                "block1.css": " css ", "block2.js": " main "})
        self.assertEqual(core, "CORE\\1\n")
        self.assertEqual(page, PAGE.replace(" early ", "EARLY\\1").replace(" css ", "CSS\\1")
                         .replace(" main ", "MAIN\\1"))

    def test_finds_all_of_the_real_pages_blocks(self):
        with open(os.path.join(ROOT, "docs", "index.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertEqual([m[2] for m in minify.BLOCK.finditer(page)],
                         ["script", "style", "script"])

    def test_refuses_empty_output(self):
        with self.assertRaisesRegex(ValueError, "block1.css"):
            minify.minify(PAGE, "core", lambda s: {**s, "block1.css": ""})

    def test_refuses_a_page_without_blocks(self):
        with self.assertRaises(ValueError):
            minify.minify("<p>", "core", dict)


class FailureTest(unittest.TestCase):
    def test_build_carries_on_unminified_if_npx_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            site, bin_ = os.path.join(tmp, "site"), os.path.join(tmp, "bin")
            os.mkdir(site)
            os.mkdir(bin_)
            for name in ("index.html", "core.js", "games.json"):
                with open(os.path.join(ROOT, "docs", name), encoding="utf-8") as src, \
                        open(os.path.join(site, name), "w", encoding="utf-8") as dst:
                    dst.write(src.read())
            npx = os.path.join(bin_, "npx")
            with open(npx, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\nexit 1\n")
            os.chmod(npx, 0o755)
            result = subprocess.run(
                [os.path.join(ROOT, "scripts", "build.sh"), site],
                env={**os.environ, "PATH": bin_ + os.pathsep + os.environ["PATH"]},
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("::warning::", result.stdout)
            with open(os.path.join(site, "core.js"), encoding="utf-8") as built, \
                    open(os.path.join(ROOT, "docs", "core.js"), encoding="utf-8") as source:
                self.assertEqual(built.read(), source.read())
            with open(os.path.join(site, "index.html"), encoding="utf-8") as f:
                page = f.read()
            self.assertIn("  async function main() {", page)
            self.assertNotIn("__BUILD__", page)


if __name__ == "__main__":
    unittest.main()
