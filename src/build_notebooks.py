"""Write the analysis notebooks from source cells, so they are diff-able and rebuildable.

Run:  python src/build_notebooks.py [name-filter]   (then python src/run_notebooks.py to execute them)
"""
from __future__ import annotations

import sys
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
NB = ROOT / "notebooks"

SETUP = '''\
from pathlib import Path
import json
import duckdb
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import pandas as pd

ROOT = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
CLEAN, MART, TRUTH, RAW, IMG = ROOT / "data/clean", ROOT / "data/mart", ROOT / "data/truth", ROOT / "data/raw", ROOT / "images"
pd.set_option("display.width", 170, "display.max_colwidth", 110, "display.max_columns", 20)
INK, MUTED, BLUE, ORANGE, TEAL, GREY = "#1b2430", "#667085", "#2a5fb8", "#d9730d", "#0e8f7e", "#c3c9d2"
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#e6e9ee", "axes.axisbelow": True, "axes.edgecolor": GREY, "font.size": 10, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "ytick.left": False, "axes.titlelocation": "left", "axes.titlesize": 12, "axes.titleweight": "bold"})
con = duckdb.connect()
con.execute("SET threads = 1")
for f in [*CLEAN.glob("*.parquet"), *MART.glob("*.parquet")]:
    con.execute(f"CREATE VIEW {f.stem} AS SELECT * FROM '{f.as_posix()}'")
for f in MART.glob("*.csv"):
    con.execute(f"CREATE VIEW {f.stem} AS SELECT * FROM read_csv('{f.as_posix()}', header = true)")
sql = lambda s: con.sql(s).df()
'''

