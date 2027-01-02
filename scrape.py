#!/usr/bin/env python3
"""Fetch Connor McDavid's regular-season game log and write games.json.

The nhl.com player stats page is rendered client-side from the public NHL API,
so we read that API directly rather than scraping HTML.

games.json is {"season": "20262027", "games": [...]}: the season being
tracked (which the page labels as "2026–27"), and the games. The games hold only raw per-game facts; anything derivable is computed in
index.html (game number = list position, full team names, running points
total). Keys are omitted rather than set to null/default:

  upcoming game:  id, date, start (UTC), oppon, home, played=false
  completed game: + edm_score, opp_score, ot ("OT"/"SO" only)
  played game:    + played=true, g, a, sog, +/-, toi, ppp
  tentative game: + tentative=true; stats taken from the game's box score
                  because his game log hasn't caught up yet (no ppp, which
                  the box score lacks). Replaced once the log has the game.

A final game missing from the game log whose box score can't be fetched
(network or decode failure) is left as upcoming rather than recorded as a
game he missed; a later run fills it in. The exception is a game the old
file already records as missed: it's kept as missed (see known_missed).

Key glossary: id = NHL game id, start = puck drop in UTC (ISO 8601), oppon = opponent
abbreviation, home = home game, g/a = goals/assists, sog = shots on goal,
toi = time on ice, ppp = power-play points.

The season comes from --season if given, otherwise from the season in the
existing --out file, otherwise (no usable file or season) FALLBACK_SEASON,
with a warning. So a rollover is a one-off run with --season (and --force);
later runs pick the new season up from the file.

Before writing, the new games are checked against the file being replaced
(see check_games), their API-sourced fields are checked for shape (see
validate_games), and the season against the file's (see check_season). If the check refuses them, the old file is left as it was
and the script exits with status 1. --force skips the checks that can be
overridden, after a person has looked at the reasons.

Usage: python3 scrape.py [--season YYYYYYYY] [--out docs/games.json] [--force]
"""
import argparse
import http.client
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from functools import partial

PLAYER_ID = 8478402  # Connor McDavid
TEAM = "EDM"
GAME_LOG_URL = "https://api-web.nhle.com/v1/player/{pid}/game-log/{season}/2"
SCHEDULE_URL = "https://api-web.nhle.com/v1/club-schedule-season/{team}/{season}"
BOXSCORE_URL = "https://api-web.nhle.com/v1/gamecenter/{game_id}/boxscore"

# The schedule marks a game final before the player's game log includes it.
# For this long after puck drop, a final game missing from the log (and from
# the box score) is treated as not finished yet, rather than as a game he
# missed.
LOG_LAG = timedelta(hours=12)

# An old file with fewer games than this isn't a usable comparison point.
MIN_GAMES = 80
# Fewer games than this is refused even with --force. It's below any real
# season (the shortest recent ones were 48 and 56 games).
HARD_MIN_GAMES = 40
# Most tentative (box-score) games allowed at once.
MAX_TENTATIVE = 3


# The season used when neither --season nor the existing file gives one (a
# fresh clone, or a missing or corrupt games.json). Normally the season is
# read from the file, so this only needs updating now and then.
FALLBACK_SEASON = "20262027"

# Seconds to wait before each retry of a failed request; one retry each.
# Spread over a couple of minutes so a brief API outage is ridden out: with
# the 30s timeout, a URL that never answers fails after about 4.5 minutes.
RETRY_DELAYS = (5, 30, 120)


# Errors raised while reading a response that are worth retrying: the
# connection dropped mid-body or before a status line. Deliberately not all of
# http.client.HTTPException: InvalidURL and the like are permanent.
TRANSIENT_HTTP = (http.client.IncompleteRead, http.client.BadStatusLine)


def _retryable(e):
    """Whether a failed request is worth trying again: server errors (5xx)
    and rate limiting (429); any other OSError (URLError, timeouts,
    connection resets, including ones raised while reading the body); and
    TRANSIENT_HTTP (IncompleteRead, BadStatusLine). Not other 4xx errors,
    other http.client.HTTPExceptions, or a response that doesn't decode
    (json.JSONDecodeError)."""
    # First, and returning either way: HTTPError is an OSError, so a 404
    # mustn't fall through to the OSError rule.
    if isinstance(e, urllib.error.HTTPError):
        return e.code >= 500 or e.code == 429
    return isinstance(e, (OSError, *TRANSIENT_HTTP))


