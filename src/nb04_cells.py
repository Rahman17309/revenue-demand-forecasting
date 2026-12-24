"""Cells for notebook 04 (models: seasonal naive vs ETS vs Prophet on the rolling backtest, then the holdout once). Imported by build_notebooks.py."""

SETUP04 = '''\
from pathlib import Path
import json
import sys
import numpy as np
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import pandas as pd

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
from score_models import connect, select, MODELS

IMG = ROOT / "images"
pd.set_option("display.width", 170, "display.max_colwidth", 110, "display.max_columns", 24)
INK, MUTED, BLUE, ORANGE, TEAL, GREY, RED = "#1b2430", "#667085", "#2a5fb8", "#d9730d", "#0e8f7e", "#c3c9d2", "#b42318"
COL = {"same week last year": ORANGE, "last 4 same weekdays": ORANGE, "Diwali-aligned last year": "#e7a96b", "same day last year x level": "#e7a96b", "ETS": BLUE, "Prophet": TEAL}
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e6e9ee", "axes.axisbelow": True, "axes.edgecolor": GREY, "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "ytick.left": False, "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold"})

con = connect()                       # loads the forecasts and runs sql/07_model_scores.sql
sql = lambda s: con.sql(s).df()
fit_log = json.load(open(MODELS / "fit_log.json"))
print({k: v for k, v in fit_log.items() if not k.endswith("seconds")})
'''