NB01 = [
    ("md", """\
# 01 · Data quality: from what the till recorded to what customers wanted

**Question:** can Tamarind Lane's extracts be trusted to train a 13-week revenue forecast and a 4-week demand forecast, and
what has to change first?

The extracts come from `src/generate_data.py` (a seeded generator with documented assumptions; the company is fictional) and are
cleaned by `src/clean.py`. The generator also writes an answer key, which `clean.py` never reads. Section 5 uses it to score the
repairs."""),
    ("code", SETUP),
    ("md", "## 1. What the pipeline changed\nEvery rule, with the rows it touched."),
    ("code", "log = pd.read_csv(CLEAN / 'dq_log.csv')\nprint(log.to_string(index=False))"),
    ("md", "## 2. Does it tie?\nThe build stops if any of these fail."),
    ("code", """\
v = json.load(open(CLEAN / "validation.json"))
for c in v["checks"]:
    print("PASS" if c["passed"] else "FAIL", "|", c["check"], "|", c["detail"])
print(f"\\n{v['passed']}/{v['total']} checks passed")"""),
    ("md", "What would an untouched feed have said? Adding up the raw POS file and comparing it with the till report:"),
    ("code", """\
r = sql(f"SELECT (SELECT sum(net_sales) / 1e7 FROM read_csv('{(RAW / 'pos_daily_sales.csv').as_posix()}', types = {{'net_sales': 'DOUBLE'}})) AS raw_pos_cr, (SELECT sum(z_net) / 1e7 FROM day_gap) AS till_cr, (SELECT sum(net_sales) / 1e7 FROM fact) AS clean_cr").iloc[0]
print(f"raw POS file Rs {r.raw_pos_cr:.2f} cr | till report Rs {r.till_cr:.2f} cr | clean table Rs {r.clean_cr:.2f} cr | raw overstates by {r.raw_pos_cr / r.till_cr - 1:.1%}")
print(sql("SELECT fin_year, min(date) AS first_day, max(date) AS last_day, round(sum(net_sales) / 1e7, 2) AS net_sales_cr FROM fact JOIN calendar USING (date) GROUP BY 1 ORDER BY 1").to_string(index=False))"""),
    ("md", """\
## 3. A missing row has four meanings
The POS only writes a row when something sold. Filling every gap with zero would tell a model that demand collapsed on days when
the shop was shut or the file was lost."""),
    ("code", """\
total = sql("SELECT (SELECT count(*) FROM stores) * (SELECT count(*) FROM items) * (SELECT count(*) FROM calendar WHERE is_history) AS n").n[0]
not_open = sql(f"SELECT {int(sql('SELECT count(*) n FROM items').n[0])} * count(*) AS n FROM stores s, calendar c WHERE is_history AND c.date < s.open_date").n[0]
fact_n = sql("SELECT count(*) AS n FROM fact").n[0]
m = sql(\"\"\"SELECT count(*) FILTER (WHERE status = 'empty_all_day') AS empty_shelf, count(*) FILTER (WHERE status = 'missing_upload') AS file_lost,
         count(*) FILTER (WHERE status = 'no_sale') AS nobody_bought, count(*) FILTER (WHERE status = 'sold_out_early' AND retail_units = 0) AS sold_out_no_row FROM fact\"\"\").iloc[0]
miss = pd.Series({"Shop closed for the day": total - not_open - fact_n, "Shelf empty": m.empty_shelf + m.sold_out_no_row, "File lost or cut short": m.file_lost, "Nobody bought it (a real zero)": m.nobody_bought}).sort_values()
print(miss.to_string()); print("\\nmissing rows after opening:", int(miss.sum()), "| real zeros:", f"{miss['Nobody bought it (a real zero)'] / miss.sum():.1%}")
fig, ax = plt.subplots(figsize=(8.2, 2.9))
ax.barh(miss.index, miss.values, color=[BLUE if "real zero" in i else GREY for i in miss.index], height=.62)
for i, x in enumerate(miss.values):
    ax.text(x + miss.max() * .012, i, f"{int(x):,}", va="center")
ax.set_title(f"Only {miss['Nobody bought it (a real zero)'] / miss.sum():.0%} of the missing till rows mean zero demand")
ax.set_xlabel("store-item-days with no row in the POS feed, after the store opened"); ax.grid(False); ax.set_xticks([]); ax.spines["bottom"].set_visible(False); ax.tick_params(axis="y", colors=INK)
plt.savefig(IMG / "01_missing_rows.png"); plt.show()"""),
    ("md", """\
## 4. Two traps for the forecast

### 4a. Festivals move, so "same week last year" is wrong exactly when it matters
Diwali fell on 12 Nov 2023, 31 Oct 2024, 20 Oct 2025 and 8 Nov 2026."""),
    ("code", """\
w = sql(\"\"\"SELECT week_start, net_sales / 1e5 AS lakh, festivals, lag(net_sales, 52) OVER (ORDER BY week_start) / 1e5 AS same_week_last_year,
          avg(net_sales) OVER (ORDER BY week_start ROWS BETWEEN 60 PRECEDING AND 53 PRECEDING) / 1e5 AS lvl_then, avg(net_sales) OVER (ORDER BY week_start ROWS BETWEEN 8 PRECEDING AND 1 PRECEDING) / 1e5 AS lvl_now
          FROM weekly_company ORDER BY 1\"\"\")
w["week_start"] = pd.to_datetime(w.week_start)
# give last year's shape the benefit of today's level, so only the timing is judged
w["naive"] = w.same_week_last_year * w.lvl_now / w.lvl_then
s = w[(w.week_start >= "2026-09-14")].copy()
s["miss"] = s.naive / s.lakh - 1
print(s[["week_start", "lakh", "naive", "miss", "festivals"]].to_string(index=False, float_format="%.3f"))
fig, ax = plt.subplots(figsize=(8.6, 3.9))
ax.plot(s.week_start, s.lakh, color=BLUE, lw=2.2, marker="o", ms=5); ax.plot(s.week_start, s.naive, color=ORANGE, lw=2.2, marker="o", ms=5)
d = s[s.festivals.fillna("").str.contains("Diwali")].iloc[0]; g = s.loc[s.miss.idxmax()]
ax.annotate(f"Diwali week 2026\\nactual Rs {d.lakh:.0f} lakh,\\nforecast Rs {d.naive:.0f} lakh ({d.miss:+.0%})", (d.week_start, d.lakh), xytext=(30, -6), textcoords="offset points", va="center")
ax.annotate(f"Diwali 2025 was here:\\nforecast {g.miss:.0%} too high", (g.week_start, g.naive), xytext=(-8, 12), textcoords="offset points", ha="center")
ax.legend([Line2D([], [], color=BLUE, lw=2.2), Line2D([], [], color=ORANGE, lw=2.2)], ["Actual", "Same week last year (rescaled)"], frameon=False, loc="upper left")
ax.set_ylim(100, 245); ax.set_ylabel("net sales, Rs lakh a week"); ax.set_title("Copying last year puts the Diwali peak in the wrong week"); ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
plt.savefig(IMG / "01_diwali_moves.png"); plt.show()"""),
    ("md", """\
### 4b. The till records sales, not demand
When a shelf empties at 17:00, the evening's customers leave no trace. Training on sales teaches the model to order too little, most
of all during offers and festivals, when the shelf empties most often. The fix: the stock-out log gives the hour, hourly till receipts
give the share of a normal day's trade done by that hour, and demand = sales / share."""),
    ("code", """\
con.execute(f"CREATE VIEW truth AS SELECT * FROM '{(TRUTH / 'store_item_day.parquet').as_posix()}'")
con.execute("CREATE VIEW scored AS SELECT f.*, t.demand AS true_demand, t.retail_sold AS true_sold, t.net_sales AS true_net FROM fact f JOIN truth t USING (store_id, item_id, date)")
g = sql(\"\"\"SELECT CASE WHEN c.next_festival = 'Diwali' AND c.days_to_festival <= 7 THEN 'Week before Diwali' WHEN discount > 0 THEN 'On offer' ELSE 'Every other day' END AS day_type,
          count(*) AS store_item_days, avg(CAST(status IN ('sold_out_early', 'empty_all_day') AS INT)) AS stockout_rate,
          sum(retail_units) / sum(true_demand) - 1 AS sales_vs_true, sum(demand_units) / sum(true_demand) - 1 AS repaired_vs_true
          FROM scored JOIN calendar c USING (date) WHERE stockouts_known GROUP BY 1 ORDER BY sales_vs_true DESC\"\"\")
print(g.round(4).to_string(index=False))
fig, ax = plt.subplots(figsize=(8.2, 3.1)); y = range(len(g)); h = .34
ax.barh([i + h / 2 + .02 for i in y], g.sales_vs_true * 100, h, color=ORANGE, label="Till sales"); ax.barh([i - h / 2 - .02 for i in y], g.repaired_vs_true * 100, h, color=BLUE, label="Repaired demand")
for i, r in g.iterrows():
    ax.text(r.sales_vs_true * 100 - .04, i + h / 2, f"{r.sales_vs_true:.1%}", ha="right", va="center"); ax.text(max(r.repaired_vs_true * 100, 0) + .04, i - h / 2, f"{r.repaired_vs_true:+.2%}", va="center")
ax.set_yticks(list(y), [f"{r.day_type}\\n({r.stockout_rate:.1%} sold out)" for r in g.itertuples()]); ax.tick_params(axis="y", colors=INK); ax.set_xlim(-3.2, .7); ax.axvline(0, color=MUTED, lw=1)
ax.grid(False); ax.set_xticks([]); ax.spines["bottom"].set_visible(False); ax.legend(frameon=False, loc="lower left"); ax.set_title("Sales understate demand twice as much when it matters most"); ax.set_xlabel("difference from true demand (answer key), units")
plt.savefig(IMG / "01_demand_bias.png"); plt.show()"""),
    ("md", """\
## 5. Scoring the repairs against the answer key
WAPE = total absolute error / total true demand. The weak spot is the lost files: the till fixes the rupee total exactly, but the
item split is an estimate."""),
    ("code", """\
k = sql(\"\"\"SELECT demand_method, count(*) AS store_item_days, sum(retail_units) / sum(true_demand) - 1 AS sales_bias, sum(demand_units) / sum(true_demand) - 1 AS repaired_bias,
           sum(abs(demand_units - true_demand)) / sum(true_demand) AS repaired_wape FROM scored GROUP BY 1 ORDER BY 2 DESC\"\"\")
print(k.round(4).to_string(index=False))
o = sql(\"\"\"SELECT count(*) FILTER (WHERE status <> 'missing_upload') AS observed_rows, count(*) FILTER (WHERE status <> 'missing_upload' AND abs(retail_units - true_sold) < 1e-9) AS units_exact,
           count(*) FILTER (WHERE status <> 'missing_upload' AND abs(net_sales - true_net) < .006) AS rupees_exact,
           sum(retail_units) FILTER (WHERE stockouts_known) / sum(true_demand) FILTER (WHERE stockouts_known) - 1 AS sales_bias, sum(demand_units) FILTER (WHERE stockouts_known) / sum(true_demand) FILTER (WHERE stockouts_known) - 1 AS repaired_bias,
           count(*) FILTER (WHERE NOT stockouts_known AND status = 'no_sale') AS early_zeros, count(*) FILTER (WHERE NOT stockouts_known AND status = 'no_sale' AND true_demand > 0) AS early_zeros_that_were_empty_shelves,
           count(*) FILTER (WHERE stockouts_known AND status = 'no_sale' AND true_demand > 0) AS later_zeros_that_were_empty_shelves FROM scored\"\"\")
print(); print(o.T.to_string(header=False))"""),
    ("md", """\
**Limit to carry forward.** The stock-out log starts on 1 Jul 2023. Before that, some zeros are empty shelves and cannot be told
apart, so demand models will train from Monday 3 Jul 2023. Revenue is unaffected and uses all 191 weeks.

**Caution about the score.** The generator empties shelves along the same hourly pattern that the repair assumes, plus a little noise.
Real demand would be messier, so read the 0.01% as "the arithmetic is right", not as the accuracy to expect in a live shop."""),
    ("md", "## 6. How much of the next 13 weeks is already known?\nOffers are agreed 30 to 59 days ahead, so the plan runs out before the forecast does."),
    ("code", """\
p = sql(\"\"\"WITH h AS (SELECT c.date, CAST(floor((c.date - DATE '2026-11-30') / 7) + 1 AS INT) AS week_ahead FROM calendar c WHERE NOT is_history)
         SELECT week_ahead, min(h.date) AS week_start, coalesce(sum(items_on_offer), 0) AS offer_item_days FROM h LEFT JOIN promo_plan p USING (date) GROUP BY 1 ORDER BY 1\"\"\")
usual = sql("SELECT sum(items_on_offer) / (SELECT count(DISTINCT week_start) FROM calendar WHERE is_history) AS x FROM promo_plan JOIN calendar USING (date) WHERE is_history").x[0]
print(p.to_string(index=False)); print(f"\\nusual offer item-days a week: {usual:.1f}; weeks with none agreed yet: {(p.offer_item_days == 0).sum()} of 13")"""),
]


from nb02_cells import NB02  # noqa: E402  (kept in its own file: notebook 02 is long)
from nb03_cells import NB03  # noqa: E402
from nb04_cells import NB04  # noqa: E402
from nb05_cells import NB05  # noqa: E402
from nb06_cells import NB06  # noqa: E402


def build(name: str, cells) -> None:
    nb = nbf.v4.new_notebook(metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}, "language_info": {"name": "python"}})
    for i, (kind, src) in enumerate(cells):
        c = nbf.v4.new_markdown_cell(src) if kind == "md" else nbf.v4.new_code_cell(src)
        c["id"] = f"c{i:02d}"
        nb.cells.append(c)
    NB.mkdir(exist_ok=True)
    nbf.write(nb, NB / name)
    print("wrote", name)


if __name__ == "__main__":
    filt = sys.argv[1] if len(sys.argv) > 1 else ""
    for name, cells in {"01_data_quality.ipynb": NB01, "02_eda.ipynb": NB02, "03_sql_features.ipynb": NB03, "04_models.ipynb": NB04, "05_dashboard.ipynb": NB05, "06_impact.ipynb": NB06}.items():
        if filt in name:
            build(name, cells)
