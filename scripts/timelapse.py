#!/usr/bin/env python3
"""Make a time-lapse video of the site as it changed over its git history.

    make timelapse            (or: uv run --no-project --with playwright
                               --with imageio-ffmpeg --with pillow
                               scripts/timelapse.py)

For every first-parent commit that changed the served site (not just
games.json, and not an "update game data" commit), it serves that commit's
copy of the site with its own games.json, takes a full-page screenshot, and
then renders an MP4 that scrolls through the versions in turn, each
captioned with its number (v1, v2, ...) and commit date, crossfading
between them. Neighbouring versions often look alike, so it shows only every
third one (--every N to change that; the latest is always shown).

Screenshots are cached in .timelapse/shots/<sha>.png, so a rerun only
captures commits it hasn't seen and then re-renders the whole video. Pass
--recapture to take every screenshot again.
"""
import argparse
import datetime as dt
import functools
import http.server
import io
import os
import re
import subprocess
import tarfile
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".timelapse")
SHOTS = os.path.join(CACHE, "shots")

# Video shape and timing. Each commit gets HOLD_TOP + SCROLL + HOLD_BOTTOM
# seconds, whatever its page's length, so a long page scrolls faster. FADE
# seconds of crossfade, from the bottom of one version to the top of the
# next, go between them.
WIDTH, HEIGHT = 1920, 1080
FPS = 30
HOLD_TOP = 1.2
SCROLL = 4.0
HOLD_BOTTOM = 0.8
FADE = 0.8
# Each version is captioned with its number in the video and its commit
# date, in the site's own condensed face (or Pillow's default without it).
CAPTION_FONT = os.path.join(ROOT, "docs", "fonts", "barlow-condensed-700.woff2")
CAPTION_SIZE = 46
CAPTION_ACCENT = (255, 106, 19)
# Most neighbouring versions look alike, so by default the video shows every
# EVERY-th one (always with the first and the last).
EVERY = 3

# The browser viewport. At SCALE it's WIDTH x HEIGHT device pixels.
VIEWPORT = {"width": 1280, "height": 720}
SCALE = WIDTH / VIEWPORT["width"]

# Subjects of commits that only refresh the data, whatever files they touch.
DATA_SUBJECT = re.compile(r"update game data", re.IGNORECASE)
# The empty tree, to diff a root commit against.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def is_site_file(path):
    """Whether a change to `path` can change how the site looks.

    The site was at the repo root until it moved into docs/. games.json is
    excluded: a data-only change isn't a new version of the site.
    """
    if path in ("games.json", "docs/games.json"):
        return False
    if path.startswith(("docs/", "logos/", "favicon")):
        return True
    # A page, style sheet or script at the root, from before the move.
    return "/" not in path and path.endswith((".html", ".css", ".js"))


def wanted(subject, changed_files):
    """Whether a commit gets a segment in the video."""
    if DATA_SUBJECT.search(subject):
        return False
    return any(is_site_file(p) for p in changed_files)


def sample(commits, every):
    """Every `every`-th commit, from the first, always ending with the last."""
    picked = commits[::every]
    if commits and picked[-1] != commits[-1]:
        picked.append(commits[-1])
    return picked


def git(*args, binary=False):
    out = subprocess.run(["git", "-C", ROOT, *args], check=True,
                         capture_output=True).stdout
    return out if binary else out.decode()


def select_commits(ref):
    """The commits to show, oldest first, as (sha, ISO date, subject)."""
    log = git("log", "--first-parent", "--reverse",
              "--format=%H%x09%P%x09%cI%x09%s", ref)
    commits = []
    for line in log.splitlines():
        sha, parents, date, subject = line.split("\t", 3)
        parent = parents.split()[0] if parents else EMPTY_TREE
        changed = git("diff", "--name-only", parent, sha).split()
        if wanted(subject, changed):
            commits.append((sha, date, subject))
    return commits


