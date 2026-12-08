// Pure functions shared by index.html and the Node tests (tests/js/). No DOM
// access and no globals: anything that varies, including the current time,
// comes in as an argument. index.html loads this as a classic script before
// its own, and Node loads it with require().
const Core = (() => {
  // "1 Goal" vs "0 Goals" / "2 Goals".
  const plural = (n, word) => (n === 1 ? word : `${word}s`);

  // Current total plus his per-game rate over every remaining game.
  // Games he already missed count as zero; they can't be made up.
  // prerender.py uses the same formula; keep the two in step.
  function project(current, gp, remaining) {
    return current + (gp ? current / gp : 0) * remaining;
  }

  // The same projection as it stood after the first `n` completed games.
  // The chart and the game log use it to label each game's "pace after".
  function projectAt(games, n) {
    const played = games.slice(0, n).filter(g => g.played);
    if (!played.length) return 0;
    const pts = played.reduce((s, g) => s + g.goals + g.assists, 0);
    return pts + pts / played.length * (games.length - n);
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

  // The line under the hero: what it takes to reach 200, or Gretzky's 215.
  // Returns HTML. s is { points, projPoints, remaining, perGame }.
  function chaseText({ points, projPoints, remaining, perGame }) {
    if (remaining === 0) {
      if (points > 215) return `Finished with <b>${points}</b>, a new NHL record.`;
      if (points === 215) return `Finished with <b>215</b>, level with Gretzky's record.`;
      if (points >= 200) return `Finished with <b>${points}</b>, <b>${215 - points}</b> short of Gretzky's 215.`;
      return `Finished with <b>${points}</b>, <b>${200 - points}</b> short of 200.`;
    }
    const games = `<b>${remaining}</b> ${plural(remaining, "game")}`;
    if (points > 215) return `<b>${points}</b> points: past Gretzky's record of 215 with ${games} to go.`;
    if (points === 215) return `<b>215</b> points: level with Gretzky's record with ${games} to go.`;
    if (projPoints > 200) {
      const toRecord = 215 - points;
      return `On pace for <b>200+</b>. Gretzky's record (215) needs <b>${toRecord}</b> more in ${games} ` +
        `(<b>${(toRecord / remaining).toFixed(2)}</b> per game).`;
    }
    const need = 200 - points;
    return `To reach 200 he needs <b>${need}</b> more points in ${games} ` +
      `(<b>${(need / remaining).toFixed(2)}</b> per game, against his <b>${perGame.toFixed(2)}</b>).`;
  }

  // Text for one game, shared by the season strip, the game log dropdown and
  // the chart tooltip. Dates come in already formatted, so these don't depend
  // on the viewer's locale or time zone. A tentative game's stats come from
  // the box score because his game log hasn't caught up; each says so.
  const provisional = g => g.played && g.tentative;

  // The result part of a strip cell's label: "2 points", "2 points,
  // provisional", "did not play" or "upcoming".
  function resultText(g) {
    if (!g.completed) return "upcoming";
    if (!g.played) return "did not play";
    const pts = g.goals + g.assists;
    return `${pts} ${plural(pts, "point")}${provisional(g) ? ", provisional" : ""}`;
  }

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

  // Format a Date. Intl formatters are costly to build, so keep one per
  // locale and set of options. `locale` undefined means the viewer's own.
  const dayFormats = new Map();
  function fmtDay(date, opts, locale) {
    const key = JSON.stringify([locale ?? null, opts]);
    let fmt = dayFormats.get(key);
    if (!fmt) dayFormats.set(key, fmt = new Intl.DateTimeFormat(locale, opts));
    return fmt.format(date);
  }

  return {
    plural, project, projectAt, projectSplit, chaseText,
    resultText, optionText, tooltipLine,
    localGameDay, isOtherDay, whenText, fmtDay,
  };
})();
if (typeof module === "object") module.exports = Core;
