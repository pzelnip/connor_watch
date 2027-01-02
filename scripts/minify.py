#!/usr/bin/env python3
"""Minify a built copy of the site in place: the CSS and JavaScript inside
index.html, and core.js.

Usage: python3 scripts/minify.py DIR   (DIR must contain index.html and core.js)

Run by scripts/build.sh. Comments, whitespace and long local names go; names
at the top level of a script stay, since the page's script uses core.js's.
esbuild does the work, through npx, so this needs Node but nothing is
installed in the project. If anything fails it exits 1 and changes no files.
"""
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ESBUILD = "esbuild@0.28.2"
# The page's own inline blocks. core.js's tag has a src, so it doesn't match.
BLOCK = re.compile(r'(<(style|script)(?: id="[^"]*")?>)(.*?)(</\2>)', re.DOTALL)


def esbuild(sources):
    """Minify {file name: source}, returning the same names with the results."""
    with tempfile.TemporaryDirectory() as tmp:
        src, out = os.path.join(tmp, "src"), os.path.join(tmp, "out")
        os.mkdir(src)
        for name, text in sources.items():
            with open(os.path.join(src, name), "w", encoding="utf-8") as f:
                f.write(text)
        # Run from the repo, where asdf finds .tool-versions. utf8, or each
        # "·" and "–" would become a longer escape.
        subprocess.run(
            ["npx", "--yes", ESBUILD, "--minify", "--charset=utf8", "--log-level=warning",
             f"--outdir={out}", *(os.path.join(src, name) for name in sources)],
            cwd=ROOT, check=True, timeout=120)
        results = {}
        for name in sources:
            with open(os.path.join(out, name), encoding="utf-8") as f:
                results[name] = f.read().strip()
        return results


def inline_blocks(page):
    """The page's inline CSS and JavaScript, as {file name: source}."""
    return {f"block{i}.{'css' if block[2] == 'style' else 'js'}": block[3]
            for i, block in enumerate(BLOCK.finditer(page))}


def minify(page, core, run=esbuild):
    """Return (page, core) minified. run is replaceable for the tests."""
    sources = {"core.js": core, **inline_blocks(page)}
    if len(sources) == 1:
        raise ValueError("no inline <style> or <script> in the page")
    results = run(sources)
    empty = [name for name in sources if not results[name]]
    if empty:
        raise ValueError(f"minified to nothing: {', '.join(empty)}")
    core = results.pop("core.js")
    blocks = iter(results.values())
    return BLOCK.sub(lambda m: m[1] + next(blocks) + m[4], page), core + "\n"


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: minify.py DIR")
    paths = [os.path.join(sys.argv[1], name) for name in ("index.html", "core.js")]
    before = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            before.append(f.read())
    try:
        after = minify(*before)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        sys.exit(f"minify: {e}")
    for path, old, new in zip(paths, before, after, strict=True):
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
        print(f"minify: {os.path.basename(path)} {len(old.encode())} -> {len(new.encode())} bytes")


if __name__ == "__main__":
    main()
