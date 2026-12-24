"""Fit the forecasting models on every origin in backtest_origins (backtest, holdout and live) and write their forecasts.

Models (specification fixed in docs/forecast_plan.md on 24 Dec 2026, before any of them was fitted):
  revenue  weekly sales per store-day, 13 weeks ahead, multiplied back by planned store-days
           - seasonal naive and Diwali-aligned naive (copied from sql/03, already point-in-time)
           - ETS: damped additive trend + 52-week additive season on log sales per store-day
           - Prophet: yearly shape + payday, offers, Diwali weeks, spring festivals, Dussehra, other festivals
  demand   units per store x category x day, 28 days ahead
           - last 4 same weekdays and same day last year x level (from sql/04)
           - ETS: damped additive trend + 7-day additive season on log(1 + units), one model per store x category
           - Prophet: weekly + yearly shape, festival holidays, payday week, offers, offer depth, offer just ended

Every model sees only rows dated before its origin. Future inputs (offers, payday, festivals, planned store-days) come from the
point-in-time tables in data/features/, so a backtest forecast only knows what a planner knew that Monday.

Outputs: data/models/revenue_forecasts.csv, data/models/demand_forecasts.parquet, data/models/fit_log.json
Run:  python src/fit_models.py [revenue|demand]       (about 10 minutes on 2 cores, most of it the 2,000 Prophet demand fits)
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
FEAT, MART, OUT = DATA / "features", DATA / "mart", DATA / "models"
DEMAND_START = pd.Timestamp("2023-07-03")
SEED = 2026
OTHER_FESTIVALS = ("Ganesh Chaturthi", "Christmas", "New Year", "Sankranti")
REV_REGS = ["payday_days", "offers", "diwali_before", "diwali_week", "diwali_after", "spring_festival", "dussehra", "other_festival"]
DEM_REGS = ["payday", "offer_items", "offer_depth", "offer_ended"]


def quiet() -> None:
    logging.getLogger("cmdstanpy").setLevel(logging.ERROR)
    logging.getLogger("prophet").setLevel(logging.ERROR)
    warnings.filterwarnings("ignore")


# ----------------------------------------------------------------------------------------------------------- revenue
def revenue_inputs(frame: pd.DataFrame, offers_col: str) -> pd.DataFrame:
    fest = frame.festivals.fillna("")
    off = frame.diwali_week_offset
    return pd.DataFrame({
        "payday_days": frame.payday_days.astype(float),
        "offers": frame[offers_col].astype(float) / 100,            # hundreds of offer item-days a week
        "diwali_before": (off == -1).astype(float),
        "diwali_week": (off == 0).astype(float),
        "diwali_after": (off == 1).astype(float),
        "spring_festival": (frame.spring_festivals_in_week > 0).astype(float),
        "dussehra": fest.str.contains("Dussehra").astype(float),
        "other_festival": fest.apply(lambda s: float(any(f in s for f in OTHER_FESTIVALS))),
    }, index=frame.index)


def fit_revenue_origin(args) -> list[dict]:
    quiet()
    from prophet import Prophet
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel

    o, hist, fut = args
    y = np.log(hist.sales_per_store_day.to_numpy())
    rows, h = [], len(fut)
    base = {"purpose": o.purpose, "origin_id": o.origin_id, "origin": o.origin}
    days = fut.planned_store_days.to_numpy()

    def emit(model, med, lo80=None, hi80=None, lo95=None, hi95=None):
        for i, r in enumerate(fut.itertuples()):
            rows.append({**base, "horizon": r.horizon, "week_start": r.week_start, "model": model, "forecast": med[i] * days[i],
                         "lo80": None if lo80 is None else lo80[i] * days[i], "hi80": None if hi80 is None else hi80[i] * days[i],
                         "lo95": None if lo95 is None else lo95[i] * days[i], "hi95": None if hi95 is None else hi95[i] * days[i],
                         "actual": r.actual_net_sales})

    # ETS: no outside inputs
    ys = pd.Series(y, index=pd.DatetimeIndex(pd.to_datetime(hist.week_start), freq="W-MON"))   # statsmodels needs an index for ranges
    ets = ETSModel(ys, error="add", trend="add", damped_trend=True, seasonal="add", seasonal_periods=52).fit(disp=False, maxiter=2000)
    p80 = ets.get_prediction(start=len(y), end=len(y) + h - 1).summary_frame(alpha=.2)
    p95 = ets.get_prediction(start=len(y), end=len(y) + h - 1).summary_frame(alpha=.05)
    emit("ETS", np.exp(p80["mean"].to_numpy()), np.exp(p80.pi_lower.to_numpy()), np.exp(p80.pi_upper.to_numpy()),
         np.exp(p95.pi_lower.to_numpy()), np.exp(p95.pi_upper.to_numpy()))

    # Prophet: yearly shape + known-ahead inputs
    df = pd.DataFrame({"ds": pd.to_datetime(hist.week_start).to_numpy(), "y": y}).join(revenue_inputs(hist, "offers_hist").reset_index(drop=True))
    m = Prophet(yearly_seasonality=6, weekly_seasonality=False, daily_seasonality=False, uncertainty_samples=1000)
    for c in REV_REGS:
        m.add_regressor(c)
    m.fit(df, seed=SEED)
    fdf = pd.DataFrame({"ds": pd.to_datetime(fut.week_start).to_numpy()}).join(revenue_inputs(fut, "offer_input").reset_index(drop=True))
    np.random.seed(SEED + int(o.origin_id))
    sims = np.exp(m.predictive_samples(fdf)["yhat"])           # weeks x 1000 paths
    q = np.quantile(sims, [.5, .1, .9, .025, .975], axis=1)
    emit("Prophet", q[0], q[1], q[2], q[3], q[4])
    return rows


def run_revenue() -> dict:
    t0 = time.time()
    origins = pd.read_csv(FEAT / "backtest_origins.csv", parse_dates=["origin"]).query("model == 'revenue'")
    weekly = pd.read_csv(FEAT / "revenue_weekly.csv", parse_dates=["week_start"])
    asof = pd.read_csv(FEAT / "revenue_asof.csv", parse_dates=["origin", "week_start"])
    promo = pd.read_csv(MART / "promo_plan.csv", parse_dates=["date"])
    cal = pd.read_csv(MART / "calendar.csv", parse_dates=["date", "week_start"])
    wk_offers = promo.merge(cal[["date", "week_start"]], on="date").groupby("week_start").items_on_offer.sum().rename("offers_hist")
    weekly = weekly.merge(wk_offers, left_on="week_start", right_index=True, how="left").fillna({"offers_hist": 0})

    tasks = []
    for _, o in origins.iterrows():
        hist = weekly[(weekly.week_start < o.origin) & weekly.is_history].reset_index(drop=True)
        fut = asof[asof.origin_id == o.origin_id].sort_values("horizon").reset_index(drop=True)
        tasks.append((o, hist, fut))
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        rows = [r for part in ex.map(fit_revenue_origin, tasks) for r in part]

    fc = pd.DataFrame(rows)
    naive = []
    for col, name in [("naive_forecast", "same week last year"), ("aligned_naive_forecast", "Diwali-aligned last year")]:
        naive.append(asof.merge(origins[["origin_id", "purpose"]], on=["origin_id", "purpose"])
                     .assign(model=name, forecast=asof[col], actual=asof.actual_net_sales)
                     [["purpose", "origin_id", "origin", "horizon", "week_start", "model", "forecast", "actual"]])
    fc = pd.concat([*naive, fc], ignore_index=True).sort_values(["origin_id", "model", "horizon"], kind="stable")
    fc["origin"] = pd.to_datetime(fc.origin).dt.date
    fc["week_start"] = pd.to_datetime(fc.week_start).dt.date
    OUT.mkdir(parents=True, exist_ok=True)
    fc.to_csv(OUT / "revenue_forecasts.csv", index=False, float_format="%.2f")
    return {"revenue_origins": len(tasks), "revenue_rows": len(fc), "revenue_seconds": round(time.time() - t0, 1)}


# ----------------------------------------------------------------------------------------------------------- demand
def daily_inputs() -> pd.DataFrame:
    """Calendar and chain-wide offer inputs for every category x day (history only: the future comes from demand_asof)."""
    cal = pd.read_csv(MART / "calendar.csv", parse_dates=["date"])
    promo = pd.read_csv(MART / "promo_plan.csv", parse_dates=["date"])
    cats = pd.read_parquet(MART / "store_category_daily.parquet", columns=["category"]).category.unique()
    g = pd.MultiIndex.from_product([cal.date, sorted(cats)], names=["date", "category"]).to_frame(index=False)
    g = g.merge(cal[["date", "first_week_of_month"]], on="date").merge(promo[["date", "category", "items_on_offer", "avg_discount_on_offer"]], on=["date", "category"], how="left")
    g = g.fillna({"items_on_offer": 0, "avg_discount_on_offer": 0}).sort_values(["category", "date"])
    on = (g.items_on_offer > 0).astype(int)
    last7 = on.groupby(g.category).transform(lambda s: s.shift(1).rolling(7, min_periods=1).max()).fillna(0)
    return pd.DataFrame({"date": g.date, "category": g.category, "payday": g.first_week_of_month.astype(float),
                         "offer_items": g.items_on_offer.astype(float), "offer_depth": g.avg_discount_on_offer.astype(float),
                         "offer_ended": ((last7 > 0) & (on == 0)).astype(float)})


def holidays() -> pd.DataFrame:
    cal = pd.read_csv(MART / "calendar.csv", parse_dates=["date"])
    f = cal.dropna(subset=["festival"]).assign(holiday=lambda d: d.festival.str.split("+")).explode("holiday")
    f["holiday"] = f.holiday.str.strip()
    return pd.DataFrame({"holiday": f.holiday, "ds": f.date, "lower_window": np.where(f.holiday == "Diwali", -10, -3), "upper_window": 1})


def fit_demand_origin(args) -> tuple[list[pd.DataFrame], dict]:
    quiet()
    from prophet import Prophet
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel

    o, hist, fut, hol = args
    out, log = [], {"ets_fallback": 0, "series": 0, "no_yearly": 0}
    for (store, cat), f in fut.groupby(["store_id", "category"], sort=True):
        log["series"] += 1
        h = hist[(hist.store_id == store) & (hist.category == cat)].sort_values("date")
        f = f.sort_values("date")
        open_ = f.planned_open.to_numpy()
        days = (f.date.max() - h.date.max()).days       # steps from the last history day to the last forecast day

        # ETS on a gap-free daily series (closure days interpolated in log space)
        s = pd.Series(np.log1p(h.demand_units.to_numpy()), index=h.date).asfreq("D").interpolate()
        try:
            ets = ETSModel(s.to_numpy(), error="add", trend="add", damped_trend=True, seasonal="add", seasonal_periods=7).fit(disp=False, maxiter=1000)
            path = ets.forecast(days)
            idx = pd.date_range(s.index[-1] + pd.Timedelta(days=1), periods=days)
            ets_fc = np.expm1(pd.Series(path, index=idx).reindex(f.date).to_numpy())
        except Exception:                                # recorded in fit_log.json; falls back to the bar
            log["ets_fallback"] += 1
            ets_fc = f.recent_weekday_forecast.to_numpy()

        # Prophet with known-ahead inputs
        yearly = (h.date.max() - h.date.min()).days >= 365
        log["no_yearly"] += int(not yearly)
        m = Prophet(weekly_seasonality=True, yearly_seasonality=6 if yearly else False, daily_seasonality=False, holidays=hol,
                    holidays_prior_scale=1.0, uncertainty_samples=0)
        for c in DEM_REGS:
            m.add_regressor(c)
        m.fit(pd.DataFrame({"ds": h.date.to_numpy(), "y": np.log1p(h.demand_units.to_numpy()), **{c: h[c].to_numpy() for c in DEM_REGS}}), seed=SEED)
        fdf = pd.DataFrame({"ds": f.date.to_numpy(), "payday": f.payday_week.astype(float).to_numpy(), "offer_items": f.items_on_offer_known.astype(float).to_numpy(),
                            "offer_depth": f.discount_known.astype(float).to_numpy(), "offer_ended": f.offer_ended_last_7d.astype(float).to_numpy()})
        pr_fc = np.expm1(m.predict(fdf).yhat.to_numpy())

        key = f[["purpose", "origin_id", "origin", "store_id", "category", "date", "horizon_day", "horizon_week", "actual_demand"]].reset_index(drop=True)
        for model, v in [("ETS", ets_fc), ("Prophet", pr_fc)]:
            out.append(key.assign(model=model, forecast=np.where(open_, np.clip(v, 0, None), 0.0)))
    return out, log


def run_demand() -> dict:
    t0 = time.time()
    asof = pd.read_parquet(FEAT / "demand_asof.parquet")
    asof["date"] = pd.to_datetime(asof.date)
    asof["origin"] = pd.to_datetime(asof.origin)
    daily = pd.read_parquet(MART / "store_category_daily.parquet", columns=["store_id", "category", "date", "demand_units"])
    daily["date"] = pd.to_datetime(daily.date)
    daily = daily[daily.date >= DEMAND_START].merge(daily_inputs(), on=["date", "category"], how="left")
    hol = holidays()

    tasks = []
    for oid, fut in asof.groupby("origin_id", sort=True):
        origin = fut.origin.iloc[0]
        tasks.append((fut[["purpose", "origin_id", "origin"]].iloc[0], daily[daily.date < origin], fut, hol))
    parts, logs = [], []
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as ex:
        for out, log in ex.map(fit_demand_origin, tasks):
            parts.extend(out)
            logs.append(log)

    base = []
    for col, name in [("recent_weekday_forecast", "last 4 same weekdays"), ("naive_forecast", "same day last year x level")]:
        base.append(asof.assign(model=name, forecast=asof[col])[["purpose", "origin_id", "origin", "store_id", "category", "date", "horizon_day", "horizon_week", "actual_demand", "model", "forecast"]])
    fc = pd.concat([*base, *parts], ignore_index=True).sort_values(["origin_id", "model", "store_id", "category", "date"], kind="stable")
    fc["origin"] = fc.origin.dt.date
    fc["date"] = fc.date.dt.date
    fc["forecast"] = fc.forecast.round(3)
    OUT.mkdir(parents=True, exist_ok=True)
    fc.to_parquet(OUT / "demand_forecasts.parquet", index=False, compression="zstd")
    return {"demand_origins": len(tasks), "demand_series_fits": sum(l["series"] for l in logs), "demand_ets_fallbacks": sum(l["ets_fallback"] for l in logs),
            "demand_series_without_yearly_shape": sum(l["no_yearly"] for l in logs), "demand_rows": len(fc), "demand_seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    path = OUT / "fit_log.json"
    log = json.load(open(path)) if path.exists() else {}
    if which in ("all", "revenue"):
        log.update(run_revenue()); print({k: v for k, v in log.items() if k.startswith("revenue")})
    if which in ("all", "demand"):
        log.update(run_demand()); print({k: v for k, v in log.items() if k.startswith("demand")})
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump(dict(sorted(log.items())), open(path, "w"), indent=2)