def fetch_json(url):
    """The JSON at url. Transient failures are retried (len(RETRY_DELAYS)
    more attempts), each noted on stderr; the last failure is re-raised."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for delay in (*RETRY_DELAYS, None):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as e:
            if delay is None or not _retryable(e):
                raise
            print(f"{url}: {type(e).__name__}: {e}; retrying in {delay}s",
                  file=sys.stderr)
            time.sleep(delay)


class BoxscoreUnavailable(Exception):
    """A game's box score couldn't be fetched or decoded."""


def _find_him(box):
    """His entry in a box score, or None."""
    for team in box["playerByGameStats"].values():
        for group in team.values():
            for p in group:
                if p.get("playerId") == PLAYER_ID:
                    return p
    return None


def fetch_boxscore_stats(game_id):
    """His line from a game's box score, in game-log field names, or None if
    the box score loaded and he isn't in it (didn't dress).

    Raises BoxscoreUnavailable if the box score can't be fetched or decoded:
    an OSError (network failure, HTTP error, timeout, dropped connection),
    one of TRANSIENT_HTTP (a truncated response) or a json.JSONDecodeError,
    once fetch_json's retries are used up.
    A box score that loads but isn't shaped as expected raises KeyError, so
    a schema change fails loudly rather than reading as "didn't dress".
    """
    try:
        box = fetch_json(BOXSCORE_URL.format(game_id=game_id))
    except (OSError, *TRANSIENT_HTTP, json.JSONDecodeError) as e:
        raise BoxscoreUnavailable(str(e) or type(e).__name__) from e
    p = _find_him(box)
    if p is None:
        return None
    return {
        "goals": p["goals"],
        "assists": p["assists"],
        "shots": p["sog"],
        "plusMinus": p["plusMinus"],
        "toi": p["toi"],
    }


def _recorded_as_missed(g):
    """Whether g is a completed game he missed (not tentative, and with an
    int id)."""
    return ("edm_score" in g and g.get("played") is False
            and not g.get("tentative") and _is_int(g.get("id")))


def known_missed(old, old_problem):
    """Ids of the games the old file records as completed games he missed.
    Empty unless the old file is usable for comparison, in the same sense
    check_games uses (see _why_unusable)."""
    if _why_unusable(old, old_problem) is not None:
        return set()
    return {g["id"] for g in old if _recorded_as_missed(g)}


def _regular_season(schedule):
    return sorted((g for g in schedule if g["gameType"] == 2),
                  key=lambda g: g["startTimeUTC"])


def _by_game_id(game_log):
    return {g["gameId"]: g for g in game_log}


def _missing_from_log(g, now, boxscore, known_missed):
    """What to record for a final game that's missing from his game log, as
    (stats, final, note): stats is his box-score line or None, final is
    whether to write it as completed, and note is a (reason, error) to log
    or None. See build_games for the rules."""
    try:
        s = boxscore(g["id"])
    except BoxscoreUnavailable as e:
        if g["id"] in known_missed:
            # Logged only: the game is final, not upcoming.
            return None, True, ("box score unavailable, kept as missed", e)
        return None, False, ("box score unavailable", e)
    if s is None and now - datetime.fromisoformat(g["startTimeUTC"]) < LOG_LAG:
        return None, False, ("log lag", None)
    return s, True, None


def _resolve(g, stats, now, boxscore, known_missed):
    """(stats, final, note, from_boxscore) for one scheduled game; the first
    three are as in _missing_from_log."""
    s = stats.get(g["id"])
    final = g["gameState"] in ("OFF", "FINAL")
    if final and s is None:
        s, final, note = _missing_from_log(g, now, boxscore, known_missed)
        return s, final, note, s is not None
    return s, final, None, False


def _result(g, us, them):
    """The score keys of a completed game."""
    result = {"edm_score": us["score"], "opp_score": them["score"]}
    period = (g.get("gameOutcome") or {}).get("lastPeriodType")
    if period in ("OT", "SO"):
        result["ot"] = period
    return result


def _stat_line(s):
    """The stat keys of a game he played."""
    line = {
        "g": s["goals"],
        "a": s["assists"],
        "sog": s["shots"],
        "+/-": s["plusMinus"],
        "toi": s["toi"],
    }
    if "powerPlayPoints" in s:
        line["ppp"] = s["powerPlayPoints"]
    return line


def _entry(g, s, final):
    """The games.json entry for scheduled game g, with his stats s if any."""
    home = g["homeTeam"]["abbrev"] == TEAM
    us, them = (g["homeTeam"], g["awayTeam"]) if home else (g["awayTeam"], g["homeTeam"])
    game = {
        "id": g["id"],
        "date": g["gameDate"],
        "start": g["startTimeUTC"],
        "oppon": them["abbrev"],
        "home": home,
        "played": s is not None,
    }
    if final:
        game.update(_result(g, us, them))
    if s:
        game.update(_stat_line(s))
    return game


def build_games(schedule, game_log, now=None, boxscore=fetch_boxscore_stats,
                known_missed=frozenset()):
    """One entry per Oilers regular-season game, past and future, in order.

    The player game log only contains games he dressed for, so we walk the
    team schedule. A final game missing from the log falls back to the box
    score (marked tentative); if he isn't there either it's played=false,
    except within LOG_LAG of puck drop, when it's left as upcoming. If the
    box score can't be fetched (boxscore raises BoxscoreUnavailable), the
    game is left as upcoming whatever its age, rather than risk recording a
    game he played as one he missed. The exception is a game whose id is in
    known_missed (ids the old file records as missed): the old verdict
    stands and it's written as missed, with the schedule's current scores,
    whatever its age.

    Returns (games, tentative, pending): the games, the final games filled
    from the box score, and (game, reason, error) triples to log: reason is
    "log lag" (error None) or "box score unavailable" (error the
    BoxscoreUnavailable raised) for final games left as upcoming, or "box
    score unavailable, kept as missed" for known_missed games written as
    missed.
    """
    now = now or datetime.now(UTC)
    stats = _by_game_id(game_log)
    games, tentative, pending = [], [], []
    for g in _regular_season(schedule):
        s, final, note, from_boxscore = _resolve(g, stats, now, boxscore,
                                                 known_missed)
        game = _entry(g, s, final)
        if note:
            pending.append((game, *note))
        if from_boxscore:
            game["tentative"] = True
            tentative.append(game)
        games.append(game)
    return games, tentative, pending


def _load_json(path):
    """The JSON in the file at path, as (data, problem). problem is None if
    it loaded, otherwise why it didn't (and data is None)."""
    try:
        with open(path) as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, "it is missing"
    except (OSError, ValueError) as e:
        return None, f"it doesn't parse ({e})"


