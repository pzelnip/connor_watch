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


def _now_official(old, new):
    """Whether this change replaces box-score stats with official ones."""
    return bool(old.get("tentative") and not new.get("tentative"))


def _schedule_headline(old, new):
    if old is None:
        return "added to the schedule"
    return ("new start time" if old["start"] != new["start"]
            else "schedule updated")


def _result_headline(new):
    connor = f"{new['g']}G {new['a']}A" if new["played"] else "didn't play"
    text = f"Connor {connor}, {score_text(new)}"
    if "ot" in new:
        text += f" ({new['ot']})"
    return text + (" (provisional)" if new.get("tentative") else "")


def _correction_headline(old, new):
    return "stats now official" if _now_official(old, new) else "stats corrected"


def headline(old, new):
    """What happened in one changed game, to follow "Game 41 (WSH): ".
    old is None for an added game."""
    if "edm_score" not in new:
        return _schedule_headline(old, new)
    if old and "edm_score" in old and old["played"] == new["played"]:
        # The result already had its own commit, so say what this one adds.
        return _correction_headline(old, new)
    return _result_headline(new)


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


def _change_text(name, key, old, new):
    """Like "assists 1 (was 2)"."""
    was = f" (was {old[key]})" if key in old else ""
    return f"{name} {new[key]}{was}"


def _updated_text(old, new):
    """The stats that changed, or ""."""
    changes = [_change_text(name, key, old, new)
               for key, name in STAT_NAMES.items()
               if key in new and old.get(key) != new[key]]
    return f"Updated: {', '.join(changes)}." if changes else ""


def corrections(old, new):
    """What changed in a game that was already completed, or ""."""
    text = _updated_text(old, new)
    if _now_official(old, new):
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


def _changed_games(old, new):
    """(number, old game or None, new game) for each game added or changed."""
    before = {g["id"]: g for g in old["games"]}
    return [(n, before.get(g["id"]), g)
            for n, g in enumerate(new["games"], 1)
            if before.get(g["id"]) != g]


def _removed_games(old, new):
    ids = {g["id"] for g in new["games"]}
    return [g for g in old["games"] if g["id"] not in ids]


def _head_naming(named, several):
    """The headline naming these changed games; several is how it starts if
    there's more than one."""
    if not named:
        return "Update the schedule"
    if len(named) == 1:
        n, was, g = named[0]
        return f"Game {label(n, g)}: {headline(was, g)}"
    if len(named) > MAX_NAMED:
        return f"{several} {len(named)} games"
    return f"{several} games " + ", ".join(label(n, g) for n, _, g in named)


def _head(changed):
    # Results matter more than schedule changes, so they get the headline.
    results = [c for c in changed if "edm_score" in c[2]]
    if results:
        return _head_naming(results, "Update")
    return _head_naming(changed, "Update the schedule for")


def _removed_text(game):
    return (f"Removed from the schedule: {game['date']} "
            f"{'vs' if game['home'] else '@'} {game['oppon']}.")


def _body(changed, removed):
    """The paragraphs after the headline."""
    if len(changed) == 1 and not removed:
        return [describe(*changed[0][1:])]
    return [*(f"Game {label(n, g)}: {describe(was, g)}" for n, was, g in changed),
            *(_removed_text(g) for g in removed)]


def commit_message(old, new):
    """The message for replacing old with new (both parsed games.json)."""
    if old["season"] != new["season"]:
        return f"Switch to the {new['season']} season"
    changed = _changed_games(old, new)
    return "\n\n".join([_head(changed), *_body(changed, _removed_games(old, new))])


def main(argv=None):
    path, = sys.argv[1:] if argv is None else argv
    old = json.load(sys.stdin)
    with open(path, encoding="utf-8") as f:
        new = json.load(f)
    print(commit_message(old, new))


if __name__ == "__main__":
    main()
