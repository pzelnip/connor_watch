# Load-time optimizations, December 2026

Three changes made the live site fill in about a third faster on a slow phone,
and cut the first-visit download by about a quarter. Fast connections gain
little, and repeat visits are unchanged.

Measured on <https://connor.watch/> just before and just after the deploy.
Each figure is the median of 12 loads:

| First visit                                      | Before   | After    | Change |
| ------------------------------------------------ | -------- | -------- | ------ |
| **Slow phone:** first paint, with the projection | 468 ms   | 470 ms   | none   |
| **Slow phone:** everything filled in             | 877 ms   | 593 ms   | -32%   |
| **Slow phone:** download                         | 145.7 KB | 104.2 KB | -28%   |
| **Desktop:** first paint, with the projection    | 150 ms   | 178 ms   | +28 ms |
| **Desktop:** everything filled in                | 180 ms   | 163 ms   | -17 ms |
| **Desktop:** download                            | 174.3 KB | 132.6 KB | -24%   |

"Everything filled in" is when the cards, chart, tables and footer are drawn.
The projection itself is in the HTML (`prerender.py` puts it there), so it
shows at first paint.

## What changed

### 1. Ask for the data earlier (`f0d87bb`)

The page only asked for `games.json` once `core.js` had loaded and the page's
script ran. A one-line script in the `<head>` now starts that request straight
away. On the slow phone it starts at 227 ms instead of 521 ms. In local trials,
starting this request early was the biggest of the three speed gains.

`<link rel="preload">` is the usual way to do this, but it was wrong here. The
page fetches `games.json` with `no-cache` so that visitors always see current
numbers, and a preload ignores that:

- Chromium reused its cached copy, so a returning visitor could see data up to
  10 minutes old.
- Firefox and WebKit (Safari's engine) downloaded the file twice.

The script makes one request, with fresh data, in all three.

### 2. Trim the fonts (`9119e95`)

The six font files held many characters the page never shows. They now keep
ASCII, the punctuation and arrows the page uses, and accented Latin letters,
because dates are written in the visitor's own language.
`scripts/fetch_fonts.sh` does the trimming.

### 3. Minify at deploy time (`9c08330`)

`scripts/minify.py` shrinks the CSS and JavaScript in the deployed copy. The
files in `docs/` stay readable.

### Where the bytes went

Compressed sizes as downloaded, including response headers:

| File         | Before  | After   |
| ------------ | ------- | ------- |
| `index.html` | 41.7 KB | 26.3 KB |
| `core.js`    | 8.3 KB  | 4.0 KB  |
| Six fonts    | 86.8 KB | 64.6 KB |

## What didn't improve

- **First paint on desktop is slightly later.** On a fast connection the data
  now usually arrives before the browser first paints, so the page draws once,
  complete, instead of drawing a shell and then filling it in. That was so in
  10 of 12 loads, against 1 of 12 before. A local test that alternated the old
  and new builds showed the same trade: first paint 20 ms later, the full page
  18 ms sooner.
- **Repeat visits** were already fast (241 ms before and 236 ms after on the
  slow phone), since everything but `games.json` comes from the browser's
  cache. GitHub Pages limits that cache to 10 minutes. These repeat visits came
  straight after the first, so later ones weren't measured.
- **Lighthouse** already scored 100, and still does. Its page weight fell from
  177 KB to 135 KB; its paint times didn't change beyond the usual variation.

## How it was measured

`measure.py` loads the live site in headless Chromium, in a fresh browser
context each time. The slow phone is a 390-pixel-wide screen with 150 ms of
latency, 1.6 Mbps down and a CPU slowed 4x. The desktop isn't slowed.

To repeat it (it needs uv, and Playwright's Chromium, which `make smoke`
installs):

```sh
uv run --no-project --with playwright==1.66.1 performance/measure.py out.json
```

Every sample is in [`2026-12-28-before.json`](2026-12-28-before.json) (build
`79117b2`) and [`2026-12-28-after.json`](2026-12-28-after.json) (build
`9c08330`).

Some limits: this is one computer on one connection, not real visitors, and
only Chromium was timed. Compare runs made on the same machine at about the
same time, rather than against these numbers.

## Ideas not pursued

- **Put `core.js` and `games.json` inside the page.** In local trials this was
  a little faster still, but the data could then be up to 10 minutes old,
  cached with the page.
- **Shrink `games.json`.** It's only about 2.5 KB compressed.
- **A CDN such as Cloudflare in front.** It would allow longer caching and
  better compression, but it's another service to run.