def _is_list_of_objects(v):
    return isinstance(v, list) and all(isinstance(g, dict) for g in v)


def read_old(path):
    """The games in the existing file, as (games, problem). problem is None
    if the file is a {"games": [...]} object, otherwise a reason it can't be
    used (and games is []). check_games also treats a file with too few games
    as unusable."""
    data, problem = _load_json(path)
    if problem is not None:
        return [], problem
    games = data.get("games") if isinstance(data, dict) else None
    if not _is_list_of_objects(games):
        return [], 'it is not a {"games": [...]} object'
    return games, None


_SEASON = re.compile(r"\d{8}")


def valid_season(s):
    """Whether s is a season id: 8 digits, the second year one after the
    first (e.g. "20262027")."""
    return (isinstance(s, str) and _SEASON.fullmatch(s) is not None
            and int(s[4:]) == int(s[:4]) + 1)


def read_season(path):
    """The season in the existing file, as (season, problem). problem is
    None if the file has a valid season, otherwise a reason it doesn't (and
    season is None). The games aren't looked at: a file with a valid season
    but bad games still gives its season."""
    data, problem = _load_json(path)
    if problem is not None:
        return None, problem
    if not isinstance(data, dict):
        return None, "it is not an object"
    if "season" not in data:
        return None, "it has no season"
    if not valid_season(data["season"]):
        return None, (f"its season {data['season']!r} is not YYYYYYYY with "
                      "consecutive years")
    return data["season"], None


def check_season(new, old):
    """Reasons not to replace a file of season old with games from season
    new, as (always, overridable) like check_games. old is None if the old
    file has no usable season. Going back a season is always refused;
    moving on to a later one needs --force."""
    if old is None or new == old:
        return [], []
    if new < old:
        return [f"season goes backwards: {old} -> {new}"], []
    return [], [f"season changed: {old} -> {new}"]


def _having(games, key):
    """The games where key is set to something true."""
    return [g for g in games if g.get(key)]


