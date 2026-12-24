"""Cells for notebook 03 (SQL deep-dive: backtest splits, point-in-time features, baselines). Imported by build_notebooks.py."""

SETUP03 = '''\
from pathlib import Path
import sys
import duckdb
import numpy as np
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import pandas as pd
from scipy.stats import binomtest

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
from build_features import connect, SQL

IMG = ROOT / "images"
pd.set_option("display.width", 170, "display.max_colwidth", 110, "display.max_columns", 24)
INK, MUTED, BLUE, ORANGE, TEAL, GREY, RED = "#1b2430", "#667085", "#2a5fb8", "#d9730d", "#0e8f7e", "#c3c9d2", "#b42318"
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e6e9ee", "axes.axisbelow": True, "axes.edgecolor": GREY, "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "ytick.left": False, "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold"})

# the same SQL that src/build_features.py runs, so every table below can be queried here
con = connect()
for f in sorted(SQL.glob("0[1-6]_*.sql")):
    con.execute(f.read_text())
sql = lambda s: con.sql(s).df()
print("SQL files:", ", ".join(f.name for f in sorted(SQL.glob("0[1-6]_*.sql"))))
print(sql("SELECT table_name, estimated_size AS approx_rows FROM duckdb_tables() ORDER BY table_name").to_string(index=False))
'''

