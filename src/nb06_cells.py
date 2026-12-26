"""Cells for notebook 06 (rupee impact: what the forecasts are worth to the stores and to Finance). Imported by build_notebooks.py."""

SETUP06 = '''\
from pathlib import Path
import json
import subprocess
import sys
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import pandas as pd

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(ROOT / "src"))
import impact
from impact import connect, size_buffer, ASSUME, FILL, MODEL, RULE, OLD, REV_MODEL, REV_OLD

IMP, IMG = ROOT / "data/impact", ROOT / "images"
pd.set_option("display.width", 170, "display.max_colwidth", 110, "display.max_columns", 24)
INK, MUTED, BLUE, ORANGE, TEAL, GREY, RED = "#1b2430", "#667085", "#2a5fb8", "#d9730d", "#0e8f7e", "#c3c9d2", "#b42318"
COL = {RULE: ORANGE, OLD: "#e7a96b", MODEL: TEAL, REV_MODEL: BLUE, REV_OLD: ORANGE}
NAME = {RULE: "Last 4 same weekdays", OLD: "Copy last year", MODEL: "Prophet", REV_MODEL: "ETS", REV_OLD: "Copy last year"}
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e6e9ee", "axes.axisbelow": True, "axes.edgecolor": GREY, "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "ytick.left": False, "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold"})
lakh = lambda x: f"Rs {x / 1e5:,.1f} lakh"
'''

