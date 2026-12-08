"""Checks on the page's structure that the Node tests can't see."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX_HTML = os.path.join(ROOT, "docs", "index.html")
DEPLOY_YML = os.path.join(ROOT, ".github", "workflows", "deploy.yml")
CORE_TAG = '<script src="core.js?v=__BUILD__"></script>'


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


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


class DeployTest(unittest.TestCase):
    def test_deploy_stamps_build_placeholder(self):
        # Otherwise the literal placeholder reaches the live site, and browsers
        # could pair a new page with a cached core.js.
        deploy = read(DEPLOY_YML)
        self.assertRegex(deploy, r'sed -i "s\|__BUILD__\|\$\{SHA\}\|g" docs/\*\.html')


if __name__ == "__main__":
    unittest.main()
