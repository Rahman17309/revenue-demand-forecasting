"""Rupee impact of the forecasts: what the better forecast is worth to the stores and to Finance, and what it is not worth.

Nothing is refitted. sql/09_impact.sql reads the published forecasts; this script turns forecast errors into stock and cash.

1. Store replenishment (the demand forecast). Each method orders forecast x a buffer, one buffer per category, sized on the
   backtest so that 97% of demand is served (fill rate). At the same fill rate, a better forecast needs less spare stock.
   Spare perishable stock is partly written off; spare storable stock is carried. The buffers are then applied unchanged to the
   holdout, which shows whether each method still serves 97% out of sample. Annual value = the backtest spare-stock ratio x a
   year of demand (the 52 weeks to 29 Nov 2026). The measured interval comes from resampling the 18 backtest origins (buffers
   re-sized in every draw); margins, write-off and carrying rates are named assumptions with low / base / high values and are
   reported separately from it.
2. Finance's cash buffer (the revenue forecast). The buffer the cash plan needs to survive 9 quarters in 10 is sized from the
   16 backtest quarters of each method, and its annual cost is the buffer x a cost of funds.
3. Diwali weeks, and the stock the old rule would put on the shelves in the live 28 days (an exposure, not a measured saving).

Checks (data/impact/checks.json) tie every input back to the published scores before anything is written.
Outputs: data/impact/{buffers,replenishment,replenishment_value,sensitivity,cash_buffer,diwali,live_exposure,levers,bootstrap}.csv, impact.json
Run:  python src/impact.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parents[1]
FEAT, MART, MODELS, OUT = ROOT / "data/features", ROOT / "data/mart", ROOT / "data/models", ROOT / "data/impact"
SEED, DRAWS = 2026, 1000
FILL = 0.97                                  # share of demand the stores aim to serve
FILL_SENS = [0.95, 0.97, 0.99]
MODEL, RULE, OLD = "Prophet", "last 4 same weekdays", "same day last year x level"   # chosen model, best simple rule, "copy last year"
REV_MODEL, REV_OLD = "ETS", "same week last year"

# Named assumptions (low, base, high). None of these is in the data.
ASSUME = {
    "gross_margin": (0.15, 0.20, 0.25),          # share of the selling price; unit cost = price x (1 - margin)
    "perishable_writeoff": (0.30, 0.50, 0.70),   # share of spare perishable units thrown away (the rest sold next day or marked down)
    "carrying_rate": (0.15, 0.20, 0.25),         # yearly cost of holding storable stock (capital, space, shrinkage), share of its cost
    "cost_of_funds": (0.08, 0.10, 0.12),         # yearly cost of cash held back as a buffer
}


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET threads = 1")
    con.execute(f"CREATE VIEW revenue_weekly AS SELECT * FROM read_csv('{(FEAT / 'revenue_weekly.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW revenue_forecasts AS SELECT * FROM read_csv('{(MODELS / 'revenue_forecasts.csv').as_posix()}', header = true)")
    con.execute(f"CREATE VIEW demand_forecasts AS SELECT * FROM '{(MODELS / 'demand_forecasts.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW store_category_daily AS SELECT * FROM '{(MART / 'store_category_daily.parquet').as_posix()}'")
    con.execute(f"CREATE VIEW weekly_company AS SELECT * FROM read_csv('{(MART / 'weekly_company.csv').as_posix()}', header = true)")
    con.execute((ROOT / "sql/09_impact.sql").read_text())
    return con


def size_buffer(f: np.ndarray, a: np.ndarray, w: np.ndarray, target: float) -> float:
    """Multiplier k so that sum(w * min(k f, a)) / sum(w a) = target."""
    tot = (w * a).sum()
    return brentq(lambda k: (w * np.minimum(k * f, a)).sum() / tot - target, 0.3, 5.0, xtol=1e-9)


def spare_ratios(g: pd.DataFrame, origin_w: dict, target: float) -> dict:
    """Per category: buffer k and spare units / demand on the (weighted) backtest rows of one method."""
    out = {}
    for c, h in g.groupby("category"):
        w = h.origin_id.map(origin_w).to_numpy(float)
        f, a = h.forecast.to_numpy(), h.actual_demand.to_numpy()
        k = size_buffer(f, a, w, target)
        order = k * f
        out[c] = (k, (w * (order - np.minimum(order, a))).sum() / (w * a).sum())
    return out


def annual_cost(spare: dict, cat: pd.DataFrame, margin: float, writeoff: float, carry: float) -> float:
    """Yearly cost of the spare stock: perishables written off, storables carried."""
    total = 0.0
    for r in cat.itertuples():
        unit_cost = r.price * (1 - margin)
        spare_units = spare[r.category] * r.demand_units_year          # spare unit-days in a year
        total += spare_units * unit_cost * (writeoff if r.perishable else carry / 365)
    return total


def value_range(fn) -> tuple[float, float, float]:
    """Evaluate fn(margin, writeoff, carry) at every corner of the assumption box; return (low, base, high)."""
    m, w, c = ASSUME["gross_margin"], ASSUME["perishable_writeoff"], ASSUME["carrying_rate"]
    corners = [fn(a, b, d) for a in (m[0], m[2]) for b in (w[0], w[2]) for d in (c[0], c[2])]
    return min(corners), fn(m[1], w[1], c[1]), max(corners)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = connect()
    df = lambda s: con.sql(s).df()
    sel = json.loads((MODELS / "selection.json").read_text())
    checks: list[dict] = []

    def check(name: str, ok, detail="") -> None:
        checks.append({"check": name, "passed": bool(ok), "detail": str(detail)})

    cat = df("SELECT * FROM imp_category")
    dem = df("SELECT * FROM imp_demand")
    raw = df("SELECT * FROM imp_demand_raw")
    rq = df("SELECT * FROM imp_rev_quarters")
    live_rev = df("SELECT * FROM imp_rev_live").set_index("model").plan_total
    diw = df("SELECT * FROM imp_diwali")
    live_dem = df("SELECT * FROM imp_live_demand")

    # ------------------------------------------------------------------ checks on the inputs
    rw = raw.set_index(["purpose", "model"]).wape
    dsel = {s["model"]: s["tests"][0] for s in sel["demand"]["steps"]}
    check("demand names match selection.json", sel["demand"]["chosen"] == MODEL and sel["demand"]["bar"] == RULE and sel["revenue"]["chosen"] == REV_MODEL
          and sel["revenue"]["bar"] == REV_OLD, f"{MODEL} vs {RULE}; {REV_MODEL} vs {REV_OLD}")
    check("backtest demand WAPE reproduces selection.json", abs(rw["backtest", MODEL] - dsel[MODEL]["wape"]) < 1e-9 and abs(rw["backtest", RULE] - dsel[MODEL]["wape_against"]) < 1e-9,
          f"{rw['backtest', MODEL]:.4%} / {rw['backtest', RULE]:.4%}")
    check("holdout demand WAPE matches the README (11.1% vs 15.3%)", round(rw["holdout", MODEL], 3) == 0.111 and round(rw["holdout", RULE], 3) == 0.153,
          f"{rw['holdout', MODEL]:.2%} / {rw['holdout', RULE]:.2%}")
    n = dem.groupby(["purpose", "model"]).size()
    check("scored demand rows: 43,952 backtest and 8,064 holdout per method", (n.xs("backtest") == 43952).all() and (n.xs("holdout") == 8064).all(), n.to_dict())
    tie = df("SELECT sum(net_sales) AS x FROM weekly_company WHERE week_start BETWEEN DATE '2025-12-01' AND DATE '2026-11-23'").x[0]
    check("category sales for the year tie to the company mart", abs(cat.net_sales.sum() - tie) < 1, f"Rs {cat.net_sales.sum():,.0f} vs Rs {tie:,.0f}")
    q = rq.groupby(["purpose", "model"]).size()
    check("16 backtest quarters and 1 holdout quarter per revenue method", (q.xs("backtest") == 16).all() and (q.xs("holdout") == 1).all(), q.to_dict())
    ets_q = rq[(rq.purpose == "backtest") & (rq.model == REV_MODEL)].total_log_err.to_numpy()
    lo, hi = math.exp(np.quantile(ets_q, .1)) - 1, math.exp(np.quantile(ets_q, .9)) - 1
    check("ETS quarter range is -5.3% to +3.3% (day-5 dashboard)", round(lo, 3) == -0.053 and round(hi, 3) == 0.033, f"{lo:+.2%} / {hi:+.2%}")
    check("live plans: ETS Rs 19.40 cr, same week last year Rs 20.22 cr", round(live_rev[REV_MODEL] / 1e7, 2) == 19.40 and round(live_rev[REV_OLD] / 1e7, 2) == 20.22,
          f"{live_rev[REV_MODEL] / 1e7:.2f} / {live_rev[REV_OLD] / 1e7:.2f}")
    lp = live_dem[live_dem.model == MODEL]
    check("live store demand: Prophet 494,787 units against 525,883 in the last 28 days", round(lp.units.sum()) == 494787 and round(lp.last28_units.sum()) == 525883,
          f"{lp.units.sum():,.0f} / {lp.last28_units.sum():,.0f}")

    # ------------------------------------------------------------------ 1. replenishment at a matched fill rate
    bt = dem[dem.purpose == "backtest"]
    ones = {o: 1.0 for o in bt.origin_id.unique()}
    buffers, spare_by_target = {}, {}
    for m, g in bt.groupby("model"):
        for target in FILL_SENS:
            r = spare_ratios(g, ones, target)
            for c, (k, sp) in r.items():
                buffers[(m, c, target)] = k
            spare_by_target[(m, target)] = {c: sp for c, (k, sp) in r.items()}
    spare_bt = {m: spare_by_target[(m, FILL)] for m in bt.model.unique()}
    buf = pd.DataFrame([(m, c, t, k) for (m, c, t), k in buffers.items()], columns=["model", "category", "fill_target", "buffer"])

    def simulate(rows: pd.DataFrame, target: float) -> pd.DataFrame:
        k = buf[buf.fill_target == target].set_index(["model", "category"]).buffer
        x = rows.assign(buffer=k.reindex(pd.MultiIndex.from_frame(rows[["model", "category"]])).to_numpy())
        x["order"] = x.forecast * x.buffer
        x["served"] = np.minimum(x.order, x.actual_demand)
        x["short"] = x.actual_demand - x.served
        x["spare"] = x.order - x.served
        return x

    rep_rows = []
    for target in FILL_SENS:
        x = simulate(dem, target)
        x["demand_value"] = x.actual_demand * x.price
        x["short_value"] = x.short * x.price
        x["spare_value"] = x.spare * x.price
        g = x.groupby(["purpose", "model", "perishable"])[["actual_demand", "short", "spare", "demand_value", "short_value", "spare_value"]].sum().reset_index()
        g["fill_target"] = target
        rep_rows.append(g)
    rep = pd.concat(rep_rows, ignore_index=True)
    rep_all = rep.groupby(["fill_target", "purpose", "model"])[["actual_demand", "short", "spare", "demand_value", "short_value", "spare_value"]].sum().reset_index()
    rep_all["fill_rate"] = 1 - rep_all.short / rep_all.actual_demand
    rep_all["spare_share"] = rep_all.spare / rep_all.actual_demand
    fr = simulate(bt, FILL).groupby(["model", "category"]).apply(lambda h: 1 - h.short.sum() / h.actual_demand.sum(), include_groups=False)
    check("every method x category serves 97% of backtest demand", (fr - FILL).abs().max() < 1e-6, f"max gap {(fr - FILL).abs().max():.1e}")

    # holdout, out of sample: rupee cost over the 84 days at base assumptions (lost margin + spare stock)
    m0, w0, c0 = (ASSUME[k][1] for k in ("gross_margin", "perishable_writeoff", "carrying_rate"))
    ho = rep[(rep.purpose == "holdout") & (rep.fill_target == FILL)].copy()
    ho["lost_margin"] = ho.short_value * m0
    ho["spare_cost"] = ho.spare_value * (1 - m0) * np.where(ho.perishable, w0, c0 / 365)
    ho_cost = ho.groupby("model")[["short_value", "spare_value", "lost_margin", "spare_cost"]].sum()
    ho_cost["total_cost"] = ho_cost.lost_margin + ho_cost.spare_cost

    # yearly value of the spare stock avoided, per comparison, and its measured interval (bootstrap of the 18 origins)
    yearly = {m: value_range(lambda a, b, d, m=m: annual_cost(spare_bt[m], cat, a, b, d)) for m in spare_bt}
    rng = np.random.default_rng(SEED)
    origins = np.sort(bt.origin_id.unique())
    keep = [MODEL, RULE, OLD]
    groups = {m: bt[bt.model == m] for m in keep}
    draw_spares = []
    for _ in range(DRAWS):
        pick = rng.choice(origins, len(origins), replace=True)
        w = {o: float((pick == o).sum()) for o in origins}
        w = {o: v for o, v in w.items() if v > 0}
        s = {}
        for m in keep:
            g = groups[m][groups[m].origin_id.isin(list(w))]
            s[m] = {c: v[1] for c, v in spare_ratios(g, w, FILL).items()}
        draw_spares.append(s)
    year_units = cat.set_index("category").demand_units_year
    gap = lambda s, other, a, b, d: annual_cost(s[other], cat, a, b, d) - annual_cost(s[MODEL], cat, a, b, d)
    corners = [(a, b, d) for a in ASSUME["gross_margin"][::2] for b in ASSUME["perishable_writeoff"][::2] for d in ASSUME["carrying_rate"][::2]]
    lo_c = {o: min(corners, key=lambda z, o=o: gap(spare_bt, o, *z)) for o in (RULE, OLD)}
    hi_c = {o: max(corners, key=lambda z, o=o: gap(spare_bt, o, *z)) for o in (RULE, OLD)}
    draws = [{"vs_rule": gap(s, RULE, m0, w0, c0), "vs_old": gap(s, OLD, m0, w0, c0),
              "vs_rule_low": gap(s, RULE, *lo_c[RULE]), "vs_rule_high": gap(s, RULE, *hi_c[RULE]),
              "vs_old_low": gap(s, OLD, *lo_c[OLD]), "vs_old_high": gap(s, OLD, *hi_c[OLD]),
              "spare_model": sum(s[MODEL][c] * year_units[c] for c in year_units.index) / year_units.sum(),
              "spare_rule": sum(s[RULE][c] * year_units[c] for c in year_units.index) / year_units.sum()} for s in draw_spares]
    boot = pd.DataFrame(draws)
    point_vs_rule = annual_cost(spare_bt[RULE], cat, m0, w0, c0) - annual_cost(spare_bt[MODEL], cat, m0, w0, c0)
    point_vs_old = annual_cost(spare_bt[OLD], cat, m0, w0, c0) - annual_cost(spare_bt[MODEL], cat, m0, w0, c0)
    s_all = spare_ratios(groups[MODEL], {o: 1.0 for o in origins}, FILL)
    check("bootstrap with every origin once reproduces the point estimate", all(abs(s_all[c][1] - spare_bt[MODEL][c]) < 1e-12 for c in s_all), "max gap < 1e-12")
    ci = lambda col: (float(np.quantile(boot[col], .025)), float(np.quantile(boot[col], .975)))
    vs_rule_assume = value_range(lambda a, b, d: annual_cost(spare_bt[RULE], cat, a, b, d) - annual_cost(spare_bt[MODEL], cat, a, b, d))
    vs_old_assume = value_range(lambda a, b, d: annual_cost(spare_bt[OLD], cat, a, b, d) - annual_cost(spare_bt[MODEL], cat, a, b, d))

    # per category, base assumptions
    pc = []
    for r in cat.itertuples():
        unit_cost = r.price * (1 - m0)
        f = w0 if r.perishable else c0 / 365
        row = {"category": r.category, "perishable": r.perishable, "price": r.price, "demand_units_year": r.demand_units_year, "demand_value_year": r.demand_value_year}
        for m in (MODEL, RULE, OLD):
            row[f"buffer {m}"] = buffers[(m, r.category, FILL)]
            row[f"spare {m}"] = spare_bt[m][r.category]
            row[f"cost {m}"] = spare_bt[m][r.category] * r.demand_units_year * unit_cost * f
        row["saving_vs_rule"] = row[f"cost {RULE}"] - row[f"cost {MODEL}"]
        row["saving_vs_old"] = row[f"cost {OLD}"] - row[f"cost {MODEL}"]
        pc.append(row)
    pc = pd.DataFrame(pc)
    check("per-category savings add up to the total", abs(pc.saving_vs_rule.sum() - point_vs_rule) < 1e-6 and abs(pc.saving_vs_old.sum() - point_vs_old) < 1e-6,
          f"Rs {point_vs_rule:,.0f} / Rs {point_vs_old:,.0f}")

    # sensitivity: the saving at other fill targets, base assumptions
    sens = pd.DataFrame([{"fill_target": t, "other": o,
                          "saving": annual_cost(spare_by_target[(o, t)], cat, m0, w0, c0) - annual_cost(spare_by_target[(MODEL, t)], cat, m0, w0, c0)}
                         for t in FILL_SENS for o in (RULE, OLD)])

    # ------------------------------------------------------------------ 2. Finance's cash buffer
    cash = []
    for m in (REV_MODEL, REV_OLD, "Prophet", "Diwali-aligned last year"):
        e = rq[(rq.purpose == "backtest") & (rq.model == m)].total_log_err.to_numpy()
        h = rq[(rq.purpose == "holdout") & (rq.model == m)].iloc[0]
        share = 1 - math.exp(np.quantile(e, .1))
        cash.append({"model": m, "quarter_wape_mean": float(np.mean(np.abs(np.exp(e) - 1))), "quarter_bias_mean": float(np.mean(np.exp(-e) - 1)),
                     "q10_log_err": float(np.quantile(e, .1)), "buffer_share": share, "live_plan": float(live_rev[m]), "buffer_rs": share * float(live_rev[m]),
                     "holdout_actual": float(h.actual_total), "holdout_forecast": float(h.forecast_total), "holdout_error": float(h.actual_total / h.forecast_total - 1),
                     "holdout_within_buffer": bool(h.actual_total >= h.forecast_total * (1 - share))})
    cash = pd.DataFrame(cash)
    cb = cash.set_index("model")
    e_m = rq[(rq.purpose == "backtest") & (rq.model == REV_MODEL)].set_index("origin_id").total_log_err
    e_o = rq[(rq.purpose == "backtest") & (rq.model == REV_OLD)].set_index("origin_id").total_log_err
    bd = []
    idx = e_m.index.to_numpy()
    for _ in range(DRAWS):
        p = rng.choice(idx, len(idx), replace=True)
        bd.append((1 - math.exp(np.quantile(e_o[p], .1))) * live_rev[REV_OLD] - (1 - math.exp(np.quantile(e_m[p], .1))) * live_rev[REV_MODEL])
    bd = np.array(bd)
    buffer_gap = cb.loc[REV_OLD, "buffer_rs"] - cb.loc[REV_MODEL, "buffer_rs"]
    cf = ASSUME["cost_of_funds"]
    plan_gap = live_rev[REV_OLD] - live_rev[REV_MODEL]
    check("cash buffers: ETS buffer is plan x (1 - exp(q10)) of its 16 quarters", abs(cb.loc[REV_MODEL, "buffer_share"] + lo) < 1e-12, f"{cb.loc[REV_MODEL, 'buffer_share']:.2%}")

    # ------------------------------------------------------------------ 3. Diwali weeks and the live exposure
    diw_bt = diw[diw.purpose == "backtest"]
    check("the backtest contains Diwali weeks for ETS and the aligned copy", {REV_MODEL, "Diwali-aligned last year"} <= set(diw_bt.model) and len(diw_bt.week_start.unique()) >= 2,
          ", ".join(str(d)[:10] for d in sorted(diw_bt.week_start.unique())))

    kb = buf[buf.fill_target == FILL].set_index(["model", "category"]).buffer
    le = live_dem.pivot(index="category", columns="model", values="units")
    ex = cat.set_index("category")[["perishable", "price"]].join(le[[MODEL, RULE, OLD]])
    ex["order_model"] = ex[MODEL] * [kb[MODEL, c] for c in ex.index]
    ex["order_rule"] = ex[RULE] * [kb[RULE, c] for c in ex.index]
    ex["order_old"] = ex[OLD] * [kb[OLD, c] for c in ex.index]
    ex["extra_units_rule"] = ex.order_rule - ex.order_model
    ex["extra_value_rule"] = ex.extra_units_rule * ex.price
    ex["extra_cost_rule"] = ex.extra_value_rule * (1 - m0)
    ex = ex.reset_index()

    # ------------------------------------------------------------------ levers, one table
    levers = pd.DataFrame([
        {"lever": "Order stock from the Prophet forecast instead of the last-4-weekdays rule, a year", "kind": "measured on backtest, valued on assumptions",
         "low": ci("vs_rule_low")[0], "base": point_vs_rule, "high": ci("vs_rule_high")[1]},
        {"lever": "Order stock from the Prophet forecast instead of copying last year, a year", "kind": "measured on backtest, valued on assumptions",
         "low": ci("vs_old_low")[0], "base": point_vs_old, "high": ci("vs_old_high")[1]},
        {"lever": "Cash buffer sized on ETS instead of copying last year, a year (negative: costs more)", "kind": "measured on 16 quarters, valued on the cost of funds",
         "low": min(0.0, float(np.quantile(bd, .025)) * cf[0]), "base": buffer_gap * cf[1], "high": float(np.quantile(bd, .975)) * cf[2]},
        {"lever": "Stock the old rule would add in the live 28 days, at cost", "kind": "exposure (model assumed right)",
         "low": float(ex.extra_cost_rule.clip(lower=0).sum() * (1 - ASSUME['gross_margin'][2]) / (1 - m0)), "base": float(ex.extra_cost_rule.clip(lower=0).sum()),
         "high": float(ex.extra_cost_rule.clip(lower=0).sum() * (1 - ASSUME['gross_margin'][0]) / (1 - m0))},
    ])
    check("every lever has low <= base <= high", ((levers.low <= levers.base + 1e-6) & (levers.base <= levers.high + 1e-6)).all(), levers[["low", "base", "high"]].round(0).values.tolist())

    failed = [c for c in checks if not c["passed"]]
    (OUT / "checks.json").write_text(json.dumps({"passed": len(checks) - len(failed), "total": len(checks), "checks": checks}, indent=2) + "\n")
    for c in checks:
        print("PASS" if c["passed"] else "FAIL", "|", c["check"], "|", c["detail"])
    if failed:
        print(f"\n{len(failed)} check(s) failed: nothing written beyond checks.json")
        sys.exit(1)

    buf.to_csv(OUT / "buffers.csv", index=False, float_format="%.6f")
    rep_all.to_csv(OUT / "replenishment.csv", index=False, float_format="%.6f")
    pc.to_csv(OUT / "replenishment_value.csv", index=False, float_format="%.6f")
    cash.to_csv(OUT / "cash_buffer.csv", index=False, float_format="%.6f")
    diw.to_csv(OUT / "diwali.csv", index=False, float_format="%.6f")
    ex.to_csv(OUT / "live_exposure.csv", index=False, float_format="%.6f")
    levers.to_csv(OUT / "levers.csv", index=False, float_format="%.2f")
    boot.to_csv(OUT / "bootstrap.csv", index=False, float_format="%.6f")
    sens.to_csv(OUT / "sensitivity.csv", index=False, float_format="%.2f")
    summary = {
        "assumptions": ASSUME, "fill_target": FILL, "draws": DRAWS, "seed": SEED,
        "year": "1 Dec 2025 to 29 Nov 2026", "year_sales": float(cat.net_sales.sum()), "year_demand_value": float(cat.demand_value_year.sum()),
        "replenishment": {
            "spare_share_backtest": {m: float(rep_all.query("fill_target == @FILL and purpose == 'backtest' and model == @m").spare_share.iloc[0]) for m in spare_bt},
            "holdout": {m: {"fill_rate": float(rep_all.query("fill_target == @FILL and purpose == 'holdout' and model == @m").fill_rate.iloc[0]),
                            "spare_share": float(rep_all.query("fill_target == @FILL and purpose == 'holdout' and model == @m").spare_share.iloc[0]),
                            "cost_base": float(ho_cost.loc[m, "total_cost"]), "lost_margin_base": float(ho_cost.loc[m, "lost_margin"]),
                            "spare_cost_base": float(ho_cost.loc[m, "spare_cost"])} for m in spare_bt},
            "yearly_cost": {m: dict(zip(("low", "base", "high"), v)) for m, v in yearly.items()},
            "saving_vs_rule": {"base": point_vs_rule, "ci95": ci("vs_rule"), "assumption_range": vs_rule_assume[::2]},
            "saving_vs_old": {"base": point_vs_old, "ci95": ci("vs_old"), "assumption_range": vs_old_assume[::2]},
            "spare_share_year_ci95": {"model": ci("spare_model"), "rule": ci("spare_rule")},
            "perishable_share_of_saving_vs_rule": float(pc[pc.perishable].saving_vs_rule.sum() / point_vs_rule),
        },
        "cash": {"buffer_gap_rs": float(buffer_gap), "buffer_gap_ci95": [float(np.quantile(bd, .025)), float(np.quantile(bd, .975))],
                 "yearly_cost_of_gap": {"low": float(buffer_gap * cf[0]), "base": float(buffer_gap * cf[1]), "high": float(buffer_gap * cf[2])},
                 "plan_gap_rs": float(plan_gap)},
        "live_exposure": {"extra_units_rule": float(ex.extra_units_rule.sum()), "extra_cost_rule_positive": float(ex.extra_cost_rule.clip(lower=0).sum()),
                          "extra_cost_rule_net": float(ex.extra_cost_rule.sum())},
        "checks": f"{len(checks)}/{len(checks)}",
    }
    (OUT / "impact.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\n{len(checks)}/{len(checks)} checks passed; wrote data/impact/")
    print(f"replenishment, a year: Prophet saves Rs {point_vs_rule / 1e5:.1f} lakh against the 4-weekday rule (95% CI {ci('vs_rule')[0] / 1e5:.1f} to {ci('vs_rule')[1] / 1e5:.1f}), "
          f"Rs {point_vs_old / 1e5:.1f} lakh against copying last year")
    print(f"cash buffer: Rs {cb.loc[REV_MODEL, 'buffer_rs'] / 1e7:.2f} cr (ETS) vs Rs {cb.loc[REV_OLD, 'buffer_rs'] / 1e7:.2f} cr (copy last year); "
          f"cost of the gap Rs {buffer_gap * cf[1] / 1e5:.1f} lakh a year at {cf[1]:.0%}")


if __name__ == "__main__":
    main()