NB06 = [
    ("md", """\
# 06 · Rupee impact: what the forecasts are worth, and what they are not

**Question:** Tamarind Lane's leadership asked whether a model is worth it. Day 4 answered in WAPE. This notebook answers in rupees,
for the two decisions the forecasts feed:

1. **Store replenishment.** A store orders the forecast plus a safety buffer. A better forecast needs a smaller buffer to serve the
   same share of customers, so it buys less stock that ends up thrown away (perishables) or sitting on the shelf (storables).
2. **Finance's cash plan.** Finance holds back cash in case the quarter comes in under plan. A better forecast could need a smaller
   buffer.

Nothing is refitted. `sql/09_impact.sql` reads the published forecasts; `src/impact.py` turns errors into stock and cash, and ties
every input back to the published scores (15 checks) before it writes anything. What is **measured** (spare stock, fill rates, quarter
errors) is kept apart from what is **assumed** (margins, write-off, carrying cost, cost of funds), and every rupee figure is shown
with both."""),
    ("code", SETUP06),
    ("md", "## 1. Run the impact build (it writes nothing unless every check passes)"),
    ("code", """\
r = subprocess.run([sys.executable, str(ROOT / "src/impact.py")], capture_output=True, text=True, cwd=ROOT)
print(r.stdout[-3800:]); print("exit code", r.returncode)
assert r.returncode == 0, r.stderr
J = json.load(open(IMP / "impact.json"))"""),
    ("md", """\
## 2. The assumptions, in one place
None of these is in the data. Low and high are deliberately wide; every lever below is reported at both ends."""),
    ("code", """\
a = pd.DataFrame(ASSUME, index=["low", "base", "high"]).T
a["what it means"] = ["share of the selling price kept as gross margin (unit cost = price x (1 - margin))",
                      "share of spare perishable units thrown away; the rest sell next day or at a markdown that recovers cost",
                      "yearly cost of holding storable stock (capital, space, shrinkage), as a share of its cost",
                      "yearly cost of cash Finance holds back as a buffer"]
print(a.to_string())
cat = connect().sql("SELECT * FROM imp_category").df()
print(); print(cat.assign(price=cat.price.round(2), sales_cr=(cat.net_sales / 1e7).round(2), demand_units_year=cat.demand_units_year.round(0))[["category", "perishable", "price", "sales_cr", "demand_units_year"]].to_string(index=False))
print(f"\\nyear used for annual figures: {J['year']}; net sales Rs {J['year_sales'] / 1e7:.2f} cr")"""),
    ("md", """\
## 3. Replenishment: spare stock at the same fill rate
Each method gets one buffer per category, sized on the 18 backtest windows so that it serves exactly 97% of demand. Then the
question is how much stock it had to buy that nobody wanted. The same buffers are applied unchanged to the 3 holdout windows, which
the buffers never saw.

A simplification to keep in mind: each store-category-day is treated on its own. That is right for bread and milk; for rice it
overstates the spare stock (it carries to the next day), which is why storables are valued at a carrying cost, not a write-off."""),
    ("code", """\
rep = pd.read_csv(IMP / "replenishment.csv")
t = rep[rep.fill_target == FILL].pivot(index="model", columns="purpose", values=["fill_rate", "spare_share"])
t.columns = [f"{b} {a}" for a, b in t.columns]
print(t[["backtest fill_rate", "backtest spare_share", "holdout fill_rate", "holdout spare_share"]].sort_values("backtest spare_share").round(4).to_string())
buf = pd.read_csv(IMP / "buffers.csv")
print(); print("buffers at 97% (order = forecast x buffer):")
print(buf[buf.fill_target == FILL].pivot(index="category", columns="model", values="buffer")[[MODEL, RULE, OLD]].round(3).to_string())"""),
    ("md", """\
**Reading it.** To serve 97% of customers on the backtest, Prophet's orders carry 10.1% more stock than was wanted; the 4-weekday rule
needs 16.4% and copying last year 21.2%. Out of sample the gap holds: with the same buffers, Prophet still served 97.0%
of holdout demand with 9.9% spare stock, while the rule fell to 95.4% with 14.6%, and the copy of last year to 94.5% with 19.6%. The
simple rules were not only wasteful, their buffers were also too small for a festival season they could not see.

The trade-off curve below shows the same thing at every service level: a better forecast moves the whole curve, so there is no
fill rate at which the simple rule is the cheaper way to get there."""),
    ("code", """\
con = connect()
bt = con.sql("SELECT * FROM imp_demand WHERE purpose = 'backtest'").df()
targets = np.round(np.arange(.90, .9951, .005), 3)
curve = []
for m in (MODEL, RULE, OLD):
    g = bt[bt.model == m]
    for tg in targets:
        spare = dem = 0.0
        for c, h in g.groupby("category"):
            f, act = h.forecast.to_numpy(), h.actual_demand.to_numpy()
            k = size_buffer(f, act, np.ones(len(h)), tg)
            o = k * f
            spare += (o - np.minimum(o, act)).sum(); dem += act.sum()
        curve.append((m, tg, spare / dem))
curve = pd.DataFrame(curve, columns=["model", "fill", "spare"])
print(curve.pivot(index="fill", columns="model", values="spare").loc[[.90, .95, .97, .99]].round(4).to_string())
ho = rep[(rep.fill_target == FILL) & (rep.purpose == "holdout")].set_index("model")

fig, ax = plt.subplots(figsize=(8.6, 4.3))
for m in (OLD, RULE, MODEL):
    c = curve[curve.model == m]
    ax.plot(c.fill * 100, c.spare * 100, color=COL[m], lw=2.4)
    ax.scatter([ho.loc[m, "fill_rate"] * 100], [ho.loc[m, "spare_share"] * 100], color=COL[m], s=46, zorder=4, edgecolor="white")
    y = c[c.fill == .97].spare.iloc[0] * 100
    ax.text(99.62, c.spare.iloc[-1] * 100, NAME[m], color=COL[m], va="center", fontweight="bold")
    ax.annotate(f"{y:.1f}%", (97, y), xytext=(6, -3), textcoords="offset points", color=COL[m], va="top")
ax.axvline(97, color=GREY, lw=1, ls="--"); ax.text(97.08, 2, "target: 97% of demand served", color=MUTED, fontsize=9)
ax.annotate("dots: the same 97% buffers on the holdout,\\nwhich they never saw", (ho.loc[RULE, "fill_rate"] * 100, ho.loc[RULE, "spare_share"] * 100),
            xytext=(-150, 34), textcoords="offset points", color=MUTED, fontsize=9, arrowprops=dict(arrowstyle="-", color=GREY))
ax.set_xlim(90, 101.6); ax.set_ylim(0, None); ax.set_xticks(range(90, 100, 2))
ax.set_xlabel("share of customer demand served (fill rate), %"); ax.set_ylabel("stock bought that nobody wanted, % of demand")
ax.set_title("A better forecast buys the same service with less spare stock")
plt.savefig(IMG / "06_tradeoff.png"); plt.show()"""),
    ("md", """\
## 4. What the spare stock costs, a year
Annual figures take each method's backtest spare-stock ratio and apply it to a year of demand (1 Dec 2025 to 29 Nov 2026), valued at
each category's selling price. Perishable spare stock is written off in part; storable spare stock is carried."""),
    ("code", """\
pc = pd.read_csv(IMP / "replenishment_value.csv")
R = J["replenishment"]
show = pc[["category", "perishable", f"spare {MODEL}", f"spare {RULE}", f"cost {MODEL}", f"cost {RULE}", "saving_vs_rule", "saving_vs_old"]].copy()
for c in show.columns[4:]:
    show[c] = (show[c] / 1e5).round(2)
print(show.sort_values("saving_vs_rule", ascending=False).to_string(index=False))
print(f"\\nPerishables carry {R['perishable_share_of_saving_vs_rule']:.1%} of the saving against the rule.")
for k, name in (("saving_vs_rule", "the 4-weekday rule"), ("saving_vs_old", "copying last year")):
    v = R[k]
    print(f"Prophet against {name}: {lakh(v['base'])} a year at base assumptions; measured 95% interval {lakh(v['ci95'][0])} to {lakh(v['ci95'][1])} "
          f"(1,000 draws of the 18 origins); across the assumption box {lakh(v['assumption_range'][0])} to {lakh(v['assumption_range'][1])}")
sens = pd.read_csv(IMP / "sensitivity.csv")
print(); print("saving at other fill targets (base assumptions, Rs lakh):"); print(sens.assign(saving=(sens.saving / 1e5).round(1)).pivot(index="fill_target", columns="other", values="saving").to_string())

p = pc.set_index("category").sort_values("saving_vs_rule")
fig, ax = plt.subplots(figsize=(8.6, 3.9))
y = np.arange(len(p))
ax.barh(y + .2, p[f"cost {RULE}"] / 1e5, .38, color=ORANGE, label=NAME[RULE])
ax.barh(y - .2, p[f"cost {MODEL}"] / 1e5, .38, color=TEAL, label=NAME[MODEL])
for i, (c, r) in enumerate(p.iterrows()):
    ax.text(r[f"cost {RULE}"] / 1e5 + .6, i + .2, f"saves {r.saving_vs_rule / 1e5:.1f}" if r.saving_vs_rule > 5e4 else f"{r.saving_vs_rule / 1e5:.2f}", va="center", fontsize=9, color=INK)
ax.set_yticks(y, [f"{c}{'' if p.loc[c, 'perishable'] else '  (carried)'}" for c in p.index]); ax.tick_params(axis="y", colors=INK)
ax.grid(axis="x", color="#e6e9ee"); ax.grid(axis="y", visible=False); ax.legend(frameon=False, loc="lower right")
ax.set_xlabel("yearly cost of spare stock at 97% fill, Rs lakh (base assumptions)")
ax.set_title(f"Almost all of the saving is in bread, milk and vegetables ({lakh(R['saving_vs_rule']['base'])} a year)")
plt.savefig(IMG / "06_spare_stock_cost.png"); plt.show()"""),
    ("md", """\
**Reading it.** Against the best simple rule the model is worth about Rs 36 lakh a year, and the measured interval (Rs 26 to 45 lakh)
is narrower than the assumption range (Rs 20 to 53 lakh): what we do not know is the write-off rate, not whether the forecast is
better. Against what the chain actually does today (copy last year) it is about Rs 82 lakh. 99.5% of the saving against the rule is in the three
perishable categories, because a spare packet of rice costs a few days of capital while a spare loaf is thrown away. That sets the
rollout order. The saving grows with the service level the stores want: Rs 24 lakh at 95%, Rs 71 lakh at 99%."""),
    ("md", """\
### The holdout in rupees
The 84 holdout days (31 Aug to 22 Nov 2026, Diwali included) at base assumptions, with the backtest buffers: lost margin on
customers not served, plus the cost of spare stock."""),
    ("code", """\
h = pd.DataFrame(R["holdout"]).T[["fill_rate", "spare_share", "lost_margin_base", "spare_cost_base", "cost_base"]]
h[["lost_margin_base", "spare_cost_base", "cost_base"]] = (h[["lost_margin_base", "spare_cost_base", "cost_base"]] / 1e5).round(1)
print(h.sort_values("cost_base").round(4).to_string())
print(f"\\nProphet costs {lakh(h.loc[RULE, 'cost_base'] * 1e5 - h.loc[MODEL, 'cost_base'] * 1e5)} less than the rule over 84 days, and serves more customers.")"""),
    ("md", """\
## 5. Finance's cash buffer: the model does not earn a smaller one
The buffer is the shortfall the cash plan must survive in 9 quarters out of 10: plan x (1 - exp(10th percentile of the quarter's
log error)), from each method's 16 backtest quarters."""),
    ("code", """\
cash = pd.read_csv(IMP / "cash_buffer.csv")
c = cash.assign(live_plan_cr=cash.live_plan / 1e7, buffer_cr=cash.buffer_rs / 1e7, floor_cr=(cash.live_plan - cash.buffer_rs) / 1e7)
print(c[["model", "quarter_wape_mean", "buffer_share", "live_plan_cr", "buffer_cr", "floor_cr", "holdout_error", "holdout_within_buffer"]].round(4).to_string(index=False))
C = J["cash"]
print(f"\\nbuffer gap (copy last year minus ETS): {lakh(C['buffer_gap_rs'])}; 95% interval {lakh(C['buffer_gap_ci95'][0])} to {lakh(C['buffer_gap_ci95'][1])}")
print(f"yearly cost of that gap at 8% / 10% / 12%: {lakh(C['yearly_cost_of_gap']['low'])} / {lakh(C['yearly_cost_of_gap']['base'])} / {lakh(C['yearly_cost_of_gap']['high'])}")
print(f"the two plans differ by {lakh(C['plan_gap_rs'])} for the quarter")

rq = connect().sql("SELECT * FROM imp_rev_quarters").df()
fig, ax = plt.subplots(figsize=(8.6, 3.4))
for i, m in enumerate((REV_MODEL, REV_OLD)):
    e = np.exp(rq[(rq.model == m) & (rq.purpose == "backtest")].total_log_err) - 1
    jitter = np.linspace(-.12, .12, len(e))
    ax.scatter(e * 100, i + jitter, color=COL[m], s=34, alpha=.85, edgecolor="white")
    q = np.exp(np.quantile(np.log1p(e), .1)) - 1
    ax.plot([q * 100] * 2, [i - .25, i + .25], color=INK, lw=2)
    ax.text(q * 100 - .15, i + .3, f"1-in-10 shortfall {q:+.1%}", ha="right", fontsize=9)
    hv = rq[(rq.model == m) & (rq.purpose == "holdout")].iloc[0]
    ax.scatter([(hv.actual_total / hv.forecast_total - 1) * 100], [i], marker="D", color=INK, s=40, zorder=5)
ax.axvline(0, color=GREY, lw=1)
ax.set_yticks([0, 1], [NAME[REV_MODEL], NAME[REV_OLD]]); ax.tick_params(axis="y", colors=INK); ax.set_ylim(-.6, 1.7); ax.grid(axis="y", visible=False); ax.grid(axis="x", color="#e6e9ee")
ax.set_xlabel("13-week total: actual vs forecast, %   (dots: 16 backtest quarters; diamond: the holdout quarter)")
ax.set_title("On quarter totals the two are hard to tell apart, so the cash buffer stays")
plt.savefig(IMG / "06_cash_buffer.png"); plt.show()"""),
    ("md", """\
**Reading it.** This is the result that did not go the model's way. ETS wins on weeks (4.8% against 5.7% WAPE on the backtest) but on
13-week totals the two are close (2.9% against 3.1% mean miss), and ETS's worst quarters are a little worse, so its 1-in-10
buffer is larger: Rs 1.02 cr against Rs 0.83 cr. Resampling the 16 quarters, the gap runs from -Rs 58 lakh to +Rs 40 lakh, so
16 quarters cannot tell the two tails apart, and at a 10% cost of funds the gap is worth -Rs 1.9 lakh a year either way. On the one holdout quarter the copy of last year was also closer on the
total (+1.1% against +3.8%), and both buffers held, because both forecasts were low.

So the recommendation is not "the model saves cash". It is: plan the weekly profile on ETS (it gets the timing right and does not
plan on the Rs 0.82 cr of sales that the copy of last year expects and the trend does not), and keep a buffer of about 5% of plan."""),
    ("md", """\
## 6. Diwali: where both revenue methods miss
The backtest contains one Diwali (20 Oct 2025); the holdout contains the second (8 Nov 2026), already seen."""),
    ("code", """\
d = pd.read_csv(IMP / "diwali.csv")
print(d.pivot_table(index=["purpose", "week_start", "diwali_week_offset"], columns="model", values="bias").round(3).to_string())
w = d[(d.purpose == "holdout") & (d.model == REV_MODEL) & (d.diwali_week_offset == 0)].iloc[0]
print(f"\\nholdout Diwali week: actual {lakh(w.actual)}, ETS {lakh(w.actual * (1 + w.bias))}, short by {lakh(-w.actual * w.bias)}")"""),
    ("md", """\
**Reading it.** The week holding most of Diwali's 10-day build-up is where ETS misses, by about a quarter, in both years: -25.3%
in the week of 13 Oct 2025 and -25.7% in the week of 2 Nov 2026. The copy aligned to last year's Diwali halves that in 2025 but
over-shoots the Diwali week itself by 20%, so there is no switch that would have fixed both weeks. With one Diwali in the backtest, a
festival-adjusted revenue model cannot be chosen honestly yet. The practical step is a review flag: Finance gets the Diwali build-up
week marked, with the size of the two misses next to it. The store side already handles it: Prophet's demand model has the festival
calendar and was within 0.4% on the fortnight before festivals."""),
    ("md", """\
## 7. The live 28 days: what the old rule would put on the shelves
For 30 Nov to 27 Dec 2026, the order each method would place with its 97% buffer. This is an exposure, not a measured saving: it
assumes Prophet's forecast is right, which the actuals have not yet shown."""),
    ("code", """\
ex = pd.read_csv(IMP / "live_exposure.csv")
ex["forecast_gap"] = ex[RULE] / ex[MODEL] - 1
print(ex[["category", "perishable", MODEL, RULE, "forecast_gap", "order_model", "order_rule", "extra_units_rule", "extra_cost_rule"]].round(3).sort_values("extra_cost_rule", ascending=False).to_string(index=False))
L = J["live_exposure"]
print(f"\\nextra stock at cost where the rule orders more: {lakh(L['extra_cost_rule_positive'])}; net of the two categories where it orders less: {lakh(L['extra_cost_rule_net'])}")
pe = ex[ex.perishable & (ex.extra_cost_rule > 0)].extra_cost_rule.sum()
print(f"of which perishable (at risk of write-off): {lakh(pe)}")

e = ex.set_index("category").sort_values("extra_cost_rule")
fig, ax = plt.subplots(figsize=(8.6, 3.7))
ax.barh(e.index, e.extra_cost_rule / 1e5, color=[RED if v > 0 and p else ORANGE if v > 0 else GREY for v, p in zip(e.extra_cost_rule, e.perishable)], height=.62)
for i, (c, r) in enumerate(e.iterrows()):
    ax.text(max(r.extra_cost_rule, 0) / 1e5 + .6, i, f"{r.extra_cost_rule / 1e5:+.1f}  (forecast {r.forecast_gap:+.0%}{'; Prophet orders more' if r.extra_cost_rule < 0 else ''})", va="center", ha="left", fontsize=9)
ax.axvline(0, color=MUTED, lw=1); ax.tick_params(axis="y", colors=INK); ax.grid(axis="y", visible=False); ax.grid(axis="x", color="#e6e9ee")
ax.set_xlim(-2, 60); ax.set_xlabel("stock the 4-weekday rule would buy beyond Prophet's order, 30 Nov to 27 Dec 2026, Rs lakh at cost")
ax.legend([Line2D([], [], color=RED, lw=8), Line2D([], [], color=ORANGE, lw=8)], ["perishable: write-off risk", "storable: carried"], frameon=False, loc="lower right")
ax.set_title(f"The old rule would stock December for Diwali: {lakh(L['extra_cost_rule_positive'])} more at cost")
plt.savefig(IMG / "06_live_orders.png"); plt.show()"""),
    ("md", """\
**Reading it.** The rule's last 28 days (2 to 29 Nov) contained Diwali, and its buffers are larger, so it would buy about Rs 75 lakh more
stock at cost this month, Rs 47 lakh of it in Snacks & Sweets, where it forecasts 21.6% above Prophet. Most of that is storable and
would be carried into January rather than thrown away; the perishable part (Dairy and Fruits & Vegetables, about Rs 9.8 lakh) is
the write-off risk. Bakery and Personal Care go the other way: Prophet orders more. For Bakery that is Christmas, which the rule
cannot see."""),
    ("md", "## 8. All levers side by side"),
    ("code", """\
lv = pd.read_csv(IMP / "levers.csv")
print(lv.assign(low=(lv.low / 1e5).round(1), base=(lv.base / 1e5).round(1), high=(lv.high / 1e5).round(1)).to_string(index=False))
fig, ax = plt.subplots(figsize=(8.6, 3.3))
lab = ["Prophet orders vs the 4-weekday rule\\n(a year, measured x assumed)", "Prophet orders vs copying last year\\n(a year, measured x assumed)",
       "Cash buffer on ETS vs copying last year\\n(a year, cost of funds)", "Extra stock the old rule would buy\\nin the live 28 days (exposure, at cost)"]
for i, r in enumerate(lv.itertuples()):
    y = len(lv) - 1 - i
    col = GREY if i == 3 else (RED if r.base < 0 else TEAL)
    ax.plot([r.low / 1e5, r.high / 1e5], [y, y], color=col, lw=6, solid_capstyle="round", alpha=.55)
    ax.scatter([r.base / 1e5], [y], color=col if i != 3 else MUTED, s=70, zorder=3, edgecolor="white")
    ax.text(r.high / 1e5 + 2, y, f"{r.base / 1e5:+.1f}  ({r.low / 1e5:+.1f} to {r.high / 1e5:+.1f})", va="center", fontsize=9)
ax.set_yticks(range(len(lv))[::-1], lab); ax.tick_params(axis="y", colors=INK); ax.axvline(0, color=MUTED, lw=1)
ax.grid(axis="y", visible=False); ax.grid(axis="x", color="#e6e9ee"); ax.set_xlim(-10, 175); ax.set_xlabel("Rs lakh")
ax.set_title("The money is in store replenishment, not in the cash plan")
plt.savefig(IMG / "06_levers.png"); plt.show()"""),
    ("md", """\
## 9. What this does not show
- **The write-off share is the biggest unknown.** It moves the replenishment saving from Rs 20 to 53 lakh. Stores do not log waste
  today; a pilot that logs it settles the number.
- **Each day is treated on its own.** Real ordering has lead times, pack sizes and shelf capacity, and storable stock carries over.
  The spare-stock ratio is a fair comparison between methods, not a stock plan.
- **Lost sales are valued at margin only.** A customer who finds no milk may shop elsewhere for the whole basket; that would make the
  service-level gains on the holdout worth more, not less.
- **The data are synthetic**, so the method carries over and the rupees describe a fictional chain.
- **One Diwali in the backtest.** Every festival conclusion rests on it and on the holdout, which has already been seen."""),
]
