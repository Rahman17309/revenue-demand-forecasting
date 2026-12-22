"""Cells for notebook 02 (exploratory analysis). Imported by build_notebooks.py."""

SETUP02 = '''\
from pathlib import Path
import json, sys
import duckdb
import numpy as np
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import statsmodels.formula.api as smf
from statsmodels.tsa.seasonal import STL
from statsmodels.tsa.stattools import acf

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
CLEAN, MART, TRUTH, IMG = ROOT / "data/clean", ROOT / "data/mart", ROOT / "data/truth", ROOT / "images"
pd.set_option("display.width", 170, "display.max_colwidth", 110, "display.max_columns", 20)
INK, MUTED, BLUE, ORANGE, TEAL, GREY, RED = "#1b2430", "#667085", "#2a5fb8", "#d9730d", "#0e8f7e", "#c3c9d2", "#b42318"
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e6e9ee", "axes.axisbelow": True, "axes.edgecolor": GREY, "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "ytick.left": False, "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold"})

CUT = "2026-08-31"          # first day of the final holdout: nothing on or after it is looked at here
DEMAND_START = "2023-07-03" # stock-out log live, so demand_units is repaired from here on
LFL = ("S01", "S02", "S03", "S05", "S07", "S08")   # open all period, no refit, no new competitor
con = duckdb.connect()
con.execute("SET threads = 1")
for f in [*CLEAN.glob("*.parquet"), *MART.glob("*.parquet")]:
    con.execute(f"CREATE VIEW {f.stem} AS SELECT * FROM '{f.as_posix()}'")
for f in MART.glob("*.csv"):
    con.execute(f"CREATE VIEW {f.stem} AS SELECT * FROM read_csv('{f.as_posix()}', header = true)")
# training window only, store x category x day with the calendar attached
con.execute(f"CREATE VIEW scd AS SELECT s.*, c.week_start, c.weekday, c.first_week_of_month, c.next_festival, c.days_to_festival, month(s.date) AS month FROM store_category_daily s JOIN calendar c USING (date) WHERE s.date < DATE '{CUT}'")
sql = lambda s: con.sql(s).df()
print("training rows:", sql("SELECT count(*) n, min(date) a, max(date) b FROM scd").iloc[0].to_dict())
'''

