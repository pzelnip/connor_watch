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

  return { plural, project, projectAt, projectSplit, chaseText };
})();
if (typeof module === "object") module.exports = Core;
