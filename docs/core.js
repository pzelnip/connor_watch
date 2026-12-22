// Pure functions shared by index.html and the Node tests (tests/js/). No DOM
// access and no globals: anything that varies, including the current time,
// comes in as an argument. index.html loads this as a classic script before
// its own, and Node loads it with require().
const Core = (() => {
  // The totals he's chasing or measured against, in points.
  const GOAL = 200;
  const RECORD = 215;      // Gretzky, 1985–86
  const CAREER_BEST = 153; // his 2022–23 (BEST_SEASON below)

  // The hero's dial: its scale runs from 0 to DIAL_MAX points over a
  // 240-degree arc. dialAngle is how far along it a total is, in degrees,
  // stopping at the ends. index.html's SVG has its arcs and marks drawn to
  // match; tests/js/page.test.js checks the marks.
  const DIAL_MAX = 230;
  const dialAngle = points => 240 * Math.min(Math.max(points, 0), DIAL_MAX) / DIAL_MAX;

  // "1 Goal" vs "0 Goals" / "2 Goals".
  const plural = (n, word) => (n === 1 ? word : `${word}s`);

  // Current total plus his per-game rate over every remaining game.
  // Games he already missed count as zero; they can't be made up.
  // prerender.py uses the same formula; keep the two in step.
  function project(current, gp, remaining) {
    return current + (gp ? current / gp : 0) * remaining;
  }

  // The hero's "what if": his final total if he scores `rate` points in each
  // remaining game.
  function whatIfTotal(points, remaining, rate) {
    return Math.round(points + rate * remaining);
  }

  // The same projection as it stood after the first `n` completed games.
  // The chart and the game log use it to label each game's "pace after".
  function projectAt(games, n) {
    const played = games.slice(0, n).filter(g => g.played);
    if (!played.length) return 0;
    const pts = played.reduce((s, g) => s + g.goals + g.assists, 0);
    return pts + pts / played.length * (games.length - n);
  }

  // His best season, 2022–23 (64 G, 89 A, 153 points in all 82 games), as his
  // points in each game in order. From the NHL API's game log:
  // https://api-web.nhle.com/v1/player/8478402/game-log/20222023/2
  const BEST_SEASON = {
    label: "2022–23",
    points: [
      4, 1, 1, 4, 0, 0, 1, 4, 3, 4, 2, 1, 2, 2, 2, 1, 0, 2, 1, 0,
      1, 3, 2, 2, 4, 1, 4, 2, 1, 4, 1, 2, 2, 1, 1, 1, 5, 0, 1, 2,
      1, 1, 2, 3, 1, 1, 2, 2, 1, 3, 1, 1, 3, 0, 2, 2, 1, 3, 4, 4,
      2, 3, 3, 1, 2, 0, 3, 2, 2, 3, 2, 2, 1, 1, 3, 1, 2, 1, 1, 3,
      1, 1,
    ],
  };

  // A season's projection after each game, by the same formula as projectAt,
  // over that season's own length: [{ x: game number, y: projection }].
  function paceSeries(pointsPerGame) {
    const games = pointsPerGame.map(p => ({ played: true, goals: p, assists: 0 }));
    return games.map((_, i) => ({ x: i + 1, y: projectAt(games, i + 1) }));
  }

  // The chart's hover stops, in order: one per projection point (pointXs is
  // their game numbers, ascending; i is the point's index), then one per later
  // game up to totalGames, where there's no point yet (i is null).
  function chartStops(pointXs, totalGames) {
    const stops = pointXs.map((x, i) => ({ x, i }));
    const after = pointXs.length ? pointXs[pointXs.length - 1] : 0;
    for (let x = after + 1; x <= totalGames; x++) stops.push({ x, i: null });
    return stops;
  }

  // The best-season line for a chart tooltip at a game this season hasn't
  // reached yet: "98 pts after game 60 of 2022–23 (+4 that game) · 134 projected".
  function bestSeasonLine(n) {
    const pts = BEST_SEASON.points;
    const toDate = pts.slice(0, n).reduce((s, p) => s + p, 0);
    const proj = Math.round(paceSeries(pts)[n - 1].y);
    return `${toDate} pts after game ${n} of ${BEST_SEASON.label} (+${pts[n - 1]} that game) · ${proj} projected`;
  }

  // Round goals, then take assists from the rounded points, so g + a === pts.
  // Rounding each separately can disagree: 1.5 + 1.5 shows as 2 + 2 next to 3.
  // a is never negative: project() keeps goals <= goals + assists, and
  // Math.round never reverses an order.
  function projectSplit(goals, assists, gp, remaining) {
    const pts = Math.round(project(goals + assists, gp, remaining));
    const g = Math.round(project(goals, gp, remaining));
    return { g, a: pts - g, pts };
  }

  // ---- Since your last visit ----

  // What changed since the visitor last saw the page. prev is the stored
  // snapshot, parsed ({ v: 1, completed, points, proj }), or null; now is
  // { completed, points, proj } for the current data. `completed` is the
  // Oilers' completed games, which moves after every game, missed or not.
  // Returns null (treat as a first visit) unless prev is a valid snapshot
  // from fewer completed games: equal means no new game, and more means the
  // season rolled over or the data was corrected. Otherwise returns
  // { dir: "up" | "down" | "same", from: prev.proj, text }, e.g.
  // "↑ 5 since your last visit · +4 pts in 2 games".
  function visitDelta(prev, now) {
    const isCount = n => Number.isInteger(n) && n >= 0;
    if (!prev || typeof prev !== "object" || prev.v !== 1) return null;
    if (!["completed", "points", "proj"].every(k => isCount(prev[k]))) return null;
    if (prev.completed >= now.completed) return null;
    const diff = now.proj - prev.proj;
    const dir = diff > 0 ? "up" : diff < 0 ? "down" : "same";
    const pts = now.points - prev.points;
    const games = now.completed - prev.completed;
    const head = dir === "same" ? "No change in pace" : `${dir === "up" ? "↑" : "↓"} ${Math.abs(diff)}`;
    const tail = `${pts < 0 ? "−" : "+"}${Math.abs(pts)} ${plural(Math.abs(pts), "pt")} in ${games} ${plural(games, "game")}`;
    return { dir, from: prev.proj, text: `${head} since your last visit · ${tail}` };
  }

  // The line under the hero number: his line so far and what's left, e.g.
  // "30 points in 12 games played (2.50 per game), missed 2 · 70 of 84 games
  // remaining". Plain text. prerender.py writes the same line for the first
  // paint; tests/fixtures/prerender_cases.json keeps the two in step.
  function heroNote({ points, gp, missed, remaining, total }) {
    const perGame = gp ? points / gp : 0;
    return `${points} ${plural(points, "point")} in ${gp} ${plural(gp, "game")} played` +
      ` (${perGame.toFixed(2)} per game)` +
      (missed ? `, missed ${missed}` : "") +
      ` · ${remaining} of ${total} ${plural(total, "game")} remaining`;
  }

  // The line under the hero: what it takes to reach 200, or Gretzky's 215.
  // Returns HTML. s is { points, projPoints, remaining, perGame }.
  function chaseText({ points, projPoints, remaining, perGame }) {
    if (remaining === 0) {
      if (points > RECORD) return `Finished with <b>${points}</b>, a new NHL record.`;
      if (points === RECORD) return `Finished with <b>${RECORD}</b>, level with Gretzky's record.`;
      if (points >= GOAL) return `Finished with <b>${points}</b>, <b>${RECORD - points}</b> short of Gretzky's ${RECORD}.`;
      return `Finished with <b>${points}</b>, <b>${GOAL - points}</b> short of ${GOAL}.`;
    }
    const games = `<b>${remaining}</b> ${plural(remaining, "game")}`;
    if (points > RECORD) return `<b>${points}</b> points: past Gretzky's record of ${RECORD} with ${games} to go.`;
    if (points === RECORD) return `<b>${RECORD}</b> points: level with Gretzky's record with ${games} to go.`;
    if (projPoints > GOAL) {
      const toRecord = RECORD - points;
      return `On pace for <b>${GOAL}+</b>. Gretzky's record (${RECORD}) needs <b>${toRecord}</b> more in ${games} ` +
        `(<b>${(toRecord / remaining).toFixed(2)}</b> per game).`;
    }
    const need = GOAL - points;
    return `To reach ${GOAL} he needs <b>${need}</b> more points in ${games} ` +
      `(<b>${(need / remaining).toFixed(2)}</b> per game, against his <b>${perGame.toFixed(2)}</b>).`;
  }

  // 1 -> "1st", 2 -> "2nd", 11 -> "11th".
  function ordinal(n) {
    const teen = n % 100 >= 11 && n % 100 <= 13;
    return `${n}${(!teen && { 1: "st", 2: "nd", 3: "rd" }[n % 10]) || "th"}`;
  }

  // Where a season of `pts` points ranks among the best in NHL history, e.g.
  // "Would be the 8th-best season in NHL history". historyPts holds the
  // history table's totals. Ranks as rankRows does in its "All seasons" view:
  // one plus the totals strictly above, and equalling a total is a tie.
  // finished is true once no games remain.
  function seasonRankText(pts, historyPts, finished) {
    const record = Math.max(...historyPts);
    if (pts > record) return finished ? "Finished with a new NHL record" : "Would be a new NHL record";
    if (pts === record) {
      return finished ? "Finished level with Gretzky's NHL record" : "Would tie Gretzky's NHL record";
    }
    if (pts < Math.min(...historyPts)) {
      return `${finished ? "Finished" : "Would be"} outside the top ${historyPts.length} seasons in NHL history`;
    }
    const nth = `the ${ordinal(historyPts.filter(p => p > pts).length + 1)}-best season in NHL history`;
    if (historyPts.includes(pts)) return `${finished ? "Finished tied" : "Would tie"} for ${nth}`;
    return `${finished ? "Finished as" : "Would be"} ${nth}`;
  }

  // Text for one game, shared by the season strip's flag, the game log dropdown and
  // the chart tooltip. Dates come in already formatted, so these don't depend
  // on the viewer's locale or time zone. A tentative game's stats come from
  // the box score because his game log hasn't caught up; each says so.
  const provisional = g => g.played && g.tentative;

  // A game log dropdown option: "Game 12 · Nov 3 @ VAN · 2 pts", ending in
  // "2 pts (provisional)" for a tentative game.
  function optionText(g, dateText) {
    const result = !g.completed ? "upcoming"
      : !g.played ? "DNP"
      : `${g.goals + g.assists} pts${provisional(g) ? " (provisional)" : ""}`;
    return `Game ${g.game_num} · ${dateText} ${g.home_game ? "vs" : "@"} ${g.opponent_abbrev} · ${result}`;
  }

  // The chart tooltip's context line:
  // "Game 12 · Nov 3 @ VAN · 1G 1A · 30 pts", plus " · provisional".
  function tooltipLine(g, dateText) {
    const head = `Game ${g.game_num} · ${dateText} ${g.home_game ? "vs" : "@"} ${g.opponent_abbrev}`;
    if (!g.completed) return `${head} · upcoming`;
    return `${head} · ${g.played ? `${g.goals}G ${g.assists}A` : "DNP"} · ${g.total_points_to_date} pts` +
      (provisional(g) ? " · provisional" : "");
  }

  // Local noon on the day the game starts in the viewer's time zone. `start`
  // is used only if it's a full timestamp: a date-only "2026-12-08" would be
  // read as UTC midnight, the previous day west of UTC. Otherwise fall back to
  // `date`, the day where the game is played.
  // The two can differ: a game that starts in the evening where it's played
  // can already be the next day in Tokyo. The next-game card shows this local
  // day (with "your time" when it differs), while the game log, strip and
  // chart show `date`, the conventional date for a game once it's played. So
  // a far-east viewer can see one game under two dates a day apart: on the
  // card before it's played, then in the log after.
  function localGameDay(game) {
    if (typeof game.start === "string" && game.start.includes("T")) {
      const d = new Date(game.start);
      if (!Number.isNaN(d.getTime())) return new Date(d.getFullYear(), d.getMonth(), d.getDate(), 12);
    }
    return new Date(`${game.date}T12:00:00`);
  }

  // True when the game's local day isn't `game.date`, i.e. the card's date
  // differs from the one the game log will show.
  function isOtherDay(game) {
    return localGameDay(game).getTime() !== new Date(`${game.date}T12:00:00`).getTime();
  }

  // Whole days from `now` to the game's local day. Pinning both to local noon
  // keeps DST changes from shifting the count. A game whose day has passed
  // still says "Today": the page only learns results hourly, and the next
  // scrape replaces the game with the one after it.
  function whenText(game, now) {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12);
    const days = Math.round((localGameDay(game) - today) / 864e5);
    return days <= 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
  }

  // Time left until puck drop, as { d, h, m, s }, or null once it has passed
  // or without a full timestamp (see localGameDay). Part seconds round up, so
  // the clock never reads all zeros before the start.
  function countdownParts(startUtc, nowMs) {
    if (typeof startUtc !== "string" || !startUtc.includes("T")) return null;
    const left = Math.ceil((new Date(startUtc).getTime() - nowMs) / 1000);
    if (!(left > 0)) return null; // NaN too
    return {
      d: Math.floor(left / 86400), h: Math.floor(left / 3600) % 24,
      m: Math.floor(left / 60) % 60, s: left % 60,
    };
  }

  // Format a Date. Intl formatters are costly to build, so keep one per
  // locale and set of options. `locale` undefined means the viewer's own.
  const dayFormats = new Map();
  function fmtDay(date, opts, locale) {
    const key = JSON.stringify([locale ?? null, opts]);
    let fmt = dayFormats.get(key);
    if (!fmt) dayFormats.set(key, fmt = new Intl.DateTimeFormat(locale, opts));
    return fmt.format(date);
  }

  // Whether an open tab is due to check games.json for new data again:
  // always before the first check (lastCheckMs null), then once minGapMs has
  // passed since the last one. Times are in milliseconds.
  function dueForCheck(lastCheckMs, nowMs, minGapMs) {
    return lastCheckMs === null || nowMs - lastCheckMs >= minGapMs;
  }

  // ---- games.json -> full game objects ----

  // games.json's season, "20262027", as the page shows it: "2026–27" (en
  // dash). null for anything that isn't 8 digits, so the page keeps its
  // static label. prerender.py's season_label does the same.
  function seasonLabel(season) {
    return typeof season === "string" && /^\d{8}$/.test(season)
      ? `${season.slice(0, 4)}–${season.slice(6)}`
      : null;
  }

  const TEAMS = {
    ANA: "Anaheim Ducks",        BOS: "Boston Bruins",        BUF: "Buffalo Sabres",
    CAR: "Carolina Hurricanes",  CBJ: "Columbus Blue Jackets", CGY: "Calgary Flames",
    CHI: "Chicago Blackhawks",   COL: "Colorado Avalanche",   DAL: "Dallas Stars",
    DET: "Detroit Red Wings",    EDM: "Edmonton Oilers",      FLA: "Florida Panthers",
    LAK: "Los Angeles Kings",    MIN: "Minnesota Wild",       MTL: "Montréal Canadiens",
    NJD: "New Jersey Devils",    NSH: "Nashville Predators",  NYI: "New York Islanders",
    NYR: "New York Rangers",     OTT: "Ottawa Senators",      PHI: "Philadelphia Flyers",
    PIT: "Pittsburgh Penguins",  SEA: "Seattle Kraken",       SJS: "San Jose Sharks",
    STL: "St. Louis Blues",      TBL: "Tampa Bay Lightning",  TOR: "Toronto Maple Leafs",
    UTA: "Utah Mammoth",         VAN: "Vancouver Canucks",    VGK: "Vegas Golden Knights",
    WPG: "Winnipeg Jets",        WSH: "Washington Capitals",
  };

  // Each team's colour for the next-game card's glow. Navy and other dark
  // primaries are lightened, or they'd vanish on the page's blue.
  const TEAM_COLORS = {
    ANA: "#f47a38", BOS: "#ffb81c", BUF: "#ffb81c", CAR: "#ce1126", CBJ: "#ce1126", CGY: "#d2001c",
    CHI: "#cf0a2c", COL: "#a2395b", DAL: "#00a36c", DET: "#ce1126", EDM: "#ff4c00", FLA: "#c8102e",
    LAK: "#a2aaad", MIN: "#2f8f5b", MTL: "#c8203a", NJD: "#ce1126", NSH: "#ffb81c", NYI: "#f47d30",
    NYR: "#3d6be0", OTT: "#da1a32", PHI: "#f74902", PIT: "#fcb514", SEA: "#99d9d9", SJS: "#0fa3ad",
    STL: "#3d7de0", TBL: "#3d7de0", TOR: "#3d7de0", UTA: "#71afe5", VAN: "#00a36c", VGK: "#b4975a",
    WPG: "#4f86c6", WSH: "#c8102e",
  };

  // Short keys in games.json -> names used throughout the page.
  const KEYS = {
    oppon: "opponent_abbrev", home: "home_game",
    edm_score: "oilers_score", opp_score: "opponent_score", ot: "decided_in",
    g: "goals", a: "assists", sog: "shots", "+/-": "plus_minus", ppp: "power_play_points",
  };

  // games.json stores only raw facts and omits empty keys (see scrape.py).
  // Fill in everything derivable so the rest of the page sees full objects:
  //   completed: false for upcoming games (no score yet)
  //   goals/assists: 0 for a missed game, null for an upcoming one
  // Each game's `id` (the NHL game id) is for scrape.py's checks; the page
  // ignores it. Changes the game objects in place.
  function enrichGames(games) {
    let total = 0;
    games.forEach((g, i) => {
      for (const [short, long] of Object.entries(KEYS)) {
        if (short in g) { g[long] = g[short]; delete g[short]; }
      }
      g.game_num = i + 1;
      g.opponent_full = TEAMS[g.opponent_abbrev] ?? g.opponent_abbrev;
      g.completed = g.oilers_score !== undefined;
      g.oilers_score ??= null;
      g.opponent_score ??= null;
      g.decided_in ??= g.completed ? "REG" : null;
      if (g.completed) {
        g.goals ??= 0;
        g.assists ??= 0;
        total += g.goals + g.assists;
        g.total_points_to_date = total;
      } else {
        g.goals = g.assists = g.total_points_to_date = null;
      }
    });
  }

  // ---- Point streaks ----

  // A point streak is consecutive games played with at least one point.
  // Games he didn't play (injury etc.) neither extend nor break it.
  function computeStreaks(completed) {
    let run = null; // { len, pts, start, end }
    let best = null;
    for (const g of completed) {
      if (!g.played) continue;
      const pts = g.goals + g.assists;
      if (pts > 0) {
        run = run ? { ...run, len: run.len + 1, pts: run.pts + pts, end: g } : { len: 1, pts, start: g, end: g };
        if (!best || run.len > best.len) best = run; // earliest wins ties
      } else {
        run = null;
      }
    }
    return { current: run, best };
  }

  // ---- History table ----

  // Keep each player's highest season. The projected row is always kept;
  // if it beats McDavid's previous best, that older season drops out.
  function bestPerPlayer(sortedRows) {
    const seen = new Set();
    return sortedRows.filter(r => {
      if (r.projected) { seen.add(r.player); return true; }
      if (seen.has(r.player)) return false;
      seen.add(r.player);
      return true;
    });
  }

  // The history table's rows, best first, each with `rank` and `tied` added
  // (competition ranking: ties share a rank, the next rank skips ahead). The
  // projected row goes ahead of any historical season with the same total.
  // bestOnly keeps each player's best season (see bestPerPlayer).
  function rankRows(rows, bestOnly) {
    let sorted = [...rows].sort(
      (x, y) => y.pts - x.pts || (y.projected ? 1 : 0) - (x.projected ? 1 : 0));
    if (bestOnly) sorted = bestPerPlayer(sorted);
    return sorted.map(r => ({
      ...r,
      rank: sorted.findIndex(o => o.pts === r.pts) + 1,
      tied: sorted.filter(o => o.pts === r.pts).length > 1,
    }));
  }

  // ---- Halfway mark ----

  // His numbers at the halfway game (number `halfway`) and in the second half
  // so far, or null before the halfway game is completed. `completed` is the
  // enriched completed games. second.rate and second.trend are null until he
  // has played a second-half game; trend compares second.rate with rate1.
  // paceThen is the projection as it stood after the halfway game.
  function halfwayStats(completed, halfway) {
    const half = completed[halfway - 1];
    if (!half) return null;
    const sum = (gs, k) => gs.reduce((s, g) => s + (g.played ? g[k] : 0), 0);
    const first = completed.slice(0, halfway);
    const gp1 = first.filter(g => g.played).length;
    const pts1 = half.total_points_to_date;
    const rate1 = gp1 ? pts1 / gp1 : 0;
    const paceThen = Math.round(pts1 + rate1 * halfway);
    const diff = pts1 - GOAL / 2;

    const second = completed.slice(halfway);
    const gp2 = second.filter(g => g.played).length;
    const pts2 = sum(second, "goals") + sum(second, "assists");
    const rate2 = gp2 ? pts2 / gp2 : null;
    const trend = rate2 === null ? null
      : rate2 > rate1 ? "up from" : rate2 < rate1 ? "down from" : "level with";
    return {
      pts1, gp1, rate1, paceThen,
      goals1: sum(first, "goals"), assists1: sum(first, "assists"), diff,
      second: { games: second.length, gp: gp2, pts: pts2, rate: rate2, trend },
    };
  }

  return {
    GOAL, RECORD, CAREER_BEST, DIAL_MAX, dialAngle,
    plural, project, projectAt, BEST_SEASON, paceSeries, chartStops, bestSeasonLine, projectSplit, heroNote, chaseText,
    visitDelta, seasonRankText, whatIfTotal,
    optionText, tooltipLine,
    localGameDay, isOtherDay, whenText, countdownParts, fmtDay, dueForCheck,
    seasonLabel, TEAMS, TEAM_COLORS, KEYS, enrichGames, computeStreaks, bestPerPlayer, rankRows, halfwayStats,
  };
})();
if (typeof module === "object") module.exports = Core;