NB02 = [
    ("md", """\
# 02 · Exploratory analysis: what drives sales, and what the models must handle

**Question:** before any model is fitted, which patterns are real, how big are they, and what does each one mean for the
13-week revenue forecast and the 28-day demand forecast?

**Rule for this notebook:** it only looks at data before **31 Aug 2026**. The last 13 weeks are the final holdout in
[`docs/forecast_plan.md`](../docs/forecast_plan.md), and anything learned from them here would leak into model choices.

Where the generator knows the true effect (elasticities, payday lift, the pantry-loading dip), the estimate is scored against it,
so the notebook also shows how far ordinary EDA methods can be trusted."""),
    ("code", SETUP02),

    # ------------------------------------------------------------------ 1 growth
    ("md", """\
## 1. How fast is the business really growing?
Total sales mix three things: stores that traded the whole time, stores that opened, and two stores whose trading changed for a
known reason (S04 was refitted in 2025, a competitor opened beside S06 in September 2025). Growth is measured on rolling
13-week sums against the same 13 weeks a year earlier."""),
    ("code", """\
g = sql(f\"\"\"
WITH sw AS (
    SELECT week_start, store_id, sum(net_sales) AS sales FROM scd GROUP BY 1, 2),
grp AS (
    SELECT week_start, sum(sales) AS total,
           sum(sales) FILTER (WHERE store_id IN {LFL}) AS lfl,
           sum(sales) FILTER (WHERE store_id = 'S06') AS s06
    FROM sw GROUP BY 1),
roll AS (
    SELECT week_start, count(*) OVER w AS n, sum(total) OVER w AS total_13, sum(lfl) OVER w AS lfl_13, sum(s06) OVER w AS s06_13
    FROM grp WINDOW w AS (ORDER BY week_start ROWS BETWEEN 12 PRECEDING AND CURRENT ROW))
SELECT week_start,
       total_13 / lag(total_13, 52) OVER (ORDER BY week_start) - 1 AS total_yoy,
       lfl_13 / lag(lfl_13, 52) OVER (ORDER BY week_start) - 1 AS lfl_yoy,
       s06_13 / lag(s06_13, 52) OVER (ORDER BY week_start) - 1 AS s06_yoy
FROM roll WHERE n = 13 QUALIFY lag(n, 52) OVER (ORDER BY week_start) = 13 ORDER BY 1\"\"\").dropna()
g["week_start"] = pd.to_datetime(g.week_start)
q = g[g.week_start.dt.month.isin([3, 6, 9, 12])].groupby(g.week_start.dt.to_period('M')).tail(1)
print("13 weeks ending the week starting:"); print(q.to_string(index=False, float_format=lambda x: f"{x:+.1%}"))

# where did the last 52 weeks' growth come from?
d = sql(f\"\"\"
WITH yr AS (
    SELECT CASE WHEN store_id IN {LFL} THEN '1 like-for-like stores (6)' WHEN store_id = 'S04' THEN '2 S04 (refitted)' WHEN store_id = 'S06' THEN '3 S06 (new competitor)' ELSE '4 stores opened since Apr 2023' END AS grp,
           sum(net_sales) FILTER (WHERE date >= DATE '{CUT}' - 364) AS last_52w,
           sum(net_sales) FILTER (WHERE date <  DATE '{CUT}' - 364 AND date >= DATE '{CUT}' - 728) AS prior_52w
    FROM scd GROUP BY 1)
SELECT grp, prior_52w / 1e7 AS prior_cr, last_52w / 1e7 AS last_cr, (last_52w - prior_52w) / 1e7 AS change_cr,
       (last_52w - prior_52w) / sum(prior_52w) OVER () AS pts_of_growth
FROM yr ORDER BY grp\"\"\")
print(); print(d.round(3).to_string(index=False)); tot = d.last_cr.sum() / d.prior_cr.sum() - 1
print(f"\\ntotal growth, last 52 weeks: {tot:+.1%}, of which like-for-like stores {d.pts_of_growth.iloc[0]:+.1%} pts and new stores {d.pts_of_growth.iloc[3]:+.1%} pts")
GROWTH = dict(total=tot, lfl_pts=d.pts_of_growth.iloc[0], new_pts=d.pts_of_growth.iloc[3],
              lfl_first=g.lfl_yoy.max(), lfl_peak_week=g.loc[g.lfl_yoy.idxmax(), 'week_start'].date(), lfl_last=g.lfl_yoy.iloc[-1], s06_last=g.s06_yoy.iloc[-1])
print(f"like-for-like growth peaked at {GROWTH['lfl_first']:+.1%} (13 weeks to the week of {GROWTH['lfl_peak_week']}) and was {GROWTH['lfl_last']:+.1%} at the holdout start")

fig, ax = plt.subplots(figsize=(8.8, 3.9))
for col, c, lab in [("total_yoy", GREY, "All stores"), ("lfl_yoy", BLUE, "Like-for-like (6 stores)"), ("s06_yoy", RED, "S06, competitor opened Sep 2025")]:
    ax.plot(g.week_start, g[col] * 100, color=c, lw=2.2 if col != "total_yoy" else 1.8)
    last = g.iloc[-1]; ax.text(last.week_start + pd.Timedelta(days=6), last[col] * 100, f"{lab}  {last[col]:+.1%}", color=c, va="center")
ax.axhline(0, color=MUTED, lw=.8); ax.axvline(pd.Timestamp("2025-09-01"), color=RED, lw=.8, ls=":")
ax.set_xlim(g.week_start.min(), g.week_start.max() + pd.Timedelta(days=200)); ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
ax.set_ylabel("growth on same 13 weeks a year earlier, %")
ax.set_title(f"New stores carry the growth: like-for-like slowed from {GROWTH['lfl_first']:+.0%} to {GROWTH['lfl_last']:+.0%}")
plt.savefig(IMG / "02_growth.png"); plt.show()"""),
    ("md", """\
**What it means for the models.** A revenue model fitted to the company total will read new-store openings as trend and keep
extrapolating them. The revenue forecast should model sales **per store trading** (or per store-day) and multiply by the store
count from the opening plan. The trend has slowed, so any trend term needs damping or a changepoint after mid-2025."""),

    # ------------------------------------------------------------------ 2 decomposition
    ("md", """\
## 2. Trend, yearly shape and what is left over
Weekly sales per store-day (log scale) are split into a trend (from STL), one fixed 52-week shape (the average of the years,
which is what "same week last year" and a plain yearly seasonal model assume) and a remainder. STL's own seasonal term is not used:
with under four years it can bend a little each year and would hide exactly the problem being measured. If festivals move, a fixed
yearly season cannot hold them: it learns an average of the years, which puts some of the peak in the wrong week every year. The
error should then pile up in the months where festivals move."""),
    ("code", """\
w = sql(f"SELECT week_start, net_sales / store_days AS per_store_day, festivals FROM weekly_company WHERE week_start < DATE '{CUT}' ORDER BY 1")
w["week_start"] = pd.to_datetime(w.week_start); y = np.log(w.per_store_day.values)
T = STL(y, period=52, robust=True).fit().trend          # STL for the trend only
pos = np.arange(len(y)) % 52                             # week of the 52-week cycle
S = pd.Series(y - T).groupby(pos).transform("mean").values   # one fixed yearly shape: the average of the years
R = y - T - S
F_trend, F_season = max(0, 1 - R.var() / (T + R).var()), max(0, 1 - R.var() / (S + R).var())
w["resid"] = R; top = w.reindex(w.resid.abs().sort_values(ascending=False).index).head(10)
mover = w.week_start.dt.month.isin([3, 4, 10, 11]).values   # Ugadi / Eid and Dussehra / Diwali move inside these months
share_weeks, share_sq = mover.mean(), (R[mover] ** 2).sum() / (R ** 2).sum()
print(f"weeks: {len(w)} | strength of trend {F_trend:.2f} | strength of yearly season {F_season:.2f}  (0 = none, 1 = all of the variation)")
print(f"Mar-Apr and Oct-Nov: {share_weeks:.0%} of weeks, {share_sq:.0%} of the squared remainder; {mover[top.index].sum()} of the 10 largest remainders fall in them")
print(top[["week_start", "resid", "festivals"]].assign(resid=lambda x: x.resid.map(lambda v: f"{np.expm1(v):+.1%}")).to_string(index=False))
r = acf(np.diff(y), nlags=52)
print("\\nautocorrelation of week-on-week change at lag 1, 4, 13, 26, 52:", ", ".join(f"{r[k]:+.2f}" for k in (1, 4, 13, 26, 52)))
STLR = dict(F_trend=F_trend, F_season=F_season, share_weeks=share_weeks, share_sq=share_sq, top_mover=int(mover[top.index].sum()))

fig, axes = plt.subplots(3, 1, figsize=(8.8, 6.2), sharex=True, gridspec_kw={"height_ratios": [1.3, 1, 1]})
axes[0].plot(w.week_start, w.per_store_day / 1e3, color=GREY, lw=1.2); axes[0].plot(w.week_start, np.exp(T) / 1e3, color=BLUE, lw=2.2)
axes[0].set_title(f"A fixed yearly shape cannot follow moving festivals: {share_weeks:.0%} of weeks hold {share_sq:.0%} of the error"); axes[0].set_ylabel("Rs thousand")
axes[1].plot(w.week_start, np.expm1(S) * 100, color=TEAL, lw=1.8); axes[1].set_ylabel("yearly shape, %")
axes[2].bar(w.week_start, np.expm1(R) * 100, width=6, color=np.where(mover, ORANGE, GREY)); axes[2].set_ylabel("remainder, %")
axes[2].text(.01, .95, "orange = March-April and October-November, when Ugadi, Eid, Dussehra and Diwali move", transform=axes[2].transAxes, color=ORANGE, fontsize=8.5, va="top")
axes[1].set_title("one fixed yearly shape (average of the years)", fontsize=9.5, fontweight="normal", color=MUTED)
axes[2].xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
plt.savefig(IMG / "02_stl.png"); plt.show()"""),

    # ------------------------------------------------------------------ 3 drivers
    ("md", """\
## 3. Weekday and payday: which calendar effects are real?
Raw averages mix effects together (payday weeks contain more offers some months; new stores join mid-year). So each category gets
one regression on store-category-days:

`log(demand) ~ weekday + first week of month + share of items on offer + festival-week flags + store x quarter`

The store x quarter terms soak up trend, store openings, the refit and the competitor, so the calendar terms are measured within a
store and quarter. Standard errors are clustered by date, because all stores share the same day's shocks. The generator's true
payday lift (days 1 to 7 of the month) is shown for comparison."""),
    ("code", """\
sys.path.insert(0, str(ROOT / "src")); from generate_data import CATS   # answer key: used only to score the estimates
df = sql(f\"\"\"SELECT store_id, category, date, weekday, first_week_of_month::INT AS payday, items_on_offer / 8.0 AS offer_share,
                CASE WHEN days_to_festival <= 7 THEN replace(replace(next_festival, ' ', '_'), '-', '_') ELSE 'none' END AS fest,
                store_id || '_' || year(date) || 'Q' || quarter(date) AS store_q, ln(demand_units) AS y
         FROM scd WHERE date >= DATE '{DEMAND_START}' AND demand_units > 0\"\"\")
rows, dow = [], {}
for cat, d in df.groupby("category"):
    m = smf.ols("y ~ C(weekday) + payday + offer_share + C(fest, Treatment('none')) + C(store_q)", d).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(d.date)[0]})
    b, se = m.params["payday"], m.bse["payday"]
    rows.append(dict(category=cat, n=len(d), payday_lift=np.expm1(b), lo=np.expm1(b - 1.96 * se), hi=np.expm1(b + 1.96 * se), true_lift=CATS[cat]["pay"], r2=m.rsquared))
    eff = np.r_[0, [m.params[f"C(weekday)[T.{k}]"] for k in range(2, 8)]]; dow[cat] = np.exp(eff - eff.mean())
pay = pd.DataFrame(rows).sort_values("payday_lift"); pay["truth_in_ci"] = (pay.true_lift >= pay.lo) & (pay.true_lift <= pay.hi)
print(pay.to_string(index=False, float_format="%.3f"))
print(f"\\ntrue payday lift inside the 95% interval for {pay.truth_in_ci.sum()} of {len(pay)} categories; mean estimate {pay.payday_lift.mean():.3f} vs truth {pay.true_lift.mean():.3f}")
dow = pd.DataFrame(dow, index=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]).T
print("\\nweekday index (1 = category's average day):"); print(dow.round(2).to_string())
PAY = pay.set_index("category")

fig, ax = plt.subplots(figsize=(8.4, 3.6)); yy = np.arange(len(pay))
ax.hlines(yy, pay.lo * 100, pay.hi * 100, color=BLUE, lw=2.4); ax.plot(pay.payday_lift * 100, yy, "o", color=BLUE, ms=7)
ax.plot(pay.true_lift * 100, yy, "|", color=ORANGE, ms=16, mew=2.4)
for i, r in enumerate(pay.itertuples()):
    ax.text(max(r.hi, r.true_lift) * 100 + .7, i, f"{r.payday_lift:+.1%}", va="center", color=BLUE)
ax.set_yticks(yy, pay.category); ax.tick_params(axis="y", colors=INK); ax.axvline(0, color=MUTED, lw=.8); ax.grid(axis="x", color="#e6e9ee"); ax.grid(axis="y", visible=False)
ax.text(.99, .04, "dot and line: estimate, 95% interval\\norange tick: true lift in the generator", transform=ax.transAxes, ha="right", fontsize=8.5, color=MUTED)
ax.set_xlabel("extra demand in the first 7 days of the month, %"); ax.set_title("Payday week matters for packaged goods, hardly at all for fresh food")
plt.savefig(IMG / "02_payday.png"); plt.show()"""),
    ("md", """\
The estimates sit a little under the truth because the generator also lifts days 8 to 10 (at 40% strength), which the regression
counts as ordinary days. That is a useful warning for any real analysis: a payday flag defined too narrowly understates the effect,
and the error goes into the baseline."""),

    # ------------------------------------------------------------------ 4 festivals
    ("md", """\
## 4. Festivals: how big, which categories, and how early?
An event study: for each festival date before the holdout, each category's demand per store on the days around it, divided by the
same weekday's average 5 to 9 weeks before. Averaged over the years available (2 to 3 per festival)."""),
    ("code", """\
ev = sql(f\"\"\"
WITH f AS (
    SELECT DISTINCT festival, date AS fdate FROM calendar
    WHERE festival IS NOT NULL AND date < DATE '{CUT}' AND date - 63 >= DATE '{DEMAND_START}'),
d AS (
    SELECT category, date, weekday, sum(demand_units) / count(DISTINCT store_id) AS per_store FROM scd GROUP BY ALL),
base AS (
    SELECT f.festival, f.fdate, d.category, d.weekday, avg(d.per_store) AS base
    FROM f JOIN d ON d.date BETWEEN f.fdate - 63 AND f.fdate - 29 GROUP BY ALL)
SELECT f.festival, year(f.fdate) AS yr, d.category, d.date - f.fdate AS rel_day, d.per_store / b.base - 1 AS lift
FROM f JOIN d ON d.date BETWEEN f.fdate - 14 AND f.fdate + 3
JOIN base b ON b.festival = f.festival AND b.fdate = f.fdate AND b.category = d.category AND b.weekday = d.weekday\"\"\")
wk = ev[ev.rel_day.between(-6, 0)].groupby(["festival", "category"]).lift.mean().unstack()
order = wk.mean(axis=1).sort_values(ascending=False).index; wk = wk.loc[order, wk.loc["Diwali"].sort_values(ascending=False).index]
print("average lift over the 7 days up to and including the festival:"); print(wk.round(2).to_string())
yrs = ev[ev.rel_day.between(-6, 0)].groupby(["festival", "yr"]).lift.mean().unstack()
print("\\nall-category lift by year (does the same festival repeat?):"); print(yrs.loc[order].round(2).to_string())
dw = ev[(ev.festival == "Diwali")].groupby(["category", "rel_day"]).lift.mean().unstack(0)
start = {c: int(dw.index[(dw[c] > .10)].min()) for c in dw}
print("\\nDiwali: first day the lift passes 10%:", start)
FEST = dict(diwali_snacks=wk.loc["Diwali", "Snacks & Sweets"], diwali_min=wk.loc["Diwali"].min(), diwali_min_cat=wk.loc["Diwali"].idxmin(),
            xmas_bakery=wk.loc["Christmas", "Bakery"], n_fest=len(wk), snack_start=start["Snacks & Sweets"])

fig, ax = plt.subplots(figsize=(9, 3.9)); im = ax.imshow(wk.values * 100, cmap="Oranges", vmin=0, aspect="auto")
ax.set_xticks(range(wk.shape[1]), [c.replace(" & ", "\\n& ") for c in wk.columns], fontsize=8.5); ax.set_yticks(range(len(wk)), wk.index); ax.tick_params(colors=INK, length=0); ax.grid(False)
for i in range(wk.shape[0]):
    for j in range(wk.shape[1]):
        v = wk.values[i, j] * 100; ax.text(j, i, f"{v:+.0f}", ha="center", va="center", fontsize=8.5, color="white" if v > 60 else INK)
ax.set_title(f"Each festival lifts different shelves: Diwali adds {FEST['diwali_snacks']:.0%} to sweets, Christmas {FEST['xmas_bakery']:.0%} to bakery")
ax.set_xlabel("% above a normal week, the 7 days up to the festival (average over 2023-2025)")
plt.savefig(IMG / "02_festival_heatmap.png"); plt.show()"""),
    ("md", """\
**What it means for the models.** Festival effects differ by category, so the demand model needs festival x category terms, not one
"holiday" flag. The build-up starts more than a week ahead for Diwali, so the feature should be *days to the festival*, not a single
festival day. Two cautions: with 2 to 3 years per festival these averages are noisy, and festivals close together (Dussehra and
Diwali, Christmas and New Year) share their baseline windows."""),

    # ------------------------------------------------------------------ 5 offers
    ("md", """\
## 5. Offers: how much do they lift demand, and is some of it borrowed from next week?
Item-level, from 3 Jul 2023, festival weeks left out. Lift = demand on offer days / the item's usual demand (same weekday, previous
8 weeks, offer days excluded). Price elasticity comes from how lift changes across the four discount depths (10, 15, 20, 25%):
`log(lift) = a + elasticity x -log(1 - discount)`. The intercept `a` catches the display effect of being on offer at all.
Fitted two ways: each category with its own `a` (4 points each), and all categories together with one shared `a`."""),
    ("code", """\
truth_el = json.load(open(TRUTH / "summary.json"))["elasticity"]
o = sql(f\"\"\"
WITH x AS (
    SELECT f.category, f.store_id, f.item_id, f.date, f.discount, f.demand_units, f.usual, c.days_to_festival,
           max(f.discount) OVER (PARTITION BY f.store_id, f.item_id ORDER BY f.date ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING) AS disc_prev7
    FROM fact f JOIN calendar c USING (date)
    WHERE f.date >= DATE '{DEMAND_START}' AND f.date < DATE '{CUT}')
SELECT category, CASE WHEN discount > 0 THEN 'offer_' || CAST(round(discount * 100) AS INT) WHEN disc_prev7 > 0 THEN 'week_after' ELSE 'normal' END AS kind,
       count(*) AS item_days, sum(demand_units) / sum(usual) AS ratio
FROM x WHERE usual > 0 AND coalesce(days_to_festival, 99) > 7
GROUP BY ALL\"\"\")
t = o.pivot(index="category", columns="kind", values="ratio")
lift = t.filter(like="offer_").div(t.normal, axis=0)              # normal days are the control: ratio ~1 if 'usual' is unbiased
dip = t.week_after / t.normal - 1
ns_ = o.pivot(index="category", columns="kind", values="item_days").filter(like="offer_")
L = lift.stack().rename("lift").reset_index().merge(ns_.stack().rename("n").reset_index(), on=["category", "kind"])
L["X"], L["Y"] = -np.log(1 - L.kind.str[6:].astype(int) / 100), np.log(L.lift)
pooled = smf.wls("Y ~ 1 + C(category):X", L, weights=L.n).fit()     # one display effect shared by all categories
print(f"shared display effect: {np.expm1(pooled.params['Intercept']):+.1%} (generator: +6%)")
fit = []
for cat, r in lift.iterrows():
    dsc = np.array([int(k.split("_")[1]) / 100 for k in r.index]); X = -np.log(1 - dsc); Y = np.log(r.values)
    el, a = np.polyfit(X, Y, 1)
    fit.append(dict(category=cat, elasticity_own=el, display_own=np.expm1(a), elasticity=pooled.params[f"C(category)[{cat}]:X"], true_elasticity=truth_el[cat], lift_at_20=r["offer_20"] - 1,
                    week_after_dip=dip[cat], storable=cat not in ("Fruits & Vegetables", "Dairy & Eggs", "Bakery")))
el = pd.DataFrame(fit).sort_values("true_elasticity"); el["error"] = el.elasticity - el.true_elasticity; el["error_own"] = el.elasticity_own - el.true_elasticity
print(el.to_string(index=False, float_format="%.3f"))
print(f"\\nmean absolute error of elasticity: own intercept per category {el.error_own.abs().mean():.2f}, shared display effect {el.error.abs().mean():.2f}")
print(f"normal-day ratio (control, should be ~1): {t.normal.min():.3f} to {t.normal.max():.3f}")
print(f"week after an offer: storable categories {el[el.storable].week_after_dip.mean():+.1%}, perishables {el[~el.storable].week_after_dip.mean():+.1%}")
print("offer item-days used:", int(o[o.kind.str.startswith('offer')].item_days.sum()))
OFF = dict(el_mae=el.error.abs().mean(), el_mae_own=el.error_own.abs().mean(), dip_storable=el[el.storable].week_after_dip.mean(), dip_fresh=el[~el.storable].week_after_dip.mean(),
           lift20_max=el.lift_at_20.max(), lift20_max_cat=el.loc[el.lift_at_20.idxmax(), "category"], lift20_min=el.lift_at_20.min(), lift20_min_cat=el.loc[el.lift_at_20.idxmin(), "category"])

fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.6, 3.6), gridspec_kw={"width_ratios": [1.25, 1]}); yy = np.arange(len(el))
a1.plot(el.elasticity_own, yy, "o", mfc="white", mec=MUTED, ms=6); a1.plot(el.true_elasticity, yy, "|", color=ORANGE, ms=16, mew=2.4); a1.plot(el.elasticity, yy, "o", color=BLUE, ms=7)
a1.set_yticks(yy, el.category); a1.tick_params(axis="y", colors=INK); a1.grid(axis="x", color="#e6e9ee"); a1.grid(axis="y", visible=False)
a1.set_xlabel("elasticity: orange true, blue pooled, hollow per category"); a1.set_title(f"Pooling cuts elasticity error {OFF['el_mae_own']:.2f} to {OFF['el_mae']:.2f}")
a2.barh(yy, el.week_after_dip * 100, color=[BLUE if s else GREY for s in el.storable], height=.6); a2.set_yticks(yy, []); a2.axvline(0, color=MUTED, lw=.8)
for i, v in enumerate(el.week_after_dip):
    a2.text(v * 100 + (-.3 if v < 0 else .3), i, f"{v:+.1%}", va="center", ha="right" if v < 0 else "left", fontsize=8.5)
a2.set_xlabel("demand in the 7 days after an offer, vs normal"); a2.set_title("Pantry loading: blue = storable"); a2.grid(axis="x", color="#e6e9ee"); a2.grid(axis="y", visible=False)
a2.set_xlim(min(el.week_after_dip.min() * 100 - 3, -3), max(el.week_after_dip.max() * 100 + 4, 3))
plt.savefig(IMG / "02_offers.png"); plt.show()"""),
    ("md", """\
**Why pooling wins.** Discounts only run from 10% to 25%, so with four points per category the slope and the intercept trade off
against each other: a noisy point at 25% can turn a high display effect plus a low elasticity into the reverse. Sharing the display
effect across categories pins the intercept with 32 points and leaves each slope better identified. The same idea (borrow strength
across groups) is what hierarchical forecasting models do.

**What it means for the models.** An offer's gross lift overstates what it adds: for storable categories part of it comes back out of
the following week. The demand model needs an "offer ended in the last 7 days" term next to the offer itself. For the revenue
forecast, offers are agreed only 30 to 59 days ahead, so the later forecast weeks must assume the usual offer level, not zero."""),

    # ------------------------------------------------------------------ 6 new stores
    ("md", """\
## 6. New stores take months to reach full trade
Sales per square foot of each store opened since 2023, divided by the like-for-like stores' sales per square foot in the same week."""),
    ("code", """\
ns = sql(f\"\"\"
WITH sw AS (
    SELECT s.week_start, s.store_id, sum(s.net_sales) / any_value(st.sqft) AS per_sqft, any_value(st.open_date) AS open_date
    FROM scd s JOIN stores st USING (store_id) GROUP BY 1, 2),
ref AS (SELECT week_start, avg(per_sqft) AS lfl_per_sqft FROM sw WHERE store_id IN {LFL} GROUP BY 1)
SELECT sw.store_id, CAST(floor((sw.week_start - sw.open_date) / 7) AS INT) AS weeks_open, sw.per_sqft / ref.lfl_per_sqft AS index_vs_lfl
FROM sw JOIN ref USING (week_start)
WHERE sw.open_date >= DATE '2023-04-03' AND sw.week_start >= sw.open_date ORDER BY 1, 2\"\"\")
ns["plateau"] = ns.groupby("store_id").index_vs_lfl.transform(lambda s: s.iloc[-13:].mean() if len(s) >= 52 else np.nan)
piv = ns.pivot(index="weeks_open", columns="store_id", values="index_vs_lfl")
tbl = piv.loc[[k for k in (1, 4, 8, 13, 26, 52, 78) if k in piv.index]]
print("sales per sqft vs like-for-like stores, by weeks since opening:"); print(tbl.round(2).to_string())
mat = ns.dropna(subset=["plateau"]).assign(share=lambda x: x.index_vs_lfl / x.plateau)
reach = mat.groupby("weeks_open").share.mean().rolling(4, center=True).mean()
wk90 = int(reach[reach >= .9].index.min())
print(f"\\nstores with a year of history reach 90% of their own later level after about {wk90} weeks (4-week smoothed, mean of {mat.store_id.nunique()} stores)")
s12 = ns[ns.store_id == "S12"].iloc[-1]; print(f"S12 at the holdout start: {int(s12.weeks_open)} weeks open, index {s12.index_vs_lfl:.2f}")
NEW = dict(wk90=wk90, s12_weeks=int(s12.weeks_open), s12_index=s12.index_vs_lfl)

fig, ax = plt.subplots(figsize=(8.4, 3.6)); cols = {"S09": BLUE, "S10": TEAL, "S11": ORANGE, "S12": RED}
for s, c in cols.items():
    z = piv[s].dropna().rolling(4, min_periods=1).mean(); ax.plot(z.index, z.values, color=c, lw=2)
    ax.text(z.index[-1] + 3, z.values[-1] + (.03 if s == "S12" else 0), s, color=c, va="center", fontweight="bold")
ax.axvline(wk90, color=MUTED, lw=.8, ls=":"); ax.text(wk90 + 1, ax.get_ylim()[0] + .03, f"~90% of full trade\\nafter {wk90} weeks", color=MUTED, fontsize=8.5)
ax.set_xlabel("weeks since opening"); ax.set_ylabel("sales per sqft vs like-for-like")
ax.set_title(f"New stores open well below full trade and take about {wk90} weeks to get there")
plt.savefig(IMG / "02_new_stores.png"); plt.show()"""),

    # ------------------------------------------------------------------ 7 forecastability
    ("md", """\
## 7. How much of the demand series is noise?
A floor on the error to expect: the WAPE of the simplest forecast (same day last week, or same week last year) at different levels
of detail. The supply forecast works at store x category x day, the noisiest level."""),
    ("code", """\
lad = sql(f\"\"\"
WITH d AS (
    SELECT store_id, category, date, demand_units AS y, lag(demand_units, 7) OVER (PARTITION BY store_id, category ORDER BY date) AS f
    FROM scd WHERE date >= DATE '{DEMAND_START}'),
w AS (
    SELECT store_id, category, week_start, sum(demand_units) AS y, count(*) AS days FROM scd WHERE date >= DATE '{DEMAND_START}' GROUP BY ALL),
w2 AS (SELECT *, lag(y) OVER (PARTITION BY store_id, category ORDER BY week_start) AS f FROM w WHERE days = 7),
cw AS (SELECT category, week_start, sum(y) AS y FROM w2 GROUP BY ALL),
cw2 AS (SELECT *, lag(y) OVER (PARTITION BY category ORDER BY week_start) AS f FROM cw),
rw AS (SELECT week_start, net_sales / store_days AS y, lag(net_sales / store_days, 52) OVER (ORDER BY week_start) AS f FROM weekly_company WHERE week_start < DATE '{CUT}')
SELECT 'store x category x day (same day last week)' AS level, sum(abs(y - f)) / sum(y) AS wape FROM d WHERE f IS NOT NULL
UNION ALL SELECT 'store x category x week (last week)', sum(abs(y - f)) / sum(y) FROM w2 WHERE f IS NOT NULL
UNION ALL SELECT 'category x week, all stores (last week)', sum(abs(y - f)) / sum(y) FROM cw2 WHERE f IS NOT NULL
UNION ALL SELECT 'company revenue per store-day x week (same week last year)', sum(abs(y - f)) / sum(y) FROM rw WHERE f IS NOT NULL\"\"\")
print(lad.to_string(index=False, float_format="%.3f"))
ser = sql(f\"\"\"SELECT store_id, category, avg(demand_units) AS mean_per_day, stddev(demand_units) / avg(demand_units) AS cv, avg(CAST(demand_units = 0 AS INT)) AS zero_days
               FROM scd WHERE date >= DATE '{DEMAND_START}' GROUP BY ALL\"\"\")
print(f"\\n{len(ser)} store x category series; daily CV median {ser.cv.median():.2f} (range {ser.cv.min():.2f} to {ser.cv.max():.2f}); series with any zero days: {(ser.zero_days > 0).sum()}")
print(ser.sort_values("cv", ascending=False).head(5).round(3).to_string(index=False))
NOISE = dict(day=lad.wape.iloc[0], week=lad.wape.iloc[1], cat=lad.wape.iloc[2], rev=lad.wape.iloc[3], cv_med=ser.cv.median(), zero_series=int((ser.zero_days > 0).sum()))

fig, ax = plt.subplots(figsize=(8.4, 2.9)); lad2 = lad.iloc[::-1]
ax.barh(lad2.level, lad2.wape * 100, color=[BLUE if i == 3 else GREY for i in lad2.index], height=.6)
for i, v in enumerate(lad2.wape):
    ax.text(v * 100 + .4, i, f"{v:.1%}", va="center")
ax.tick_params(axis="y", colors=INK); ax.grid(False); ax.set_xticks([]); ax.spines["bottom"].set_visible(False)
ax.set_title(f"The supply forecast starts {lad.wape.iloc[0] / lad.wape.iloc[3]:.1f}x noisier than the finance forecast"); ax.set_xlabel("WAPE of the naive forecast, Jul 2023 to Aug 2026")
plt.savefig(IMG / "02_noise_ladder.png"); plt.show()"""),

    # ------------------------------------------------------------------ 8 decisions
    ("md", "## 8. What the models will do differently because of this notebook\nEach line is printed from the numbers above."),
    ("code", """\
dec = [
    ("Revenue: model sales per store trading, then add stores from the opening plan",
     f"new stores gave {GROWTH['new_pts']:+.1%} pts of the {GROWTH['total']:+.1%} growth in the last 52 weeks"),
    ("Revenue: damped trend or a changepoint after mid-2025",
     f"like-for-like growth fell from a peak of {GROWTH['lfl_first']:+.1%} to {GROWTH['lfl_last']:+.1%}"),
    ("Both: festivals as days-to-festival features, not a fixed 52-week season",
     f"the months where festivals move are {STLR['share_weeks']:.0%} of weeks but {STLR['share_sq']:.0%} of what a fixed yearly shape misses"),
    ("Demand: festival x category effects",
     f"Diwali week lift ranges from {FEST['diwali_min']:+.0%} ({FEST['diwali_min_cat']}) to {FEST['diwali_snacks']:+.0%} (Snacks & Sweets); build-up starts {abs(FEST['snack_start'])} days ahead"),
    ("Demand: payday-week term for packaged goods",
     f"Staples {PAY.loc['Staples', 'payday_lift']:+.0%}, Home Care {PAY.loc['Home Care', 'payday_lift']:+.0%}, Dairy {PAY.loc['Dairy & Eggs', 'payday_lift']:+.0%}"),
    ("Demand: offer depth plus an 'offer just ended' term for storable goods",
     f"week after an offer: {OFF['dip_storable']:+.1%} storable, {OFF['dip_fresh']:+.1%} fresh"),
    ("Demand: estimate offer effects pooled across categories, not one category at a time",
     f"elasticity error {OFF['el_mae_own']:.2f} fitted alone vs {OFF['el_mae']:.2f} with a shared display effect"),
    ("Both: store age as an input for any store under ~4 months old",
     f"new stores reach ~90% of their later level after {NEW['wk90']} weeks; S12 (week {NEW['s12_weeks']}) is at {NEW['s12_index']:.2f} of like-for-like per sqft, so little ramp is left"),
    ("Supply: report accuracy at store-category-week as well as day, and set expectations",
     f"naive WAPE {NOISE['day']:.1%} by day vs {NOISE['week']:.1%} by week; company revenue {NOISE['rev']:.1%}"),
]
for a, b in dec:
    print(f"- {a}\\n    because {b}")"""),
]
