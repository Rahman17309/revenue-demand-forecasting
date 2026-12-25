"""Browser check for dashboard/tamarind_planning_cockpit.html (headless Chromium via Playwright), then screenshots.

Fails (non-zero exit) if:
  - the page logs a JavaScript error or a console error,
  - with no scenario set, the page's 13-week plan and range differ from the Python headline in dashboard/checks.json,
  - a scenario does not move the plan by the expected amount (like-for-like +3%; closing the largest store for 4 weeks),
  - the festival "own spread" option does not show the holdout coverage the build computed,
  - any of the 17 forecast dates in the scrubber does not render, or the holdout does not show 11 of 13 weeks in range,
  - any of the 96 store x category cells does not draw its demand chart,
  - the page scrolls sideways at 390 px wide.

Screenshots (deviceScaleFactor 2) go to images/05_*.png; results to dashboard/browser_check.json.
Run:  python src/screenshot_dashboard.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "dashboard/tamarind_planning_cockpit.html").as_uri()
IMG = ROOT / "images"


def main() -> None:
    head = json.loads((ROOT / "dashboard/checks.json").read_text())["headline"]
    errors, results = [], []

    def check(name, ok, detail=""):
        results.append({"check": name, "passed": bool(ok), "detail": str(detail)})
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(PAGE)
        page.wait_for_selector("#fan svg")
        page.wait_for_timeout(800)

        st = page.evaluate("window.__cockpit.state()")
        ok = all(abs(st[k] - head[h]) < 13 for k, h in [("plan", "plan_13w"), ("lo", "plan_lo80"), ("hi", "plan_hi80"), ("bar", "bar_13w")])
        check("default plan and 80% range match the Python build (within rupee rounding of 13 weeks)", ok, f"plan {st['plan']:,.0f} vs {head['plan_13w']:,.0f}")
        check("headline shows the plan in crore", f"Rs {head['plan_13w'] / 1e7:.2f} cr" in page.inner_text("#headline"), page.inner_text("#headline"))

        s1 = page.evaluate("window.__cockpit.set({lfl: 3})")
        check("like-for-like +3% moves the plan by +3%", abs(s1["plan"] / st["plan"] - 1.03) < 1e-9, f"{s1['plan'] / st['plan'] - 1:+.4%}")
        s2 = page.evaluate("""(() => { const st = window.__cockpit.set({lfl: 0, store: 'S04', weeks: 4});
                                        return {plan: st.plan, first4: st.weeks.slice(0, 4).reduce((a, w) => a + w.f, 0)}; })()""")
        base4 = sum(w["f"] for w in st["weeks"][:4])
        check("closing S04 for 4 weeks removes its share of those 4 weeks only", abs((st["plan"] - s2["plan"]) - (base4 - s2["first4"])) < 1
              and s2["first4"] < base4, f"-Rs {st['plan'] - s2['plan']:,.0f}")
        page.evaluate("window.__cockpit.set({store: '', weeks: 0, split: 1})")
        check("own-spread note shows the build's holdout coverage", f"{int(head['holdout_cover_split'])} of 13" in page.inner_text("#split-s"), page.inner_text("#split-s")[:90])
        page.evaluate("window.__cockpit.set({split: 0, level: 80})")

        bad = []
        n = page.evaluate("window.__cockpit.origins")
        for i in range(n):
            page.evaluate(f"window.__cockpit.scrub({i})")
            lines = page.locator("#bt svg path").count()
            if page.get_attribute("#bt", "data-rendered") != str(i + 1) or lines < 4:
                bad.append(f"{i + 1}: paths={lines}")
        check(f"all {n} forecast dates render in the scrubber", n == 17 and not bad, "; ".join(bad))
        check("holdout shows 11 of 13 weeks inside the 80% range", page.get_attribute("#bt", "data-inside") == "11", page.get_attribute("#bt", "data-inside"))

        pairs = page.evaluate("window.__cockpit.pairs")
        bad = [k for k in pairs if page.evaluate(f"(window.__cockpit.pick({json.dumps(k)}), document.getElementById('dem').dataset.rendered)") != k]
        check(f"all {len(pairs)} store x category cells draw their demand chart", len(pairs) == 96 and not bad, ", ".join(bad[:5]))
        page.click("#heat button[data-k='S11|Snacks & Sweets']")
        check("clicking a heat-map cell selects it", "S11 · Snacks & Sweets" in page.inner_text("#d-title"))

        page.evaluate("window.__cockpit.pick('S04|Snacks & Sweets'); window.__cockpit.scrub(16); window.__cockpit.set({})")
        page.wait_for_timeout(500)
        page.screenshot(path=str(IMG / "05_dashboard_full.png"), full_page=True)
        page.locator(".cockpit").screenshot(path=str(IMG / "05_cockpit.png"))
        page.locator("#trust .scrub").screenshot(path=str(IMG / "05_scrubber.png"))
        page.locator("#demand .dgrid").screenshot(path=str(IMG / "05_store_demand.png"))
        page.evaluate("window.__cockpit.set({lfl: -3, store: 'S04', weeks: 6, floor: 140})")
        page.wait_for_timeout(500)
        page.locator(".cockpit").screenshot(path=str(IMG / "05_scenario.png"))

        mob = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mp = mob.new_page()
        mp.on("pageerror", lambda e: errors.append(f"pageerror (390 px): {e}"))
        mp.goto(PAGE)
        mp.wait_for_selector("#fan svg")
        mp.wait_for_timeout(800)
        sw = mp.evaluate("document.documentElement.scrollWidth")
        check("no sideways scroll at 390 px", sw <= 390, f"scrollWidth {sw}")
        mp.screenshot(path=str(IMG / "05_mobile.png"), full_page=False)
        browser.close()

    check("no JavaScript or console errors", not errors, "; ".join(errors[:3]))
    failed = [r for r in results if not r["passed"]]
    (ROOT / "dashboard/browser_check.json").write_text(json.dumps({"passed": len(results) - len(failed), "total": len(results), "checks": results}, indent=2) + "\n")
    print(f"\n{len(results) - len(failed)}/{len(results)} browser checks passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