def _summary(games):
    completed = [g for g in games if "edm_score" in g]
    played = _having(games, "played")
    played_completed = _having(completed, "played")
    return {
        "games": len(games),
        "completed": completed,
        "played": len(played),
        "points": sum(g.get("g", 0) + g.get("a", 0) for g in played),
        "tentative": len(_having(games, "tentative")),
        "missed": len(completed) - len(played_completed),
        "official": (len(played_completed)
                     - len(_having(played_completed, "tentative"))),
        "played_completed": len(played_completed),
    }


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_START = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?Z")
_OPPON = re.compile(r"[A-Z]{3}")
_TOI = re.compile(r"\d{1,2}:\d{2}")
_SCORE_KEYS = ("edm_score", "opp_score", "ot")
_STAT_KEYS = ("g", "a", "sog", "+/-", "toi", "ppp")
# Most validation reasons listed before the rest are summarized.
MAX_INVALID = 5


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_count(v):
    return _is_int(v) and v >= 0


def _matches(pattern, v):
    return isinstance(v, str) and pattern.fullmatch(v) is not None


# What each field must look like, as (key, check, what's wrong if it fails,
# value to check if the key is missing). A missing required field is checked
# as None, which every check rejects; a missing optional one as a valid value.
_GAME_CHECKS = (
    ("id", _is_int, "is not an int", None),
    ("date", partial(_matches, _DATE), "is not YYYY-MM-DD", None),
    ("start", partial(_matches, _START), "is not a UTC ISO 8601 time", None),
    ("oppon", partial(_matches, _OPPON), "is not three capital letters", None),
    ("home", lambda v: isinstance(v, bool), "is not a bool", None),
    ("played", lambda v: isinstance(v, bool), "is not a bool", None),
    ("tentative", lambda v: v is True, "is not true", True),
)
_SCORE_CHECKS = (
    ("edm_score", _is_count, "is not a non-negative int", None),
    ("opp_score", _is_count, "is not a non-negative int", None),
    ("ot", lambda v: v in ("OT", "SO"), 'is not "OT" or "SO"', "OT"),
)
_STAT_CHECKS = (
    ("g", _is_count, "is not a non-negative int", None),
    ("a", _is_count, "is not a non-negative int", None),
    ("sog", _is_count, "is not a non-negative int", None),
    ("+/-", _is_int, "is not an int", None),
    ("toi", partial(_matches, _TOI), "is not M:SS or MM:SS", "0:00"),
    ("ppp", _is_count, "is not a non-negative int", 0),
)
# The keys a game mustn't have, and why, by whether it's (completed, played).
# A game he played can have stats before it's completed: build_games writes
# that for a game in his log that the schedule doesn't show as final yet.
_STRAY_KEYS = {
    (False, False): (_SCORE_KEYS[1:] + _STAT_KEYS, "is set on an upcoming game"),
    (False, True): (_SCORE_KEYS[1:], "is set on an upcoming game"),
    (True, False): (_STAT_KEYS, "is set on a game he didn't play"),
    (True, True): ((), ""),
}


def _bad_values(g, completed, played):
    """(key, why) for each field of g that isn't shaped as expected."""
    checks = _GAME_CHECKS
    if completed:
        checks += _SCORE_CHECKS
    if played:
        checks += _STAT_CHECKS
    return [(key, why) for key, ok, why, if_missing in checks
            if not ok(g.get(key, if_missing))]


def _stray_keys(g, completed, played):
    """(key, why) for each key g has that a game like it shouldn't."""
    keys, why = _STRAY_KEYS[completed, played]
    return [(key, why) for key in keys if key in g]


def validate_games(games):
    """Reasons the games' API-sourced fields aren't shaped as expected, one
    per bad field (the first MAX_INVALID, then a count of the rest). Bad
    upstream data is rejected rather than fixed, since the page puts these
    values into its markup."""
    reasons = []
    for i, g in enumerate(games):
        kind = "edm_score" in g, g.get("played") is True
        for key, why in _bad_values(g, *kind) + _stray_keys(g, *kind):
            reasons.append(f"invalid {key} in game {i + 1} (id {g.get('id')!r}): "
                           f"{g.get(key)!r} {why}")

    if len(reasons) > MAX_INVALID:
        reasons = reasons[:MAX_INVALID] + [
            f"and {len(reasons) - MAX_INVALID} more invalid field(s)"]
    return reasons


