"""Cells for notebook 05 (the planning dashboard: how it is built, what it checks, and what it shows). Imported by build_notebooks.py."""

SETUP05 = '''\
from pathlib import Path
import json
import math
import subprocess
import sys
import numpy as np
import pandas as pd
from IPython.display import Image, display

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
from dashboard import connect

pd.set_option("display.width", 170, "display.max_columns", 20)
con = connect()                       # loads the published forecasts and runs sql/08_dashboard.sql
sql = lambda s: con.sql(s).df()
'''

NB05 = [
    ("md", """\
# 05 · The planning dashboard
Finance asked for a 13-week revenue number and a range the cash plan can survive; the stores asked for 28 days of units. This
notebook builds [`dashboard/tamarind_planning_cockpit.html`](../dashboard/tamarind_planning_cockpit.html), a single file with no
external requests, and checks it twice: 14 tie-outs in Python before the page is written, then a headless browser that uses it.

Nothing is refitted here. `sql/08_dashboard.sql` reads the forecasts published on day 4, and the ranges are sized exactly as in
notebook 04."""),
    ("code", SETUP05),
    ("md", "## 1. Build the page (it is only written if every check passes)"),
    ("code", """\
r = subprocess.run([sys.executable, str(ROOT / "src/dashboard.py")], capture_output=True, text=True, cwd=ROOT)
print(r.stdout[-2400:]); print("exit code", r.returncode)
assert r.returncode == 0, r.stderr"""),
    ("md", """\
## 2. The numbers on the page
The live forecast was made on 30 Nov 2026 for the 13 weeks to 28 Feb 2027. The weekly range is the forecast times the 10th and 90th
percentile of the 208 backtest log errors. The 13-week total gets its own range, from the 16 backtest quarters: weekly errors
partly cancel over a quarter, so adding up 13 weekly ranges would overstate it."""),
    ("code", """\
live = sql("SELECT week_start, festival, forecast, bar_forecast FROM dash_rev WHERE purpose = 'live' ORDER BY week_start")
org = sql("SELECT * FROM dash_origin_scores ORDER BY origin_id")
bt = sql("SELECT * FROM dash_rev WHERE purpose = 'backtest'")
q10, q90 = np.quantile(bt.log_err, [.1, .9])
t10, t90 = np.quantile(org[org.purpose == "backtest"].total_log_err, [.1, .9])
plan = live.forecast.sum()
print(f"13-week plan (ETS): Rs {plan / 1e7:.2f} cr; 80% range Rs {plan * math.exp(t10) / 1e7:.2f} cr to Rs {plan * math.exp(t90) / 1e7:.2f} cr")
print(f"same weeks last year: Rs {live.bar_forecast.sum() / 1e7:.2f} cr ({live.bar_forecast.sum() / plan - 1:+.1%} on the plan)")
print(f"weekly 80% range: forecast {math.exp(q10) - 1:+.1%} to {math.exp(q90) - 1:+.1%};  quarterly: {math.exp(t10) - 1:+.1%} to {math.exp(t90) - 1:+.1%}")
print(f"spread of the 16 quarterly errors: sd {org[org.purpose == 'backtest'].total_log_err.std():.3f} in logs")
print(live.assign(forecast_lakh=live.forecast / 1e5, bar_lakh=live.bar_forecast / 1e5)[["week_start", "festival", "forecast_lakh", "bar_lakh"]].to_string(index=False, float_format=lambda x: f"{x:.1f}"))"""),
    ("md", """\
**Reading it.** ETS plans Rs 19.40 cr, Rs 0.82 cr (4.1%) under a copy of last year, and below it in every one of the 13 weeks. That
fits the damped trend: like-for-like growth slowed from +12.7% to +8.0% before the holdout, while a copy of last year scaled to
today's level keeps last year's pattern. The quarterly range (-5.3% to +3.3%) is much narrower than the weekly one (-7.6% to +6.5%), and it is built from
only 16 quarters, so its edges are rough."""),
    ("md", """\
## 3. A range option that looked smarter and did worse
Festival weeks are where ETS misses (notebook 04). Sizing them from their own 26 backtest errors seems the obvious fix. The holdout
says otherwise. This option was added after the holdout had been seen, so it can only be tested there, not chosen there, and the
page keeps the pre-registered pooled range."""),
    ("code", """\
ho = sql("SELECT * FROM dash_rev WHERE purpose = 'holdout' ORDER BY horizon")
spread = {k: np.quantile(bt.log_err[m], [.1, .9]) for k, m in [("all", bt.log_err == bt.log_err), ("festival", bt.festival_week), ("other", ~bt.festival_week)]}
for k, (a, b) in spread.items():
    print(f"{k:>8} weeks: n = {int((bt.festival_week if k == 'festival' else ~bt.festival_week if k == 'other' else bt.log_err == bt.log_err).sum()):3d}, 80% range {math.exp(a) - 1:+.1%} to {math.exp(b) - 1:+.1%}")
def held(split):
    rows = []
    for r in ho.itertuples():
        a, b = spread["festival" if (split and r.festival_week) else "other" if split else "all"]
        rows.append({"week": r.week_start, "festival": r.festival, "error": r.forecast / r.actual - 1, "inside": r.forecast * math.exp(a) <= r.actual <= r.forecast * math.exp(b)})
    return pd.DataFrame(rows)
p, s = held(False), held(True)
print(f"\\nholdout weeks inside the 80% range: same spread {p.inside.sum()} of 13, festival weeks on their own spread {s.inside.sum()} of 13")
print(p.assign(inside_split=s.inside).to_string(index=False, formatters={"error": "{:+.1%}".format}))"""),
    ("md", """\
**Reading it.** The 26 festival-week errors are skewed: ETS was mostly low in festival weeks, so their 80% range runs from -0.8%
to +32.7%. On the holdout that range missed weeks where ETS was a little high in a festival week, and the split held in 9 of 13
weeks against 11 for the pooled range. A Diwali week and a Christmas week are not the same kind of week; pooling them into one
"festival" spread is the mistake. The page shows the option and its holdout result, so a planner can see why it is off."""),
    ("md", "## 4. The scenario inputs come from the marts\nClosing a store removes its share of the last 13 weeks' sales. The share and the per-origin scores are SQL (window functions in `sql/08`)."),
    ("code", """\
print(sql("SELECT store_id, round(net_sales / 1e7, 2) AS sales_cr, round(share * 100, 1) AS share_pct, size_rank FROM dash_store_share ORDER BY size_rank").to_string(index=False))
print()
print(org[["purpose", "origin", "wape", "bar_wape", "model_wins", "backtest_wins_so_far", "wape_rank"]].to_string(index=False, float_format=lambda x: f"{x:.4f}"))"""),
    ("md", "## 5. Store demand: the next 28 days against the last 28"),
    ("code", """\
cat = sql(\"\"\"SELECT category, sum(next28) AS prophet_28d, sum(bar_next28) AS last4_rule_28d, sum(last28) AS last_28d,
                   sum(next28) / sum(last28) - 1 AS change, sum(abs_err) / sum(bt_actual) AS bt_wape, sum(bar_abs_err) / sum(bt_actual) AS bt_bar_wape
            FROM dash_demand_pair GROUP BY ALL ORDER BY change\"\"\")
print(cat.to_string(index=False, formatters={"change": "{:+.1%}".format, "bt_wape": "{:.1%}".format, "bt_bar_wape": "{:.1%}".format, "prophet_28d": "{:,.0f}".format, "last4_rule_28d": "{:,.0f}".format, "last_28d": "{:,.0f}".format}))
tot = sql("SELECT sum(next28) AS n, sum(last28) AS l FROM dash_demand_pair")
print(f"\\nall categories: Prophet {tot.n[0]:,.0f} units against {tot.l[0]:,.0f} in the last 28 days ({tot.n[0] / tot.l[0] - 1:+.1%})")
pr = sql("SELECT store_id, category, next28 / last28 - 1 AS change, bt_wape, bt_bar_wape FROM dash_demand_pair")
print(f"pairs where Prophet beat the 4-weekday rule on the backtest: {(pr.bt_wape < pr.bt_bar_wape).sum()} of {len(pr)}")
print(pr.sort_values("change").head(5).to_string(index=False, float_format=lambda x: f"{x:+.3f}"))"""),
    ("md", """\
**Reading it.** The 4-weekday rule is, by construction, the last 28 days again, and those 28 days (2 to 29 Nov) contain Diwali.
Prophet plans 5.9% fewer units overall, 17.8% fewer Snacks & Sweets and 13.0% fewer Beverages, and slightly more Personal Care (+5.6%) and
Bakery (+4.4%); Personal Care is one of the categories that payday lifts (notebook 02), and the window starts with a payday week.
Ordering by the rule would mean ordering for a festival that is over. Prophet beat the rule on the backtest in 84 of the 96
store-category pairs."""),
    ("md", "## 6. Browser check and screenshots\nHeadless Chromium opens the page, compares its numbers with the build, drives every control, and fails on any JavaScript error or sideways scroll at 390 px."),
    ("code", """\
r = subprocess.run([sys.executable, str(ROOT / "src/screenshot_dashboard.py")], capture_output=True, text=True, cwd=ROOT)
print(r.stdout); print("exit code", r.returncode)
assert r.returncode == 0, r.stderr"""),
    ("code", """\
for f in ["05_cockpit.png", "05_scrubber.png", "05_store_demand.png"]:
    display(Image(filename=str(ROOT / "images" / f), width=900))"""),
]