NB04 = [
    ("md", """\
# 04 · Models: seasonal naive vs ETS vs Prophet, backtested the way they would be used

**Question:** does a model forecast Tamarind Lane's revenue and store demand better than the spreadsheet rule, by more than the
noise between backtest windows? And can Finance trust its range?

`src/fit_models.py` fits every model on every origin from `backtest_origins` (16 revenue, 18 demand), using only the
point-in-time inputs built on day 3. `sql/07_model_scores.sql` scores them. The specifications and the decision rule were
written into [`docs/forecast_plan.md`](../docs/forecast_plan.md) and committed before the first model was fitted:

- ETS: damped trend and an additive season (52 weeks / 7 days) on logs; no outside inputs.
- Prophet: yearly shape plus festivals, payday, offers (and for demand, offer depth and "offer just ended").
- A model is chosen over a simpler one only with a lower WAPE **and** wins in 12 of 16 revenue origins (13 of 18 demand
  origins), against the bar and against any simpler model already chosen.
- The final holdout (31 Aug to 29 Nov 2026) is scored once, at the end, for the chosen model and the bar only."""),
    ("code", SETUP04),

    # ------------------------------------------------------------------ revenue
    ("md", "## 1. Revenue: 16 origins x 13 weeks\nAll four forecasts on the same 208 forecast-weeks."),
    ("code", """\
rs = sql("SELECT * FROM revenue_model_scores")
a = rs[rs.slice == "all"].set_index("model")[["weeks", "wape", "bias", "rel_mae", "coverage_80", "coverage_95", "width_80", "pinball"]]
fw = rs[rs.slice == "festival week"].pivot(index="model", columns="slice_value", values="wape").rename(columns={"true": "wape_festival", "false": "wape_other"})
a = a.join(fw).sort_values("wape")
print(a.to_string(float_format=lambda x: f"{x:.3f}"))
per = rs[rs.slice == "origin"].pivot(index="slice_value", columns="model", values="wape"); per.index = per.index.astype(int); per = per.sort_index()
print("\\nWAPE between origins (sd):", per.std().map(lambda x: f"{x:.2%}").to_dict())"""),
    ("md", "### The decision rule, applied\n`select()` in `src/score_models.py` walks the ladder; the numbers come from the `head_to_head` table."),
    ("code", """\
sel = select(con)
h2h = sql("SELECT * FROM head_to_head WHERE target = 'revenue' AND model IN ('ETS', 'Prophet') ORDER BY model, against")
print(h2h.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
for st in sel["revenue"]["steps"]:
    for t in st["tests"]:
        print(f"{st['model']:>8} vs {t['against']:<20} WAPE {t['wape']:.2%} vs {t['wape_against']:.2%} | wins {t['wins']}/{t['origins']} | p = {t['p_one_sided']:.3f} | {'PASS' if t['passed'] else 'fail'}")
print("\\nrevenue model chosen:", sel["revenue"]["chosen"])"""),
    ("md", """\
**Reading it.** Both models beat the spreadsheet rule: ETS by 0.9 points of WAPE (4.82% against 5.75%) in 15 of 16 origins,
Prophet by about the same on average but in only 12. Against each other they split the origins 8-8, and the mean gap (0.05 points)
is tiny next to its spread between origins (sd 2.0 points). The rule therefore keeps the simpler model: **ETS for revenue**.
Prophet's extra inputs earn their keep in festival weeks (6.7% against 8.2% for ETS), but not overall."""),
    ("code", """\
order = ["same week last year", "ETS", "Prophet"]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1.5, 1]})
x = per.index.to_numpy()
for m in order:
    a1.plot(x, per[m] * 100, color=COL[m], marker="o", ms=4.5, lw=1.6 if m != "same week last year" else 2.2, alpha=.95)
    a1.text(16.4, per[m].iloc[-1] * 100, m, color=COL[m], va="center", fontsize=9)
a1.set_xticks(x, [pd.Timestamp(d).strftime("%d %b %y") for d in sql("SELECT DISTINCT origin_id, origin FROM revenue_forecasts WHERE purpose = 'backtest' ORDER BY 1").origin], rotation=90, fontsize=8)
a1.set_xlim(.5, 19.5); a1.set_ylabel("WAPE over the 13 weeks, %"); a1.set_xlabel("forecast made on (origin)")
a1.set_title("WAPE by origin")
h = rs[rs.slice == "weeks ahead"].assign(k=lambda d: d.slice_value.astype(int))
for m in order:
    d = h[h.model == m]
    a2.plot(d.k, d.wape * 100, color=COL[m], marker="o", ms=3.5, lw=2)
a2.set_xticks(range(1, 14)); a2.set_xlabel("weeks ahead"); a2.set_ylabel("WAPE, %"); a2.set_title("WAPE by weeks ahead")
w_ets = sel["revenue"]["steps"][0]["tests"][0]["wins"]
fig.suptitle(f"ETS beats same-week-last-year in {w_ets} of 16 origins; Prophet's average hides a bad start", x=.125, ha="left", fontweight="bold", fontsize=13, y=1.02)
plt.savefig(IMG / "04_revenue_models.png"); plt.show()"""),
    ("md", "### Where Prophet goes wrong: the shortest training windows"),
    ("code", """\
pp = per.assign(prophet_minus_ets=lambda d: d.Prophet - d.ETS)
pp["training_weeks"] = sql("SELECT origin_id, training_weeks FROM backtest_origins WHERE model = 'revenue' AND purpose = 'backtest' ORDER BY 1").training_weeks.to_numpy()
print(pp[["training_weeks", "same week last year", "ETS", "Prophet", "prophet_minus_ets"]].to_string(float_format=lambda x: f"{x:.3f}"))
first, rest = pp.iloc[:4], pp.iloc[4:]
print(f"\\nfirst 4 origins (104-116 weeks): Prophet {first.Prophet.mean():.2%} vs ETS {first.ETS.mean():.2%}; later 12 origins: Prophet {rest.Prophet.mean():.2%} vs ETS {rest.ETS.mean():.2%}")
print(f"Prophet beats ETS in {(rest.Prophet < rest.ETS).sum()} of the later 12 origins")"""),
    ("md", """\
Prophet's worst origin is the first one, with 104 weeks of history: 9.0% WAPE against 3.3% for ETS. With exactly two years, the
yearly shape and the festival inputs are each estimated from two examples, and Prophet warns that the decomposition is unstable.
From 120 weeks on Prophet is ahead of ETS on average (4.60% against 5.36%, 8 of 12 origins). That is a reason to re-test Prophet
as history grows, not a reason to pick it now: choosing the model by the subset where it looks good is exactly what the rule
was written to stop.

ETS's error also moves in a 4-week rhythm by horizon (lowest at weeks 2, 6 and 10). Origins are 4 weeks apart, so each horizon
lands on the same point of the month every time; a 52-week season cannot place the payday week, which moves through the calendar,
so this is most likely the payday effect that ETS has no input for."""),

    # ------------------------------------------------------------------ ranges
    ("md", """\
## 2. Can Finance trust the range?
An 80% range should contain the actual week 80% of the time. Narrow ranges that miss are worse than wide ones that hold."""),
    ("code", """\
cov = rs[(rs.slice == "all") & rs.model.isin(["ETS", "Prophet"])].set_index("model")[["coverage_80", "coverage_95", "width_80", "pinball"]]
print(cov.to_string(float_format=lambda x: f"{x:.3f}"))
# Calibrate from the backtest itself: the empirical spread of log errors, pooled over all 208 forecast-weeks (split-conformal).
# The holdout below checks whether the calibrated range holds on weeks it has never seen.
bt = sql("SELECT * FROM revenue_forecasts WHERE purpose = 'backtest'")
cal = {}
for m in ["ETS", "Prophet", "same week last year"]:
    e = np.log(bt[bt.model == m].actual / bt[bt.model == m].forecast)
    cal[m] = dict(zip(["q025", "q10", "q90", "q975"], np.quantile(e, [.025, .1, .9, .975])))
cal = pd.DataFrame(cal).T
print("\\nbacktest log-error quantiles (calibrated range = forecast x exp(q)):"); print(cal.to_string(float_format=lambda x: f"{x:+.4f}"))
print("calibrated 80% width as a share of the forecast:", (np.exp(cal.q90) - np.exp(cal.q10)).map(lambda x: f"{x:.1%}").to_dict())"""),
    ("code", """\
o6 = sql("SELECT * FROM revenue_forecasts WHERE purpose = 'backtest' AND origin_id = 6 ORDER BY model, horizon")
e = o6[o6.model == "ETS"]; n = o6[o6.model == "same week last year"]
ws = pd.to_datetime(e.week_start)
hist = sql("SELECT week_start, net_sales FROM revenue_weekly WHERE week_start BETWEEN DATE '2025-05-26' AND DATE '2025-11-10' ORDER BY 1")
fig, ax = plt.subplots(figsize=(9.6, 4.2))
ax.fill_between(ws, e.lo95 / 1e5, e.hi95 / 1e5, color=BLUE, alpha=.12, lw=0, label="ETS 95% range")
ax.fill_between(ws, e.lo80 / 1e5, e.hi80 / 1e5, color=BLUE, alpha=.22, lw=0, label="ETS 80% range")
ax.plot(pd.to_datetime(hist.week_start), hist.net_sales / 1e5, color=INK, lw=2, label="actual")
ax.plot(ws, e.forecast / 1e5, color=BLUE, lw=2, ls="--", label="ETS")
ax.plot(ws, n.forecast / 1e5, color=ORANGE, lw=1.6, ls=":", label="same week last year")
ax.axvline(pd.Timestamp("2025-08-18"), color=MUTED, lw=1); ax.text(pd.Timestamp("2025-08-16"), 108, "forecast made 18 Aug 2025 ", color=MUTED, ha="right", va="bottom", fontsize=9)
dw = e[pd.to_datetime(e.week_start) == pd.Timestamp("2025-10-13")].iloc[0]
where = "above the 95% range" if dw.actual > dw.hi95 else "above the 80% range"
ax.annotate(f"week before Diwali 2025: actual {dw.actual / dw.forecast - 1:+.0%},\\n{where} (ETS has no festival input)", (pd.Timestamp("2025-10-13"), dw.actual / 1e5), xytext=(-250, -2), textcoords="offset points", va="center", arrowprops=dict(arrowstyle="-", color=MUTED), fontsize=9)
pk = e.loc[e.forecast.idxmax()]
ax.annotate("ETS repeats last year's peak\\n(Diwali 2024 was 31 Oct)", (pd.Timestamp(pk.week_start), pk.forecast / 1e5), xytext=(8, 22), textcoords="offset points", arrowprops=dict(arrowstyle="-", color=MUTED), fontsize=9, color=BLUE)
ax.legend(frameon=False, loc="upper left", fontsize=8.5, ncol=3); ax.set_ylim(106, 172); ax.set_ylabel("net sales, Rs lakh a week"); ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
c80 = cov.loc["ETS", "coverage_80"]
ax.set_title(f"ETS's 80% range held in {c80:.0%} of backtest weeks: too narrow for a cash plan")
plt.savefig(IMG / "04_revenue_range.png"); plt.show()
print(e.assign(inside80=lambda d: (d.actual >= d.lo80) & (d.actual <= d.hi80))[["horizon", "week_start", "forecast", "lo80", "hi80", "actual", "inside80"]].to_string(index=False, float_format=lambda x: f"{x:,.0f}"))"""),
    ("md", """\
**Reading it.** The model ranges are too narrow: ETS's 80% range held in 65% of backtest weeks and its 95% range in 85%; Prophet's
in 57% and 70%. ETS ranges assume the model is right and only the noise is random, so a festival it cannot see lands outside.
The fix is to size the range from the backtest errors themselves (split-conformal): ETS's forecast -7.6% to +6.5% for 80%,
a band 14.0% wide instead of 10.8%. The holdout below is the first test of that calibrated range on weeks it has never seen."""),

    # ------------------------------------------------------------------ demand
    ("md", """\
## 3. Demand: 18 origins x about 90 store-categories x 28 days
The bar is the mean of the last 4 same weekdays (14.4% WAPE by day on day 3). ETS and Prophet are fitted once per store x
category x origin."""),
    ("code", """\
ds = sql("SELECT * FROM demand_model_scores")
t = ds[ds.slice == "all"].pivot_table(index="model", columns="grain", values=["wape", "bias", "rel_mae"])
print(t.sort_values(("wape", "day")).to_string(float_format=lambda x: f"{x:.3f}"))
fes = ds[(ds.slice == "within 14 days of a festival") & (ds.grain == "day")].pivot(index="model", columns="slice_value", values=["wape", "bias"])
print("\\nby day, within 14 days of a festival (true) or not (false):"); print(fes.to_string(float_format=lambda x: f"{x:+.3f}"))"""),
    ("code", """\
h2d = sql("SELECT * FROM head_to_head WHERE target = 'demand' AND model IN ('ETS', 'Prophet') ORDER BY model, against")
print(h2d.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
for st in sel["demand"]["steps"]:
    for t_ in st["tests"]:
        print(f"{st['model']:>8} vs {t_['against']:<22} WAPE {t_['wape']:.2%} vs {t_['wape_against']:.2%} | wins {t_['wins']}/{t_['origins']} | p = {t_['p_one_sided']:.4f} | {'PASS' if t_['passed'] else 'fail'}")
print("\\ndemand model chosen:", sel["demand"]["chosen"])"""),
    ("md", """\
**Reading it.** For store demand the result is clear. Prophet's daily WAPE is 11.4% against 14.4% for the bar, better in all 18
origins (gap 3.0 points, sd 1.3), and 7.1% against 9.6% by store-category-week. ETS fails: 15.1%, better than the bar in only 6
origins. Without festivals, offers and payday, a damped trend plus a weekly shape is just a noisier version of the 4-weekday mean.
**Prophet for demand.**"""),
    ("code", """\
c = ds[(ds.slice == "category") & (ds.grain == "day")].pivot(index="slice_value", columns="model", values="wape") * 100
c = c.sort_values("last 4 same weekdays")
fig, ax = plt.subplots(figsize=(9, 4.3)); y = np.arange(len(c))
ms = ["last 4 same weekdays", "ETS", "Prophet"]
ax.hlines(y, c[ms].min(axis=1), c[ms].max(axis=1), color=GREY, lw=2)
for m, mk in zip(ms, ["o", "s", "D"]):
    ax.scatter(c[m], y, color=COL[m], marker=mk, s=40, zorder=3, label=m)
ax.set_yticks(y, c.index); ax.tick_params(axis="y", colors=INK); ax.grid(True, axis="x"); ax.grid(False, axis="y")
ax.legend(frameon=False, loc="lower right", fontsize=9); ax.set_xlabel("WAPE by store-category-day, %")
better = int((c.Prophet < c["last 4 same weekdays"]).sum())
ax.set_title(f"Prophet beats the 4-weekday mean in {better} of 8 categories")
plt.savefig(IMG / "04_demand_models.png"); plt.show()
print(c.round(2).to_string())"""),
    ("md", """\
The gain is largest where the inputs matter most: Snacks & Sweets (15.9% to 11.7%) and Staples (16.3% to 12.5%), the festival and
payday categories from day 2. Dairy & Eggs, steady from day to day, gains least (10.6% to 9.3%)."""),
    ("code", """\
hw = ds[(ds.slice == "weeks ahead") & (ds.grain == "day")].pivot(index="slice_value", columns="model", values="wape")
print("WAPE by day, by week of the 28-day horizon:"); print(hw.to_string(float_format=lambda x: f"{x:.3f}"))
bias_f = sql(\"\"\"SELECT model, next_festival IS NOT NULL AS festival_fortnight, round(sum(forecast) / sum(f.actual_demand) - 1, 4) AS bias
                  FROM demand_forecasts f JOIN demand_asof a USING (purpose, origin_id, store_id, category, date)
                  WHERE purpose = 'backtest' AND f.actual_demand IS NOT NULL GROUP BY ALL ORDER BY 2, 1\"\"\")
print(); print(bias_f.pivot(index="model", columns="festival_fortnight", values="bias").to_string())"""),
    ("md", """\
In the fortnight before a festival the bar under-forecasts by 5.5% (empty shelves at exactly the wrong time); Prophet's bias there
is -0.4%. Its error grows only slightly over the 28 days (10.9% in week 1 to 11.9% in week 4)."""),

    # ------------------------------------------------------------------ holdout
    ("md", """\
## 4. The holdout, scored once
The choice above was printed before this cell ran. The holdout is 31 Aug to 29 Nov 2026 and includes Diwali (8 Nov). For
revenue, one 13-week forecast from 31 Aug; for demand, the three 28-day forecasts inside it. Only the chosen model and the bar
are scored, plus the calibrated range from section 2."""),
    ("code", """\
cr, cd = sel["revenue"]["chosen"], sel["demand"]["chosen"]
ho = sql(f"SELECT * FROM revenue_forecasts WHERE purpose = 'holdout' AND model IN ('same week last year', '{cr}') ORDER BY model, horizon")
rows = []
for m, d in ho.groupby("model"):
    r = {"model": m, "wape": (d.forecast - d.actual).abs().sum() / d.actual.sum(), "bias": d.forecast.sum() / d.actual.sum() - 1}
    if m in cal.index:
        lo, hi = d.forecast * np.exp(cal.loc[m, "q10"]), d.forecast * np.exp(cal.loc[m, "q90"])
        r["calibrated_80_coverage"] = ((d.actual >= lo) & (d.actual <= hi)).mean()
    if d.lo80.notna().all():
        r["model_80_coverage"] = ((d.actual >= d.lo80) & (d.actual <= d.hi80)).mean()
    rows.append(r)
hr = pd.DataFrame(rows).set_index("model"); print("revenue holdout, 13 weeks:"); print(hr.to_string(float_format=lambda x: f"{x:.4f}"))
hd = sql(f\"\"\"SELECT model, count(*) AS rows, sum(abs(forecast - actual_demand)) / sum(actual_demand) AS wape, sum(forecast) / sum(actual_demand) - 1 AS bias
             FROM demand_forecasts WHERE purpose = 'holdout' AND actual_demand IS NOT NULL AND model IN ('last 4 same weekdays', '{cd}') GROUP BY 1 ORDER BY 1\"\"\")
print("\\ndemand holdout, 3 origins x 28 days, by store-category-day:"); print(hd.to_string(index=False, float_format=lambda x: f"{x:.4f}"))
hdo = sql(f\"\"\"SELECT origin, model, sum(abs(forecast - actual_demand)) / sum(actual_demand) AS wape FROM demand_forecasts
              WHERE purpose = 'holdout' AND actual_demand IS NOT NULL AND model IN ('last 4 same weekdays', '{cd}') GROUP BY 1, 2 ORDER BY 1, 2\"\"\")
print(); print(hdo.pivot(index="origin", columns="model", values="wape").to_string(float_format=lambda x: f"{x:.4f}"))
e = ho[ho.model == cr].assign(err=lambda d: d.forecast / d.actual - 1, abs_err=lambda d: (d.forecast - d.actual).abs())
w = e.loc[e.abs_err.idxmax()]; rest = e.drop(w.name)
print(f"\\nworst {cr} week: {w.week_start} ({w.err:+.1%}), {w.abs_err / e.abs_err.sum():.0%} of the 13-week absolute error, above the model's 95% range: {w.actual > w.hi95}")
print(f"{cr} WAPE without that week: {rest.abs_err.sum() / rest.actual.sum():.2%}")"""),
    ("md", """\
**Reading it.** On the holdout, ETS scored 4.9% WAPE against 7.3% for last year's copy, close to its backtest 4.8%, and the
calibrated 80% range held in 11 of 13 weeks (85%). One week carries most of the error: the week of 2 Nov 2026, the build-up to
Diwali on 8 Nov, where ETS was 25.7% low and the actual sat above its 95% range. That week is 57% of the 13-week absolute error;
without it the WAPE is 2.3%. For demand, Prophet scored 11.1% against 15.3% for the bar and won all three holdout windows,
by the widest margin in the one that runs into Diwali (11.2% against 18.8%)."""),
    ("code", """\
e = ho[ho.model == cr]; n = ho[ho.model == "same week last year"]; ws = pd.to_datetime(e.week_start)
lo, hi = e.forecast * np.exp(cal.loc[cr, "q10"]), e.forecast * np.exp(cal.loc[cr, "q90"])
lo95, hi95 = e.forecast * np.exp(cal.loc[cr, "q025"]), e.forecast * np.exp(cal.loc[cr, "q975"])
fig, ax = plt.subplots(figsize=(9.6, 4.2))
ax.fill_between(ws, lo95 / 1e5, hi95 / 1e5, color=BLUE, alpha=.12, lw=0, label="calibrated 95% range")
ax.fill_between(ws, lo / 1e5, hi / 1e5, color=BLUE, alpha=.24, lw=0, label="calibrated 80% range")
ax.plot(ws, e.actual / 1e5, color=INK, lw=2, marker="o", ms=4, label="actual")
ax.plot(ws, e.forecast / 1e5, color=BLUE, lw=2, ls="--", label=cr)
ax.plot(ws, n.forecast / 1e5, color=ORANGE, lw=1.6, ls=":", label="same week last year")
ax.legend(frameon=False, loc="upper left", fontsize=8.5, ncol=2); ax.set_ylabel("net sales, Rs lakh a week"); ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
ax.set_title(f"Holdout (forecast made 31 Aug 2026): {cr} {hr.loc[cr, 'wape']:.1%} WAPE vs {hr.loc['same week last year', 'wape']:.1%} for last year's copy")
plt.savefig(IMG / "04_holdout.png"); plt.show()"""),
    ("md", "## 5. What this means"),
    ("code", """\
summary = {
    "revenue model chosen": sel["revenue"]["chosen"], "demand model chosen": sel["demand"]["chosen"],
    "revenue backtest WAPE: bar / ETS / Prophet": " / ".join(f"{a.loc[m, 'wape']:.2%}" for m in order),
    "revenue 80% coverage: ETS / Prophet (model ranges)": " / ".join(f"{cov.loc[m, 'coverage_80']:.0%}" for m in ["ETS", "Prophet"]),
    "demand backtest WAPE by day: bar / ETS / Prophet": " / ".join(f"{t.loc[m, ('wape', 'day')]:.2%}" for m in ms),
    "demand backtest WAPE by week: bar / ETS / Prophet": " / ".join(f"{t.loc[m, ('wape', 'week')]:.2%}" for m in ms),
    "holdout revenue WAPE: bar / chosen": f"{hr.loc['same week last year', 'wape']:.2%} / {hr.loc[cr, 'wape']:.2%}",
    "holdout demand WAPE by day: bar / chosen": " / ".join(f"{v:.2%}" for v in hd.set_index("model").loc[["last 4 same weekdays", cd], "wape"]) if cd != "last 4 same weekdays" else f"{hd.wape.iloc[0]:.2%}",
}
for k, v in summary.items():
    print(f"{k:<52} {v}")"""),
    ("md", """\
**What changes from here**
1. **Revenue: ETS with a calibrated range** goes to Finance, with the Diwali build-up week flagged by hand. ETS has no festival
   input, and the holdout shows what that costs. A festival-adjusted ETS is the obvious next model, but the holdout has now been
   seen, so any such model has to be judged on the backtest alone and its holdout score reported as optimistic.
2. **Demand: Prophet per store-category** goes to Supply. It is better in every origin, every category and every holdout window.
3. **Prophet for revenue is not rejected for good**: it is ahead from 120 weeks of history on. Re-run the comparison each
   quarter as history grows.
4. **Live forecasts** (from 30 Nov 2026) are already in `data/models/` under `purpose = 'live'` for Friday's dashboard."""),
]