NB03 = [
    ("md", """\
# 03 · SQL deep-dive: honest backtest splits, point-in-time features and the bar to beat

**Question:** before Thursday's models, what exactly may each backtest forecast know, and how good is a forecast that a
planner could build in a spreadsheet?

Everything here is DuckDB SQL in [`sql/`](../sql), run in order by `src/build_features.py`:

| File | What it builds |
|---|---|
| `01_backtest_origins.sql` | the Monday each backtest forecast is made, its training window and the weeks it is scored on |
| `02_revenue_weekly.sql` | weekly sales per store-day, planned store-days, payday days and festival offsets |
| `03_revenue_asof.sql` | one row per origin x week ahead with every input as it stood on the origin |
| `04_demand_asof.sql` | the same for store x category x day, 28 days ahead |
| `05_naive_scores.sql` | two baselines per forecast, scored by horizon, festival and category |
| `06_checks.sql` | 13 checks that stop the build if any input was known on or after its origin |

Only backtest origins are scored. The final 13 weeks (from 31 Aug 2026) get feature rows, so Thursday's models can use them,
but no score is computed on them until a model has been chosen."""),
    ("code", SETUP03),

    # ------------------------------------------------------------------ 1 origins
    ("md", """\
## 1. Where each backtest forecast starts and stops
`01_backtest_origins.sql` builds the windows from a small spec with `generate_series` in a `LATERAL` join. Writing the plan as
SQL exposed a problem in it: counting "104 to 172 weeks of history" from the start of *repaired demand* (3 Jul 2023) would push
the last demand windows into the holdout. Counting from the first day of data keeps all 34 windows clear, so that is the rule,
and demand models get 13 fewer weeks of repaired history than the week count says (91 to 159)."""),
    ("code", """\
o = sql("SELECT * FROM backtest_origins ORDER BY model DESC, origin")
print(o.to_string(index=False))
print()
print(sql(\"\"\"SELECT model, purpose, count(*) AS windows, min(origin) AS first_origin, max(test_end) AS last_scored_day,
                 min(training_weeks) AS min_training_weeks, max(training_weeks) AS max_training_weeks
          FROM backtest_origins GROUP BY ALL ORDER BY model DESC, purpose\"\"\").to_string(index=False))"""),
    ("code", """\
fig, axes = plt.subplots(2, 1, figsize=(9.4, 6.4), sharex=True, gridspec_kw={"height_ratios": [18, 22]})
hold = pd.Timestamp("2026-08-31")
for ax, model in zip(axes, ["revenue", "demand"]):
    d = o[o.model == model].reset_index(drop=True)
    for i, r in d.iterrows():
        y = len(d) - i
        col = BLUE if r.purpose == "backtest" else (ORANGE if r.purpose == "holdout" else TEAL)
        ax.barh(y, (r.train_end - r.train_start).days + 1, left=r.train_start, color="#e6e9ee", height=.62)
        ax.barh(y, (r.test_end - r.origin).days + 1, left=r.origin, color=col, height=.62)
    ax.axvspan(hold, pd.Timestamp("2026-11-29"), color=ORANGE, alpha=.08, lw=0)
    ax.set_yticks([]); ax.grid(False)
    ax.set_title(f"{model.capitalize()}: {sum(d.purpose == 'backtest')} backtest windows of {d.horizon_weeks.iloc[0]} weeks", fontsize=11)
axes[0].text(hold + pd.Timedelta(days=4), 18.2, "final holdout", color=ORANGE, va="bottom")
fig.legend(handles=[Patch(color="#e6e9ee", label="training data"), Patch(color=BLUE, label="backtest: scored now"), Patch(color=ORANGE, label="holdout: scored once, later"),
                    Patch(color=TEAL, label="live forecast")], frameon=False, loc="lower center", ncol=4, bbox_to_anchor=(.5, -.04))
axes[1].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
fig.suptitle("Every backtest window ends before the final holdout starts", x=.125, ha="left", fontweight="bold", fontsize=13)
plt.savefig(IMG / "03_backtest_windows.png"); plt.show()"""),

    # ------------------------------------------------------------------ 2 point in time
    ("md", """\
## 2. What a forecast knew on its origin
The key join is DuckDB's `ASOF JOIN`: for each origin it picks the latest row *strictly before* the origin, so the level
can never include the forecast week itself.

```sql
SELECT o.origin_id, l.week_start AS level_week, l.level_8w, l.level_8w_ly
FROM o ASOF JOIN revenue_level l ON o.origin > l.week_start
```

The demand table does the same per store, category and weekday (`ON g.store_id = w.store_id AND g.category = w.category
AND g.weekday = w.weekday AND g.origin > w.date`). Below is the forecast made on 18 Aug 2025 for the weeks around Diwali
(20 Oct 2025): the level, last year's weeks and the offers, as they stood that Monday."""),
    ("code", """\
cols = ["horizon", "week_start", "festivals", "diwali_week_offset", "level_week", "ly_week", "aligned_ly_week", "offer_item_days_known", "offer_item_days_final", "offer_input",
        "naive_forecast", "aligned_naive_forecast", "actual_net_sales"]
x = sql("SELECT * FROM revenue_asof WHERE origin = DATE '2025-08-18' AND horizon BETWEEN 7 AND 11")[cols]
for c in ["naive_forecast", "aligned_naive_forecast", "actual_net_sales"]:
    x[c] = (x[c] / 1e5).round(1)
print("Rs lakh for the three money columns"); print(x.to_string(index=False))"""),
    ("md", """\
In the week before Diwali (`diwali_week_offset = -1`) the plain seasonal naive copies the week of 14 Oct 2024, which was an
ordinary week, because Diwali 2024 fell on 31 Oct. The aligned version copies 21 Oct 2024, the week before *that* Diwali.
For the weeks from 13 Oct, neither forecast saw any of the 12 to 32 offer item-days later planned, because none had been
agreed by 18 Aug; they get the usual level of 29.6 instead.

### How much of the offer calendar could a planner see?
Offers are agreed 30 to 59 days ahead. A backtest that used the final offer calendar would know about offers that did not
exist yet on the origin."""),
    ("code", """\
v = sql("SELECT * FROM offer_visibility")
print(v.to_string(index=False, float_format="%.3f"))
hidden = sql("SELECT sum(offer_item_days_final - offer_item_days_known) AS n, sum(offer_item_days_final) AS total FROM revenue_asof WHERE purpose = 'backtest'").iloc[0]
print(f"\\noffer item-days a final-calendar backtest would have leaked: {int(hidden.n):,} of {int(hidden.total):,} ({hidden.n / hidden.total:.0%})")
fig, ax = plt.subplots(figsize=(8.6, 3.4))
ax.bar(v.weeks_ahead, v.share_known * 100, color=[BLUE if s == 1 else (ORANGE if s > 0 else GREY) for s in v.share_known], width=.7)
for r in v.itertuples():
    ax.text(r.weeks_ahead, r.share_known * 100 + 2, f"{r.share_known:.0%}", ha="center", fontsize=9)
ax.set_xticks(v.weeks_ahead); ax.set_xlabel("weeks ahead of the forecast date"); ax.set_ylabel("share of the final offer calendar known"); ax.set_ylim(0, 112)
ax.set_title(f"From week 10 on, no offer is known yet: {hidden.n / hidden.total:.0%} of offer days would leak in a careless backtest")
plt.savefig(IMG / "03_offer_visibility.png"); plt.show()"""),
    ("md", """\
So the revenue models get the known offers for weeks 1 to 4, a partial calendar for weeks 5 to 9, and the usual offer level
(`usual_offer_item_days`, the average week of the year before the origin) where the calendar is still blank. The 28-day demand
forecast always sees the whole calendar (check 12 below), which is why offers can be a strong demand input but only a weak
13-week revenue input.

## 3. The checks that stop the build
`06_checks.sql` returns one row per check. `build_features.py` exports nothing if any row fails."""),
    ("code", """\
ch = sql("SELECT check_id, passed, name, detail FROM checks ORDER BY check_id")
for r in ch.itertuples():
    print(f"{'PASS' if r.passed else 'FAIL'} {r.check_id:>2} | {r.name} | {r.detail}")
print(f"\\n{ch.passed.sum()}/{len(ch)} checks passed")"""),

    # ------------------------------------------------------------------ 4 revenue baselines
    ("md", """\
## 4. Revenue: how good is "same week last year"?
Two spreadsheet baselines, both scaled by the 8-week level ratio and multiplied by planned store-days:
- **same week last year**: the plan's seasonal naive, fixed on day 1 as the bar to beat;
- **Diwali-aligned last year**: the same, except that in the 9 weeks around Diwali it copies the week at the same distance from
  last year's Diwali.

`05_naive_scores.sql` scores them with `GROUPING SETS`, so one query returns the overall score and the cuts by weeks ahead,
festival week and origin."""),
    ("code", """\
rs = sql("SELECT * FROM naive_scores_revenue")
piv = rs[rs.slice.isin(["all", "festival week"])].pivot_table(index=["slice", "slice_value"], columns="baseline", values="wape")
print(piv.map(lambda x: f"{x:.2%}").to_string())
per = rs[rs.slice == "origin"].pivot(index="slice_value", columns="baseline", values="wape")
per.index = per.index.astype(int); per = per.sort_index()
better = int((per["Diwali-aligned last year"] < per["same week last year"] - 1e-12).sum()); worse = int((per["Diwali-aligned last year"] > per["same week last year"] + 1e-12).sum())
print(f"\\nWAPE per origin, same week last year: mean {per['same week last year'].mean():.2%}, sd {per['same week last year'].std():.2%}, range {per['same week last year'].min():.2%} to {per['same week last year'].max():.2%}")
print(f"aligned better in {better} origins, worse in {worse}, tied in {len(per) - better - worse} (no Diwali in the window)")
print(f"sign test on the {better + worse} origins that differ: p = {binomtest(better, better + worse, alternative='greater').pvalue:.3f}")"""),
    ("md", "Which weeks did the seasonal naive miss worst? A window function ranks the misses inside each origin; `QUALIFY` keeps the worst one."),
    ("code", """\
print(sql(\"\"\"
SELECT origin, horizon, week_start, coalesce(festivals, '') AS festivals, diwali_week_offset,
       round(naive_forecast / actual_net_sales - 1, 3) AS naive_error,
       round(aligned_naive_forecast / actual_net_sales - 1, 3) AS aligned_error
FROM revenue_asof
WHERE purpose = 'backtest'
QUALIFY row_number() OVER (PARTITION BY origin_id ORDER BY abs(naive_forecast / actual_net_sales - 1) DESC) = 1
ORDER BY abs(naive_error) DESC LIMIT 8\"\"\").to_string(index=False))"""),
    ("code", """\
h = rs[rs.slice == "weeks ahead"].assign(k=lambda d: d.slice_value.astype(int))
fw = rs[rs.slice == "festival week"]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.2, 3.8), gridspec_kw={"width_ratios": [1.7, 1]})
for b, c in [("same week last year", ORANGE), ("Diwali-aligned last year", BLUE)]:
    d = h[h.baseline == b]
    a1.plot(d.k, d.wape * 100, color=c, marker="o", ms=4, lw=2)
    a1.text(13.3, d.wape.iloc[-1] * 100, b, color=c, va="center")
lo, hi = per["same week last year"].quantile([.25, .75])
a1.axhspan(lo * 100, hi * 100, color=GREY, alpha=.25, lw=0); a1.text(1, hi * 100 + .15, "middle half of origins (same week last year)", color=MUTED, fontsize=8.5)
a1.set_xticks(range(1, 14)); a1.set_xlabel("weeks ahead"); a1.set_ylabel("WAPE, %"); a1.set_xlim(.6, 17.8); a1.set_ylim(0, 9.5)
a1.set_title("Error barely grows with horizon")
y = np.arange(2); w = .36
for j, (b, c) in enumerate([("same week last year", ORANGE), ("Diwali-aligned last year", BLUE)]):
    vals = [fw[(fw.baseline == b) & (fw.slice_value == s)].wape.iloc[0] * 100 for s in ["false", "true"]]
    a2.barh(y + (w / 2 if j == 0 else -w / 2), vals, w, color=c)
    for yy, vv in zip(y, vals):
        a2.text(vv + .15, yy + (w / 2 if j == 0 else -w / 2), f"{vv:.1f}%", va="center", fontsize=9)
a2.set_yticks(y, ["other weeks", "festival weeks"]); a2.tick_params(axis="y", colors=INK); a2.grid(False); a2.set_xticks([]); a2.spines["bottom"].set_visible(False)
a2.set_title("Festival weeks cost double")
fig.suptitle("Seasonal naive revenue backtest: 16 origins x 13 weeks", x=.125, ha="left", fontweight="bold", fontsize=13, y=1.03)
plt.savefig(IMG / "03_revenue_baselines.png"); plt.show()"""),
    ("md", """\
**Reading it.** The seasonal naive is already decent for company revenue (about 5.7% WAPE), and its error hardly grows from week 1
to week 13 because last year's week carries the season while the level ratio carries the trend. Its weak spot is festival
weeks, where WAPE is about double. Aligning to Diwali helps exactly there, but over all weeks the gain is small next to the
spread between origins: it is better in 4 origins, worse in 1, and the same in the 11 with no Diwali in the window
(sign test p = 0.19). The worst misses left after alignment are the week of 23 Mar 2026, where both baselines copy the Ugadi
week of 2025 into an ordinary week. That spread is the yardstick for Thursday: a model has to beat the baseline by more than the
difference between windows, and win in most origins, not just on average.

## 5. Demand: the seasonal naive is the wrong bar
For store x category x day, two baselines: last year's same weekday scaled by the 28-day level, and the plain mean of the last
4 same weekdays."""),
    ("code", """\
ds = sql("SELECT * FROM naive_scores_demand")
t = ds[ds.slice == "all"].pivot(index="baseline", columns="grain", values="wape")
print(t.map(lambda x: f"{x:.2%}").to_string()); print()
fes = ds[ds.slice == "within 14 days of a festival"].pivot_table(index=["grain", "slice_value"], columns="baseline", values=["wape", "bias"])
print(fes.map(lambda x: f"{x:+.2%}").to_string()); print()
mix = sql("SELECT naive_method, count(*) AS rows FROM demand_asof WHERE purpose = 'backtest' GROUP BY 1")
print(mix.to_string(index=False))
per_d = ds[(ds.slice == "origin") & (ds.grain == "day")].pivot(index="slice_value", columns="baseline", values="wape")
wins = int((per_d["last 4 same weekdays"] < per_d["same day last year x level"]).sum())
print(f"\\nlast 4 same weekdays wins in {wins} of {len(per_d)} origins at day level; sign test p = {binomtest(wins, len(per_d), alternative='greater').pvalue:.5f}")"""),
    ("code", """\
c = ds[(ds.slice == "category")].pivot_table(index="slice_value", columns=["grain", "baseline"], values="wape") * 100
c = c.sort_values(("day", "last 4 same weekdays"))
fig, ax = plt.subplots(figsize=(8.8, 4.2)); y = np.arange(len(c))
for grain, mk in [("day", "o"), ("week", "s")]:
    a, b = c[(grain, "same day last year x level")], c[(grain, "last 4 same weekdays")]
    ax.hlines(y, b, a, color=GREY, lw=2)
    ax.scatter(a, y, color=ORANGE, marker=mk, s=38, zorder=3); ax.scatter(b, y, color=BLUE, marker=mk, s=38, zorder=3)
ax.set_yticks(y, c.index); ax.tick_params(axis="y", colors=INK); ax.grid(True, axis="x"); ax.grid(False, axis="y")
ax.legend(handles=[Line2D([], [], color=BLUE, marker="o", ls="", label="last 4 same weekdays"), Line2D([], [], color=ORANGE, marker="o", ls="", label="same day last year x level"),
                   Line2D([], [], color=MUTED, marker="s", ls="", label="squares: store-category-week"), Line2D([], [], color=MUTED, marker="o", ls="", label="circles: store-category-day")],
          frameon=False, loc="lower right", fontsize=8.5)
ax.set_xlabel("WAPE, %"); ax.set_ylim(-.6, len(c) - .4)
win_day = int((c[("day", "last 4 same weekdays")] < c[("day", "same day last year x level")]).sum()); win_week = int((c[("week", "last 4 same weekdays")] < c[("week", "same day last year x level")]).sum())
print("categories where last 4 same weekdays is lower: day", win_day, "of 8; week", win_week, "of 8")
print("week level, last year better in:", ", ".join(c.index[c[("week", "last 4 same weekdays")] >= c[("week", "same day last year x level")]]))
ax.set_title(f"Over 28 days, the last four weeks beat last year in {win_day} of 8 categories by day, {win_week} of 8 by week")

plt.savefig(IMG / "03_demand_baselines.png"); plt.show()"""),
    ("md", """\
**Reading it.** At the 28-day horizon, recent weeks hold more information than the same day a year ago: a single day from last
year carries last year's noise, a stock-out repair, or a festival that has since moved. So for the demand forecast the bar to
beat is the 4-weekday mean, not the seasonal naive the plan named on day 1. It wins in 17 of 18 origins at day level
(sign test p < 0.001). Both baselines under-forecast in the fortnight
before a festival, which is the gap the festival features have to close.

## 6. What this changes for Thursday"""),
    ("code", """\
bar = {
    "revenue WAPE, same week last year (plan's bar)": rs[(rs.slice == "all") & (rs.baseline == "same week last year")].wape.iloc[0],
    "revenue WAPE, Diwali-aligned last year": rs[(rs.slice == "all") & (rs.baseline == "Diwali-aligned last year")].wape.iloc[0],
    "revenue WAPE spread between origins (sd)": per["same week last year"].std(),
    "revenue WAPE in festival weeks, same week last year": fw[(fw.baseline == "same week last year") & (fw.slice_value == "true")].wape.iloc[0],
    "demand WAPE by day, last 4 same weekdays (new bar)": t.loc["last 4 same weekdays", "day"],
    "demand WAPE by day, same day last year x level": t.loc["same day last year x level", "day"],
    "demand WAPE by week, last 4 same weekdays": t.loc["last 4 same weekdays", "week"],
}
for k, val in bar.items():
    print(f"{k:<55} {val:.2%}")"""),
    ("md", """\
1. **Bars to beat.** Revenue keeps the plan's seasonal naive. Demand switches to the 4-weekday mean: lower WAPE in all 8
   categories by day and better in 17 of 18 origins. By week it wins 5 of 8 categories; for Beverages, Staples and Fruits &
   Vegetables last year is slightly better, so the demand model should keep a yearly term for them.
2. **Decision rule.** A revenue model must beat the bar on mean WAPE *and* in at least 12 of 16 origins (a one-sided sign test
   at 5%). A gain smaller than the spread between origins does not justify a more complex model.
3. **Inputs are ready.** `revenue_asof` and `demand_asof` carry the level, last year, festival offsets, payday, store age and
   offers as known on each origin, for backtest, holdout and live rows. Models read these tables and never the raw history,
   so they cannot see the future.
4. **Offers.** Weeks 10 to 13 of the revenue forecast see no agreed offers; they get the usual level, and the offer effect for
   those weeks is an average rather than a plan."""),
]