def _missing_id_reasons(ids):
    missing = [i for i, game_id in enumerate(ids) if game_id is None]
    if not missing:
        return []
    return [f"missing id: {len(missing)} game(s), first is game {missing[0] + 1}"]


def _duplicate_id_reasons(ids):
    seen, dupes = set(), set()
    for game_id in ids:
        if game_id is not None and game_id in seen:
            dupes.add(game_id)
        seen.add(game_id)
    if not dupes:
        return []
    return [f"duplicate id: {', '.join(map(str, sorted(dupes)))}"]


def _always_refused(new):
    """Reasons to refuse the new games even with --force."""
    reasons = []
    if len(new) < HARD_MIN_GAMES:
        reasons.append(f"too few games: {len(new)} (fewer than "
                       f"HARD_MIN_GAMES = {HARD_MIN_GAMES})")
    ids = [g.get("id") for g in new]
    return (reasons + _missing_id_reasons(ids) + _duplicate_id_reasons(ids)
            + validate_games(new))


def _why_unusable(old, old_problem):
    """Why the old file can't be compared with: old_problem if it has one,
    or that it has too few games. None if it's usable."""
    if old_problem is None and len(old) < MIN_GAMES:
        return f"it has {len(old)} games (fewer than MIN_GAMES = {MIN_GAMES})"
    return old_problem


def _unusable_reasons(new, problem):
    reasons = [f"old file unusable: {problem}"]
    if len(new) < MIN_GAMES:
        reasons.append(f"old file unusable and too few games: {len(new)} "
                       f"(fewer than MIN_GAMES = {MIN_GAMES})")
    return reasons


def _drop_reasons(what, key, n, o):
    """A reason if the count under key is lower in summary n than in o."""
    if n[key] < o[key]:
        return [f"{what}: {n[key]}, was {o[key]}"]
    return []


def _lost_game_reasons(n, o):
    new_completed = {g.get("id") for g in n["completed"]}
    lost = [g for g in o["completed"] if g["id"] not in new_completed]
    if not lost:
        return []
    return [(f"completed game missing: {len(lost)} game(s) completed in "
             "the old file are missing or not completed now, first is "
             f"{lost[0]['date']} vs {lost[0].get('oppon')} (id {lost[0]['id']})")]


def _matching_reasons(old, n, o):
    """Reasons from matching the old file's games to the new ones by id."""
    old_ids_missing = sum(1 for g in old if g.get("id") is None)
    if old_ids_missing:
        return [(f"old file has no ids: {old_ids_missing} of {len(old)} games have "
                 "none, so games can't be matched; check the new file by hand")]
    return _lost_game_reasons(n, o)


def _tentative_reasons(n, o):
    reasons = []
    if n["played_completed"] and not n["official"]:
        reasons.append(
            f"no official games: all {n['played_completed']} completed games "
            "he played are tentative (none came from the game log)")
    if n["tentative"] > MAX_TENTATIVE or n["tentative"] > o["tentative"] + 1:
        reasons.append(
            f"too many tentative games: {n['tentative']}, was {o['tentative']} "
            f"(at most {MAX_TENTATIVE}, and at most 1 more than before)")
    return reasons


def _missed_reasons(n, o):
    if n["missed"] > o["missed"] + 1:
        return [(f"too many new missed games: {n['missed']}, was {o['missed']} "
                 "(at most 1 more than before)")]
    return []


def check_games(new, old, old_problem=None):
    """Reasons not to replace the old games with the new ones, as
    (always, overridable): the first list is refused even with --force, the
    second unless --force. Both empty means the new games are fine to write.

    old is the old file's games and old_problem why it can't be used (from
    read_old). An unusable old file is compared as an empty season.
    """
    always, overridable = _always_refused(new), []
    problem = _why_unusable(old, old_problem)
    if problem is not None:
        old = []
        overridable = _unusable_reasons(new, problem)

    n, o = _summary(new), _summary(old)
    overridable += _drop_reasons("fewer games", "games", n, o)
    overridable += _matching_reasons(old, n, o)
    overridable += _drop_reasons("fewer played games", "played", n, o)
    overridable += _drop_reasons("lower total points", "points", n, o)
    overridable += _tentative_reasons(n, o)
    overridable += _missed_reasons(n, o)
    return always, overridable


