"""Tests that .tool-versions and pyproject.toml pin the same Python."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class PythonVersionTest(unittest.TestCase):
    # Regular expressions rather than tomllib, so this runs on Pythons older
    # than 3.11 too.
    def test_pyproject_pins_the_tool_versions_python(self):
        tool = re.search(r"^python\s+(\S+)\s*$", read(".tool-versions"), re.MULTILINE)
        self.assertIsNotNone(tool, "no python line in .tool-versions")
        pin = re.search(r'^requires-python\s*=\s*"([^"]*)"', read("pyproject.toml"), re.MULTILINE)
        self.assertIsNotNone(pin, "no requires-python in pyproject.toml")
        self.assertEqual(
            pin.group(1), "==" + tool.group(1),
            "pyproject.toml's requires-python must be == the python version in "
            ".tool-versions: change both files together")


if __name__ == "__main__":
    unittest.main()
