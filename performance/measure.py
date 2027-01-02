#!/usr/bin/env python3
"""Measure how fast the live site loads, in headless Chromium.

    uv run --no-project --with playwright==1.66.1 performance/measure.py OUT.json [URL]

Loads the page RUNS times for each profile, alternating between them, each
time in a fresh browser context (so nothing is cached), then once more in the
same context as a repeat visit. Prints medians and writes every sample to
OUT.json. "filled" is when the cards, chart, tables and footer are all drawn.
"""
import json
import re
import statistics
import sys
from datetime import UTC, datetime

from playwright.sync_api import sync_playwright

RUNS = 12
PROFILES = {
    # Lighthouse's "slow 4G" figures, and a CPU slowed 4x.
    "slow phone": {"viewport": {"width": 390, "height": 844}, "slow": True},
    "desktop": {"viewport": {"width": 1280, "height": 900}, "slow": False},
}
OBSERVE = """
window.perf = {cls: 0};
new PerformanceObserver(l => { for (const e of l.getEntries()) perf.lcp = e.startTime; })
  .observe({type: 'largest-contentful-paint', buffered: true});
new PerformanceObserver(l => { for (const e of l.getEntries()) perf.cls += e.value; })
  .observe({type: 'layout-shift', buffered: true});
const timer = setInterval(() => {
  if (document.querySelector('#footer')?.textContent.includes('Projections assume')) {
    perf.filled = performance.now();
    clearInterval(timer);
  }
}, 5);
"""
COLLECT = """() => {
  const at = name => performance.getEntriesByType('resource').find(e => e.name.includes(name));
  const nav = performance.getEntriesByType('navigation')[0];
  return {...perf, fcp: performance.getEntriesByName('first-contentful-paint')[0]?.startTime,
          ttfb: nav.responseStart, data_start: at('games.json')?.startTime,
          data_end: at('games.json')?.responseEnd};
}"""


def visit(page, cdp, url):
    urls, sizes = {}, {}

    def on_response(e):
        urls[e["requestId"]] = e["response"]["url"]

    def on_finished(e):
        sizes[e["requestId"]] = e["encodedDataLength"]

    cdp.on("Network.responseReceived", on_response)
    cdp.on("Network.loadingFinished", on_finished)
    page.goto(url, wait_until="load")
    page.wait_for_function("window.perf.filled")
    page.wait_for_timeout(700)
    cdp.remove_listener("Network.responseReceived", on_response)
    cdp.remove_listener("Network.loadingFinished", on_finished)
    files = {}
    for id_, size in sizes.items():
        name = urls.get(id_, "")
        if name.startswith(url):
            files[re.sub(r"\?.*", "", name[len(url):]) or "index.html"] = size
    return {**page.evaluate(COLLECT), "bytes": sum(files.values()), "files": files}


def throttle(cdp):
    cdp.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": 150,
        "downloadThroughput": 1.6e6 / 8, "uploadThroughput": 750e3 / 8})
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})


def visit_twice(browser, profile, url):
    """A first and a repeat visit in one fresh context, as (samples, build)."""
    p = PROFILES[profile]
    context = browser.new_context(viewport=p["viewport"], is_mobile=p["slow"],
                                  device_scale_factor=2)
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    cdp.send("Network.enable")
    if p["slow"]:
        throttle(cdp)
    page.add_init_script(OBSERVE)
    runs = [{"profile": profile, "visit": kind, **visit(page, cdp, url)}
            for kind in ("first", "repeat")]
    build = page.locator("#version-sha").inner_text()
    context.close()
    return runs, build


def measure(url):
    """Every sample, with the site's build and the browser's version."""
    runs = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        version = browser.version
        for _ in range(RUNS):
            for profile in PROFILES:
                samples, build = visit_twice(browser, profile, url)
                runs += samples
        browser.close()
    return runs, build, version


def medians(rs):
    """Like "ttfb 31 [29-35], ..., bytes 180000 [180000-180000] cls 0.001"."""
    cells = []
    for key in ("ttfb", "fcp", "lcp", "data_start", "data_end", "filled", "bytes"):
        values = [r[key] for r in rs]
        q = statistics.quantiles(values, n=4)
        cells.append(f"{key} {statistics.median(values):.0f} [{q[0]:.0f}-{q[2]:.0f}]")
    return f"{', '.join(cells)} cls {statistics.median(r['cls'] for r in rs):.3f}"


def print_medians(runs):
    for profile in PROFILES:
        for kind in ("first", "repeat"):
            rs = [r for r in runs if (r["profile"], r["visit"]) == (profile, kind)]
            print(f"{profile}, {kind}: {medians(rs)}")


def main():
    out = sys.argv[1]
    url = sys.argv[2] if len(sys.argv) > 2 else "https://connor.watch/"
    runs, build, version = measure(url)
    result = {"url": url, "build": build, "measured": datetime.now(UTC).isoformat(timespec="seconds"),
              "chromium": version, "runs": runs}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f)
    print(f"{url} build {build}, {RUNS} runs each")
    print_medians(runs)


if __name__ == "__main__":
    main()
