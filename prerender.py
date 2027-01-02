#!/usr/bin/env python3
"""Bake the current projection into docs/index.html at deploy time.

The page computes everything in JavaScript after fetching games.json, so on
first paint the hero shows a dash and link previews (Slack, iMessage, social)
only see a generic description. This fills in the hero number, the line under
it, the season tag, and the Open Graph / description tags from games.json. Once game 42 is
done it also unhides the halfway card, so that card's space is held from the
first paint. The page's script still recomputes and overwrites the hero on
load, so it stays authoritative; this only seeds the first paint and the link
preview.

Uses the same formula as project() in docs/core.js: points so far plus his
per-game rate over every remaining scheduled game.

Usage: python3 prerender.py [--html docs/index.html] [--games docs/games.json]
"""
import argparse
import html
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
# The page shows its "At the halfway mark" card once this many games are done
# (HALFWAY in index.html).
HALFWAY = 42


def season_label(season):
    """ "20262027" -> "2026–27" (en dash), as seasonLabel() in docs/core.js
    does; None for anything that isn't 8 digits."""
    if not isinstance(season, str) or not re.fullmatch(r"\d{8}", season):
        return None
    return f"{season[:4]}–{season[6:]}"


def js_round(x):
    """Math.round: halves round up (Python's round() rounds half to even)."""
    return math.floor(x + 0.5)


def _completed(games):
    return [g for g in games if "edm_score" in g]


def summarize(games):
    completed = _completed(games)
    played = [g for g in completed if g.get("played")]
    gp = len(played)
    if not gp:
        return None
    points = sum(g["g"] + g["a"] for g in played)
    remaining = len(games) - len(completed)
    projected = js_round(points + points / gp * remaining)
    return {"points": points, "gp": gp, "remaining": remaining,
            "total": len(games), "completed": len(completed),
            "missed": len(completed) - gp,
            "projected": projected}


def plural(n, word):
    return word if n == 1 else word + "s"


def _sub(pattern, repl, text):
    """re.sub once, exiting if the pattern isn't in the page."""
    out, n = re.subn(pattern, repl, text, count=1)
    if n != 1:
        raise SystemExit(f"prerender: pattern not found: {pattern}")
    return out


def render_season(page, label):
    """Return page with the season tag set to label ("2026–27"), and the
    season in the default meta descriptions too (which render() replaces
    once he has played a game)."""
    page = _sub(r'(<span class="season-tag">)[^<]*(</span>)',
                lambda m: f"{m[1]}{html.escape(label)} season{m[2]}", page)
    return re.sub(r'(<meta (?:name="description"|property="og:description") '
                  r'content="[^"]*?)\d{4}–\d{2}( season)',
                  lambda m: f"{m[1]}{html.escape(label, quote=True)}{m[2]}", page)


def render(page, s, label=None):
    """Return page with the hero and meta tags filled in from summary s.
    label is the season's label ("2026–27"); without one, the season tag
    and the season-less description are left as they are."""
    proj = s["projected"]
    # Keep this in step with heroNote() in docs/core.js, so the first paint
    # doesn't flash a different string; tests/fixtures/prerender_cases.json
    # checks both against the same expected text.
    note = (f'{s["points"]} {plural(s["points"], "point")} in {s["gp"]} '
            f'{plural(s["gp"], "game")} played '
            f'({s["points"] / s["gp"]:.2f} per game)'
            + (f', missed {s["missed"]}' if s["missed"] else '')
            + f' · {s["remaining"]} of {s["total"]} '
            f'{plural(s["total"], "game")} remaining')
    season = f"in {label}" if label else "this season"
    desc = (f"Connor McDavid is on pace for {proj} points {season} "
            f"({s['points']} in {s['gp']} games). Can he reach 200?")

    if label:
        page = render_season(page, label)
    page = _sub(r'(<div class="big" id="proj-points">)[^<]*(</div>)',
               lambda m: f"{m[1]}{proj}{m[2]}", page)
    page = _sub(r'(<div class="sb-sub" id="hero-note">)[^<]*(</div>)',
               lambda m: f"{m[1]}{html.escape(note)}{m[2]}", page)
    # Show the halfway card from the first paint once it has something to
    # show, so it doesn't push the page down when the script fills it in.
    # A count only: unlike the next-game card, nothing here depends on the
    # viewer's time zone.
    page = _sub(r'(<section class="card halfway" id="halfway")( hidden)?>',
               lambda m: m[1] + ("" if s["completed"] >= HALFWAY else " hidden") + ">",
               page)
    for attr, value in (('name="description"', desc),
                        ('property="og:description"', desc),
                        ('property="og:title"', f"Connor Watch: on pace for {proj} points")):
        page = _sub(rf'(<meta {re.escape(attr)} content=")[^"]*(")',
                   lambda m, v=value: f"{m[1]}{html.escape(v, quote=True)}{m[2]}", page)
    return page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", default=os.path.join(HERE, "docs", "index.html"))
    ap.add_argument("--games", default=os.path.join(HERE, "docs", "games.json"))
    args = ap.parse_args()

    with open(args.games) as f:
        data = json.load(f)
    s = summarize(data["games"])
    label = season_label(data.get("season"))
    with open(args.html) as f:
        page = f.read()
    if s is None:
        if label:
            with open(args.html, "w") as f:
                f.write(render_season(page, label))
        print("prerender: no games played yet; leaving the hero as is"
              + (f" (season {label})" if label else ""))
        return
    with open(args.html, "w") as f:
        f.write(render(page, s, label))
    print(f"prerender: projected {s['projected']} ({s['points']} pts in {s['gp']} GP)"
          + (f", season {label}" if label else ", no season in games.json"))


if __name__ == "__main__":
    main()
