#!/usr/bin/env python3
"""Print a commit message describing what changed in games.json.

Compares the committed games.json (on stdin) with the new one, e.g.:

  Game 41 (WSH): Connor 1G 1A, Oilers lost 4-2

  Oilers lost 4-2. Connor had 1 goal, 1 assist for 2 points in 23:30 of ice time.

A game's number is its position in the season, as on the page. Exits non-zero
if either file can't be read; update.sh then uses a generic message.

Usage: git show HEAD:docs/games.json | python3 commit_message.py docs/games.json
"""
import json
import sys

# Most games named in the headline before it only counts them.
MAX_NAMED = 3
# Stats whose corrections are spelled out, and what to call them.
STAT_NAMES = {
    "edm_score": "Oilers score", "opp_score": "opponent score",
    "g": "goals", "a": "assists", "sog": "shots", "+/-": "plus-minus",
    "toi": "ice time", "ppp": "power-play points",
}


def plural(n, noun):
    return f"{n} {noun}{'' if n == 1 else 's'}"


def label(number, game):
    """Like "41 (WSH)"."""
    return f"{number} ({game['oppon']})"


def score_text(game):
    """Like "Oilers lost 4-2", without how it was decided."""
    us, them = game["edm_score"], game["opp_score"]
    return (f"Oilers {'won' if us > them else 'lost'} "
            f"{max(us, them)}-{min(us, them)}")


def headline(old, new):
    """What happened in one changed game, to follow "Game 41 (WSH): ".
    old is None for an added game."""
    if "edm_score" not in new:
        if old is None:
            return "added to the schedule"
        return ("new start time" if old["start"] != new["start"]
                else "schedule updated")
    if old and "edm_score" in old and old["played"] == new["played"]:
        # The result already had its own commit, so say what this one adds.
        if old.get("tentative") and not new.get("tentative"):
            return "stats now official"
        return "stats corrected"
    connor = f"{new['g']}G {new['a']}A" if new["played"] else "didn't play"
    text = f"Connor {connor}, {score_text(new)}"
    if "ot" in new:
        text += f" ({new['ot']})"
    return text + (" (provisional)" if new.get("tentative") else "")


def result_text(game):
    """The result and Connor's line, for a completed game."""
    text = score_text(game)
    text += {"OT": " in overtime", "SO": " in a shootout"}.get(game.get("ot"), "")
    if not game["played"]:
        return f"{text}. Connor didn't play."
    text += (f". Connor had {plural(game['g'], 'goal')}, "
             f"{plural(game['a'], 'assist')} for "
             f"{plural(game['g'] + game['a'], 'point')}")
    if "toi" in game:
        text += f" in {game['toi']} of ice time"
    return text + "."


def corrections(old, new):
    """What changed in a game that was already completed, or ""."""
    changes = []
    for key, name in STAT_NAMES.items():
        if key in new and old.get(key) != new[key]:
            was = f" (was {old[key]})" if key in old else ""
            changes.append(f"{name} {new[key]}{was}")
    text = f"Updated: {', '.join(changes)}." if changes else ""
    if old.get("tentative") and not new.get("tentative"):
        text = f"Stats are now official. {text}".rstrip()
    return text


def describe(old, new):
    """The body text for one changed game. old is None for an added game."""
    if "edm_score" in new:
        text = result_text(new)
        if old and "edm_score" in old:
            text = f"{text}\n{corrections(old, new)}".rstrip()
        return text
    if old is None:
        return f"Added to the schedule, starting {new['start']}."
    if old["start"] != new["start"]:
        return f"Now starts {new['start']} (was {old['start']})."
    return "Schedule details updated."


def commit_message(old, new):
    """The message for replacing old with new (both parsed games.json)."""
    if old["season"] != new["season"]:
        return f"Switch to the {new['season']} season"

    before = {g["id"]: g for g in old["games"]}
    changed = [(n, before.get(g["id"]), g)
               for n, g in enumerate(new["games"], 1)
               if before.get(g["id"]) != g]
    ids = {g["id"] for g in new["games"]}
    removed = [g for g in old["games"] if g["id"] not in ids]

    # Results matter more than schedule changes, so they get the headline.
    results = [c for c in changed if "edm_score" in c[2]]
    named = results or changed
    if not named:
        head = "Update the schedule"
    elif len(named) == 1:
        n, was, g = named[0]
        head = f"Game {label(n, g)}: {headline(was, g)}"
    else:
        head = "Update " if results else "Update the schedule for "
        if len(named) > MAX_NAMED:
            head += f"{len(named)} games"
        else:
            head += "games " + ", ".join(label(n, g) for n, _, g in named)

    if len(changed) == 1 and not removed:
        body = [describe(*changed[0][1:])]
    else:
        body = [f"Game {label(n, g)}: {describe(was, g)}"
                for n, was, g in changed]
        body += [f"Removed from the schedule: {g['date']} "
                 f"{'vs' if g['home'] else '@'} {g['oppon']}." for g in removed]
    return "\n\n".join([head, *body])


def main(argv=None):
    path, = sys.argv[1:] if argv is None else argv
    old = json.load(sys.stdin)
    with open(path, encoding="utf-8") as f:
        new = json.load(f)
    print(commit_message(old, new))


if __name__ == "__main__":
    main()