def extract_site(sha, dest):
    """Write the commit's site into dest, ready to serve, and return dest."""
    archive = git("archive", "--format=tar", sha, binary=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    site = os.path.join(dest, "docs")
    if not os.path.isfile(os.path.join(site, "index.html")):
        site = dest
    short = sha[:7]
    for name in os.listdir(site):
        if name.endswith(".html"):
            path = os.path.join(site, name)
            with open(path, encoding="utf-8") as f:
                html = f.read()
            html = html.replace("__GIT_SHA__", short).replace("__BUILD__", short)
            with open(path, "w", encoding="utf-8") as f:
                f.write(html)
    return site


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def capture(commits, recapture):
    """Take a screenshot of each commit that doesn't have one cached."""
    todo = [c for c in commits
            if recapture or not os.path.exists(shot_path(c[0]))]
    print(f"{len(todo)} to capture")
    if not todo:
        return
    from playwright.sync_api import sync_playwright

    os.makedirs(SHOTS, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        handler = functools.partial(QuietHandler, directory=tmp)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                for i, (sha, date, subject) in enumerate(todo, 1):
                    print(f"[{i}/{len(todo)}] {sha[:7]} {subject}")
                    site = extract_site(sha, os.path.join(tmp, sha))
                    url = f"{base}/{os.path.relpath(site, tmp)}/"
                    screenshot(browser, url, date, shot_path(sha))
                browser.close()
        finally:
            server.shutdown()


def screenshot(browser, url, date, path):
    # A fresh context each time, so localStorage is empty and the page has
    # no "since your last visit" to show.
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    context = browser.new_context(viewport=VIEWPORT, device_scale_factor=SCALE,
                                  reduced_motion="reduce")
    page = context.new_page()
    # Show "next game" and the like as they read on the day of the commit.
    page.clock.set_fixed_time(dt.datetime.fromisoformat(date))
    page.goto(url)
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except PlaywrightTimeout:  # a slow font or logo shouldn't stop the run
        print("    still loading after 15 s; taking the screenshot anyway")
    # Scroll down and back, for anything that waits to be scrolled into view.
    page.evaluate("""async () => {
        for (let y = 0; y < document.body.scrollHeight; y += innerHeight / 2) {
            scrollTo(0, y);
            await new Promise(r => setTimeout(r, 50));
        }
        scrollTo(0, 0);
    }""")
    page.wait_for_timeout(1000)
    page.screenshot(path=path, full_page=True)
    context.close()


def shot_path(sha):
    return os.path.join(SHOTS, f"{sha}.png")


def ease(t):
    """Ease in and out over t in [0, 1]."""
    return t * t * (3 - 2 * t)


def frames_for(path):
    """Yield the frames, as images, that scroll through one screenshot."""
    from PIL import Image

    img = Image.open(path).convert("RGB")
    if img.width != WIDTH:
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)))
    if img.height < HEIGHT:
        padded = Image.new("RGB", (WIDTH, HEIGHT), img.getpixel((0, img.height - 1)))
        padded.paste(img)
        img = padded
    travel = img.height - HEIGHT
    tops = [0] * round(HOLD_TOP * FPS)
    steps = round(SCROLL * FPS)
    tops += [round(travel * ease(i / (steps - 1))) for i in range(steps)]
    tops += [travel] * round(HOLD_BOTTOM * FPS)
    for top in tops:
        yield img.crop((0, top, WIDTH, top + HEIGHT))


def caption_text(number, date):
    """The caption for the number-th version shown, committed at ISO `date`."""
    day = dt.datetime.fromisoformat(date)
    return f"v{number}", f"{day:%b} {day.day}, {day.year}"


def caption_overlay(number, date):
    """A transparent frame-sized image with the version's caption on it."""
    from PIL import Image, ImageDraw, ImageFont

    try:
        font = ImageFont.truetype(CAPTION_FONT, CAPTION_SIZE)
    except OSError:
        font = ImageFont.load_default(CAPTION_SIZE)
    version, day = caption_text(number, date)
    gap, pad_x, pad_y, margin = 18, 30, 16, 40
    draw = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    v_box = draw.textbbox((0, 0), version, font=font)
    d_box = draw.textbbox((0, 0), day, font=font)
    text_w = v_box[2] + gap + d_box[2]
    text_h = max(v_box[3], d_box[3])
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    left, bottom = margin, HEIGHT - margin
    top = bottom - text_h - 2 * pad_y
    draw.rounded_rectangle((left, top, left + text_w + 2 * pad_x, bottom),
                           radius=(bottom - top) // 2, fill=(8, 18, 40, 215))
    draw.text((left + pad_x, top + pad_y), version, font=font, fill=CAPTION_ACCENT)
    draw.text((left + pad_x + v_box[2] + gap, top + pad_y), day, font=font,
              fill=(255, 255, 255))
    return overlay


def render(commits, out):
    import imageio_ffmpeg

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    writer = imageio_ffmpeg.write_frames(
        out, (WIDTH, HEIGHT), fps=FPS, codec="libx264", pix_fmt_out="yuv420p",
        output_params=["-crf", "20"], macro_block_size=8)
    from PIL import Image

    writer.send(None)
    last = None
    for number, (sha, date, _) in enumerate(commits, 1):
        overlay = caption_overlay(number, date)

        def captioned(frame, overlay=overlay):
            frame.paste(overlay, (0, 0), overlay)
            return frame

        frames = (captioned(f) for f in frames_for(shot_path(sha)))
        first = next(frames)
        if last is not None:
            steps = round(FADE * FPS)
            for i in range(1, steps + 1):
                alpha = ease(i / (steps + 1))
                writer.send(Image.blend(last, first, alpha).tobytes())
        writer.send(first.tobytes())
        for frame in frames:
            writer.send(frame.tobytes())
            last = frame
    writer.close()
    seconds = len(commits) * (HOLD_TOP + SCROLL + HOLD_BOTTOM) + (len(commits) - 1) * FADE
    print(f"Wrote {out} ({len(commits)} commits, about {seconds:.0f} s)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default=os.path.join(CACHE, "connorwatch-timelapse.mp4"),
                        help="the video to write (default: %(default)s)")
    parser.add_argument("--ref", default="HEAD",
                        help="the commit to end at (default: %(default)s)")
    parser.add_argument("--recapture", action="store_true",
                        help="take every screenshot again, ignoring the cache")
    parser.add_argument("--every", type=int, default=EVERY,
                        help="show every N-th changed version, plus the last "
                             "(default: %(default)s; 1 shows them all)")
    args = parser.parse_args()

    changed = select_commits(args.ref)
    commits = sample(changed, max(args.every, 1))
    print(f"{len(changed)} versions changed the site; showing {len(commits)}:")
    for sha, date, subject in commits:
        print(f"  {sha[:7]} {date[:10]} {subject}")
    capture(commits, args.recapture)
    render(commits, args.out)


if __name__ == "__main__":
    main()
