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

  return { plural, project, projectAt };
})();
if (typeof module === "object") module.exports = Core;