def write_games(games, path, season):
    """Write games, and the season they're from, to path atomically: the old file stays whole until the
    new one is complete, and no temp file is left behind on failure."""
    folder = os.path.dirname(os.path.abspath(path))
    # Not a with block: the file is closed by `with tmp` below, but must
    # outlive it to be renamed into place.
    tmp = tempfile.NamedTemporaryFile(  # noqa: SIM115
        "w", dir=folder, prefix=".games-", suffix=".tmp", delete=False,
        encoding="utf-8")
    try:
        with tmp:
            json.dump({"season": season, "games": games}, tmp, indent=4, ensure_ascii=False)
            tmp.write("\n")
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp.name, 0o644)
        os.replace(tmp.name, path)
    except BaseException:
        try:
            os.unlink(tmp.name)
        except FileNotFoundError:
            pass
        raise
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _parse_args(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--season",
                    help="the season to fetch, e.g. 20262027 (default: the "
                         "season in the --out file, or FALLBACK_SEASON = "
                         f"{FALLBACK_SEASON} if it has none)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "games.json"))
    ap.add_argument("--force", action="store_true",
                    help="write even if the checks that can be overridden fail")
    args = ap.parse_args(argv)
    if args.season is not None and not valid_season(args.season):
        ap.error(f"--season {args.season!r} is not YYYYYYYY with consecutive "
                 "years, e.g. 20262027")
    return args


def _pick_season(args, old_season, season_problem):
    """The season to fetch: --season, else the old file's, else (with a
    warning) FALLBACK_SEASON."""
    if args.season is not None:
        return args.season
    if old_season is not None:
        return old_season
    print(f"can't read the season from {args.out}: {season_problem}; "
          f"using {FALLBACK_SEASON}", file=sys.stderr)
    return FALLBACK_SEASON


def _print_refusal(always, overridable, path):
    print(f"Refusing to write {path}; it is unchanged:", file=sys.stderr)
    for reason in always:
        print(f"  {reason} (refused even with --force)", file=sys.stderr)
    for reason in overridable:
        print(f"  {reason}", file=sys.stderr)
    if overridable and not always:
        print("Check the data, then rerun with --force to write it anyway.",
              file=sys.stderr)


def _print_totals(games, path):
    summary = _summary(games)
    done = summary["completed"]
    # Not summary["points"], which counts games that aren't completed yet.
    points = sum(g["g"] + g["a"] for g in done if g["played"])
    print(f"Wrote {len(games)} games to {path}: {len(done)} completed "
          f"({summary['played_completed']} played), {len(games) - len(done)} upcoming"
          + (f"; {points} pts through {done[-1]['date']}" if done else ""))


# What to log for each reason in build_games' pending list.
_PENDING_NOTES = {
    "log lag": "{game} is final but not in the game log yet; left as upcoming",
    "box score unavailable":
        "{game} is final but its box score couldn't be fetched ({error}); "
        "left as upcoming",
    "box score unavailable, kept as missed":
        "{game}: box score couldn't be fetched ({error}); kept as missed, "
        "as before",
}


def _print_report(games, tentative, pending, path):
    _print_totals(games, path)
    for g in tentative:
        print(f"{g['date']} vs {g['oppon']} is not in the game log yet; "
              "stats taken from the box score (tentative)")
    for g, reason, error in pending:
        print(_PENDING_NOTES[reason].format(
            game=f"{g['date']} vs {g['oppon']}", error=error))


def main(argv=None):
    """Fetch, check and write the games. Returns the exit status: 0 if the
    file was written, 1 if the check refused the new games."""
    args = _parse_args(argv)
    old, old_problem = read_old(args.out)
    old_season, season_problem = read_season(args.out)
    season = _pick_season(args, old_season, season_problem)

    log = fetch_json(GAME_LOG_URL.format(pid=PLAYER_ID, season=season))["gameLog"]
    schedule = fetch_json(SCHEDULE_URL.format(team=TEAM, season=season))["games"]
    games, tentative, pending = build_games(
        schedule, log, known_missed=known_missed(old, old_problem))

    always, overridable = check_games(games, old, old_problem)
    season_always, season_overridable = check_season(season, old_season)
    always += season_always
    overridable += season_overridable
    if always or (overridable and not args.force):
        _print_refusal(always, overridable, args.out)
        return 1
    for reason in overridable:
        print(f"--force: skipped check: {reason}", file=sys.stderr)
    write_games(games, args.out, season)
    _print_report(games, tentative, pending, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
