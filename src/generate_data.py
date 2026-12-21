"""Seeded generator: the raw extracts a forecasting team would receive from Tamarind Lane, a FICTIONAL grocery chain.

12 stores in Hyderabad, Bengaluru and Vijayawada, 64 items in 8 categories, daily sales from Mon 3 Apr 2023 to
Sun 29 Nov 2026 (191 full weeks), plus the calendars that are already known for the 13 weeks after that.

What makes it a forecasting problem rather than a curve:
  * demand and sales are different things. Each store-item has a finite stock every morning; when demand exceeds it the
    till records the stock, not the demand, and the stock-out log records the hour the shelf went empty;
  * festivals move (Diwali: 12 Nov 2023, 31 Oct 2024, 20 Oct 2025, 8 Nov 2026);
  * promotions are planned ahead, cancelled, and typed in badly;
  * stores open, one closes for refurbishment, one gets a competitor next door;
  * the POS feed has its own problems (docs/data_dictionary.md lists them).

Writes data/raw/*.csv and the answer key data/truth/ (never read by clean.py).
Run:  python src/generate_data.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 2026
ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
RAW, TRUTH = DATA / "raw", DATA / "truth"
START, END, FUTURE_END = pd.Timestamp("2023-04-03"), pd.Timestamp("2026-11-29"), pd.Timestamp("2027-02-28")
STOCKOUT_LOG_START = pd.Timestamp("2023-07-01")       # the shelf-availability system did not exist before this
HOURS = np.arange(8, 22)                              # shops trade 08:00-22:00

# store, city, format, sqft, opened, size factor
STORES = [("S01", "Banjara Hills", "Hyderabad", "Large", 9200, "2016-08-12", 1.55), ("S02", "Kukatpally", "Hyderabad", "Large", 8800, "2017-03-04", 1.45),
          ("S03", "Himayatnagar", "Hyderabad", "Medium", 5200, "2018-01-19", 1.00), ("S04", "Gachibowli", "Hyderabad", "Large", 9600, "2018-11-02", 1.60),
          ("S05", "Dilsukhnagar", "Hyderabad", "Medium", 5600, "2019-06-21", 1.05), ("S06", "Jayanagar", "Bengaluru", "Medium", 6100, "2019-10-11", 1.15),
          ("S07", "Benz Circle", "Vijayawada", "Medium", 4900, "2020-12-05", 0.90), ("S08", "Whitefield", "Bengaluru", "Large", 8400, "2021-09-17", 1.40),
          ("S09", "Kompally", "Hyderabad", "Medium", 5400, "2023-10-06", 0.95), ("S10", "Patamata", "Vijayawada", "Small", 3100, "2024-08-16", 0.60),
          ("S11", "HSR Layout", "Bengaluru", "Medium", 5800, "2025-06-20", 1.10), ("S12", "Miyapur", "Hyderabad", "Small", 3300, "2026-04-10", 0.65)]

# category: weekday shape Mon..Sun, summer lift, winter lift, first-week-of-month lift, elasticity, NB size, base units
CATS = {
    "Fruits & Vegetables": dict(dow=[.92, .90, .98, .92, .96, 1.12, 1.20], summer=.06, winter=.05, pay=.02, elast=1.3, k=30, base=26),
    "Dairy & Eggs":        dict(dow=[1.0, .97, .97, .96, .98, 1.05, 1.07], summer=.10, winter=-.02, pay=.01, elast=0.9, k=45, base=34),
    "Bakery":              dict(dow=[.94, .92, .94, .95, 1.02, 1.13, 1.10], summer=-.05, winter=.08, pay=.02, elast=1.2, k=25, base=15),
    "Staples":             dict(dow=[.88, .85, .87, .90, .98, 1.22, 1.30], summer=-.02, winter=.02, pay=.28, elast=1.6, k=20, base=11),
    "Snacks & Sweets":     dict(dow=[.88, .87, .90, .94, 1.05, 1.20, 1.16], summer=-.03, winter=.05, pay=.06, elast=1.9, k=20, base=17),
    "Beverages":           dict(dow=[.90, .90, .92, .95, 1.03, 1.16, 1.14], summer=.48, winter=-.14, pay=.03, elast=2.1, k=20, base=18),
    "Personal Care":       dict(dow=[.90, .88, .90, .93, .98, 1.20, 1.21], summer=.03, winter=.06, pay=.20, elast=1.7, k=18, base=6),
    "Home Care":           dict(dow=[.90, .87, .89, .92, .97, 1.20, 1.25], summer=.0, winter=.0, pay=.24, elast=1.8, k=18, base=6)}
ITEMS = {
    "Fruits & Vegetables": [("Tomato 1 kg", 34), ("Onion 1 kg", 36), ("Potato 1 kg", 30), ("Banana 1 kg", 52), ("Apple 1 kg", 168), ("Spinach 1 kg", 60), ("Mango 1 kg", 118), ("Carrot 1 kg", 54)],
    "Dairy & Eggs": [("Milk 1 L", 62), ("Curd 500 g", 38), ("Paneer 200 g", 88), ("Butter 100 g", 56), ("Eggs 6", 46), ("Cheese slices", 132), ("Ghee 500 ml", 318), ("Buttermilk 200 ml", 14)],
    "Bakery": [("White bread", 42), ("Brown bread", 52), ("Buns 4", 34), ("Rusk 300 g", 58), ("Plum cake", 145), ("Cookies 200 g", 92), ("Puff 2", 40), ("Croissant 2", 86)],
    "Staples": [("Sona masoori rice 5 kg", 348), ("Wheat flour 5 kg", 248), ("Toor dal 1 kg", 158), ("Sunflower oil 1 L", 142), ("Sugar 1 kg", 46), ("Salt 1 kg", 22), ("Tea 250 g", 128), ("Jaggery 500 g", 48)],
    "Snacks & Sweets": [("Potato chips", 28), ("Namkeen mix 400 g", 96), ("Murukku 200 g", 64), ("Kaju katli 250 g", 262), ("Gulab jamun tin", 188), ("Biscuits pack", 32), ("Chocolate bar", 74), ("Dry-fruit box", 445)],
    "Beverages": [("Cola 750 ml", 38), ("Mango drink 1 L", 72), ("Lime soda 750 ml", 36), ("Mixed juice 1 L", 108), ("Water 1 L", 18), ("Coconut water", 46), ("Energy drink", 94), ("Iced tea", 58)],
    "Personal Care": [("Bath soap 3", 112), ("Shampoo 340 ml", 224), ("Toothpaste 200 g", 118), ("Face wash", 156), ("Hair oil 300 ml", 142), ("Hand wash refill", 86), ("Deodorant", 188), ("Sanitary pads", 126)],
    "Home Care": [("Detergent 1 kg", 128), ("Dishwash gel", 104), ("Floor cleaner 1 L", 168), ("Toilet cleaner", 92), ("Garbage bags", 78), ("Kitchen towel", 98), ("Mosquito refill", 82), ("Agarbatti pack", 48)]}
CODE = {"Fruits & Vegetables": "FV", "Dairy & Eggs": "DE", "Bakery": "BK", "Staples": "ST", "Snacks & Sweets": "SN", "Beverages": "BV", "Personal Care": "PC", "Home Care": "HC"}
PERISHABLE = {"Fruits & Vegetables", "Dairy & Eggs", "Bakery"}
# pack relaunches: same item, new code from this date
RELAUNCH = {("Snacks & Sweets", 1): "2024-09-02", ("Beverages", 1): "2025-02-10", ("Home Care", 0): "2026-01-19"}

FESTIVALS = {
    "Diwali": ["2023-11-12", "2024-10-31", "2025-10-20", "2026-11-08"], "Dussehra": ["2023-10-24", "2024-10-12", "2025-10-02", "2026-10-20"],
    "Ganesh Chaturthi": ["2023-09-18", "2024-09-07", "2025-08-27", "2026-09-14"], "Sankranti": ["2024-01-15", "2025-01-14", "2026-01-14", "2027-01-15"],
    "Ugadi": ["2024-04-09", "2025-03-30", "2026-03-19"], "Eid al-Fitr": ["2023-04-22", "2024-04-11", "2025-03-31", "2026-03-21"],
    "Christmas": ["2023-12-25", "2024-12-25", "2025-12-25", "2026-12-25"], "New Year": ["2024-01-01", "2025-01-01", "2026-01-01", "2027-01-01"]}
# peak lift by category (order of CATS) and build-up in days
FEST_FX = {"Diwali": ([.25, .35, .20, .45, 1.45, .30, .20, .55], 10), "Dussehra": ([.22, .20, .08, .28, .45, .15, .08, .18], 5),
           "Ganesh Chaturthi": ([.30, .22, .02, .22, .35, .05, .02, .15], 4), "Sankranti": ([.28, .30, .05, .48, .40, .05, .05, .15], 6),
           "Ugadi": ([.34, .20, .04, .28, .22, .06, .04, .15], 3), "Eid al-Fitr": ([.25, .40, .18, .26, .36, .22, .10, .06], 6),
           "Christmas": ([.05, .10, .95, .04, .30, .18, .04, .04], 5), "New Year": ([.03, .10, .55, .02, .30, .42, .02, .02], 3)}


def ar1(rng, shape, phi, sd):
    e = rng.normal(0, sd * np.sqrt(1 - phi ** 2), shape)
    out = np.empty(shape)
    out[..., 0] = rng.normal(0, sd, shape[:-1])
    for t in range(1, shape[-1]):
        out[..., t] = phi * out[..., t - 1] + e[..., t]
    return out


def hourly_cdf():
    w = np.array([5, 6.5, 6.5, 6, 5.5, 4.5, 4, 4.5, 6, 9, 12.5, 13, 10.5, 6.5])
    we = np.array([3.5, 6, 8.5, 9.5, 9, 6.5, 4.5, 5, 7, 9.5, 11, 10, 7, 3])
    return {"weekday": w / w.sum(), "weekend": we / we.sum()}


def main() -> None:
    rng = np.random.default_rng(SEED)
    RAW.mkdir(parents=True, exist_ok=True); TRUTH.mkdir(parents=True, exist_ok=True)
    days = pd.date_range(START, END); T = len(days)
    fdays = pd.date_range(START, FUTURE_END)
    cats = list(CATS); S = len(STORES)
    items = [(c, i, n, p) for c in cats for i, (n, p) in enumerate(ITEMS[c])]; N = len(items)
    ci = np.array([cats.index(c) for c, *_ in items])
    t = np.arange(T); dow = days.dayofweek.values; dom = days.day.values; doy = days.dayofyear.values

    # ---------------------------------------------------------------- stores and closures
    opened = np.array([[d >= pd.Timestamp(s[5]) for d in days] for s in STORES])
    closures = [(s[0], y, y, "Annual stock-take") for y in ["2024-04-01", "2025-04-01", "2026-04-01"] for s in STORES if pd.Timestamp(s[5]) < pd.Timestamp(y)]
    closures += [("S04", "2025-02-10", "2025-03-23", "Refurbishment"), ("S07", "2024-09-01", "2024-09-04", "Flooding"), ("S10", "2024-09-01", "2024-09-03", "Flooding"),
                 ("S02", "2025-08-28", "2025-08-28", "Power failure"), ("S06", "2024-02-20", "2024-02-20", "Civic strike"), ("S08", "2024-02-20", "2024-02-20", "Civic strike")]
    is_open = opened.copy()
    for s, a, b, _ in closures:
        j = int(s[1:]) - 1
        is_open[j, (days >= a) & (days <= b)] = False

    # ---------------------------------------------------------------- demand components
    trend = np.exp(.055 * t / 365.25 - .035 * np.clip(t - np.searchsorted(days, pd.Timestamp("2025-07-01")), 0, None) / 365.25)
    ramp = np.ones((S, T))
    for j, s in enumerate(STORES):
        age = (days - pd.Timestamp(s[5])).days.values
        if age[0] < 0:
            ramp[j] = 1 - .45 * np.exp(-np.clip(age, 0, None) / 70)
    comp = np.ones((S, T)); comp[5, days >= "2025-09-01"] = .82                                # competitor opens beside S06
    refurb = np.ones((S, T)); refurb[3, days >= "2025-03-24"] = 1.09                           # S04 trades better after refit
    summer, winter = np.exp(-.5 * ((doy - 122) / 32.) ** 2), np.exp(-.5 * (np.minimum(np.abs(doy - 365), doy) / 30.) ** 2)
    cat_day = np.empty((len(cats), T))
    for a, c in enumerate(cats):
        p = CATS[c]
        cat_day[a] = np.array(p["dow"])[dow] / np.mean(p["dow"]) * (1 + p["summer"] * summer + p["winter"] * winter) * (1 + p["pay"] * np.where(dom <= 7, 1, np.where(dom <= 10, .4, 0)))
        lift = np.zeros(T)
        for f, ds in FESTIVALS.items():
            fx, lead = FEST_FX[f]
            for d in ds:
                k = (days - pd.Timestamp(d)).days.values
                lift += np.where((k <= 0) & (k >= -lead), fx[a] * np.exp(np.minimum(k, 0) / (lead / 2.2)), 0) - np.where((k > 0) & (k <= 5), fx[a] * .14, 0)
        cat_day[a] *= 1 + lift
    cat_day *= np.exp(ar1(rng, (len(cats), T), .85, .04))
    store_day = np.array([s[6] for s in STORES])[:, None] * trend * ramp * comp * refurb * np.exp(ar1(rng, (S, T), .6, .05))
    mix = np.exp(rng.normal(0, .22, (S, N))) * np.exp(rng.normal(0, .38, N))
    mango = np.where((np.array([n for _, _, n, _ in items]) == "Mango 1 kg")[:, None], .12 + 2.6 * np.exp(-.5 * ((doy - 140) / 26.) ** 2), 1.0)

    # ---------------------------------------------------------------- prices (net of GST) and promotions
    price, prows = np.empty((N, T)), []
    fut_price = []
    for n, (c, i, name, p0) in enumerate(items):
        cur, seg = float(p0), np.full(T, float(p0)); prows.append((n, START, cur))
        for y in (2023, 2024, 2025, 2026):
            d = pd.Timestamp(f"{y}-04-01") + pd.Timedelta(days=int(rng.integers(20, 330)))
            if d <= END and rng.random() < .85:
                cur = round(cur * (1 + rng.uniform(.015, .075)), 1 if cur < 50 else 0); seg[days >= d] = cur; prows.append((n, d, cur))
        price[n] = seg
    disc_f = np.zeros((N, len(fdays))); prom = []; pid = 1000
    for a, c in enumerate(cats):
        d = START + pd.Timedelta(days=int(rng.integers(3, 25)))
        while d < FUTURE_END - pd.Timedelta(days=12):
            d += pd.Timedelta(days=(3 - d.dayofweek) % 7)                                       # offers start on a Thursday
            length, depth = int(rng.choice([4, 7, 11], p=[.4, .4, .2])), int(rng.choice([10, 15, 20, 25], p=[.3, .3, .25, .15]))
            chosen = np.where(ci == a)[0][rng.permutation(8)[:int(rng.integers(2, 5))]]
            pid += 1; status = "CANCELLED" if rng.random() < .08 else ("RAN" if d + pd.Timedelta(days=length - 1) <= END else "PLANNED")
            created = d - pd.Timedelta(days=int(rng.integers(30, 60)))                          # offers are agreed 30-59 days ahead
            for n in sorted(chosen):
                e = d + pd.Timedelta(days=length - 1)
                prom.append([f"P{pid}", n, d, e, depth, status, created])
                if status != "CANCELLED":
                    disc_f[n, (fdays >= d) & (fdays <= e)] = depth / 100
            d += pd.Timedelta(days=length + int(rng.integers(14, 42)))
    disc = disc_f[:, :T]
    el = np.array([CATS[c]["elast"] for c, *_ in items])[:, None]
    promo_fx = (1 - disc) ** (-el) * np.where(disc > 0, 1.06, 1.0)
    ended = np.zeros_like(disc)
    for k in range(1, 8):
        ended[:, k:] = np.maximum(ended[:, k:], disc[:, :-k])
    storable = np.array([c not in PERISHABLE for c, *_ in items])[:, None]
    promo_fx *= np.where((disc == 0) & (ended > 0) & storable, .91, 1.0)                        # pantry-loading dip
    # real price: list price relative to a 4.5% a year drift
    rel = price / price[:, :1] / (1.045 ** (t / 365.25))
    base = np.array([CATS[c]["base"] for c, *_ in items])[:, None]
    organic = (base * mango * cat_day[ci] * rel ** (-.5 * el))
    lam = store_day[:, None, :] * mix[:, :, None] * organic[None] * promo_fx[None] * is_open[:, None, :]
    k = np.array([CATS[c]["k"] for c, *_ in items])[None, :, None]
    demand = np.where(lam > 0, rng.negative_binomial(k, k / (k + np.maximum(lam, 1e-9))), 0).astype(int)

    # ---------------------------------------------------------------- stock: planners under-call promotions and festivals
    calm = cat_day[ci] / (1 + np.maximum(0, cat_day[ci] / np.median(cat_day[ci], axis=1, keepdims=True) - 1.25) * .5)
    plan = lam * (calm / cat_day[ci])[None] * (1 + .55 * (promo_fx - 1))[None] / promo_fx[None]
    cover = np.exp(rng.normal(np.log(1.72), .25, lam.shape))
    stock = np.maximum(np.ceil(plan * cover + 1), 0).astype(int)
    dead = np.zeros(lam.shape, bool)                                                            # nothing delivered: empty from opening
    for _ in range(620):
        j, n, a = rng.integers(S), rng.integers(N), rng.integers(T - 10); dead[j, n, a:a + int(rng.integers(1, 7))] = True
    bev = np.where(ci == cats.index("Beverages"))[0][:3]                                       # supplier strike, May 2025
    for j in range(S):
        a = int(np.searchsorted(days, pd.Timestamp("2025-05-06"))) + int(rng.integers(0, 3)); dead[np.ix_([j], bev, range(a, a + 11))] = True
    dead &= is_open[:, None, :]
    stock[dead] = 0
    sold = np.minimum(demand, stock)
    short = (demand > stock)
    prof = hourly_cdf()
    logs = []
    js, ns, ts = np.where((short | dead))
    frac = np.where(demand[js, ns, ts] > 0, stock[js, ns, ts] / np.maximum(demand[js, ns, ts], 1), 0)
    q = np.clip(frac + rng.normal(0, .02, len(frac)), 0, .995); q[stock[js, ns, ts] == 0] = 0
    we = dow[ts] >= 5
    out_min = np.empty(len(q))
    for flag, key in ((False, "weekday"), (True, "weekend")):
        cdf = np.concatenate([[0], np.cumsum(prof[key])]); m = we == flag
        out_min[m] = np.interp(q[m], cdf, np.arange(15) * 60)
    out_min = np.round(out_min).astype(int)

    # ---------------------------------------------------------------- one-off trade orders (caterers), on top of retail demand
    b2b = []; b2b_units = np.zeros(lam.shape, int)
    st = np.where(np.isin(ci, [cats.index("Staples"), cats.index("Beverages"), cats.index("Snacks & Sweets")]))[0]
    while len(b2b) < 34:
        j, n, a = int(rng.integers(8)), int(rng.choice(st)), int(rng.integers(20, T - 5))
        if is_open[j, a] and b2b_units[j, n, a] == 0 and not dead[j, n, a] and not short[j, n, a]:
            u = int(rng.integers(12, 40) * 10); b2b_units[j, n, a] = u; b2b.append((j, n, a, u))
    tot = sold + b2b_units
    net = np.round(tot * price[None] * (1 - disc[None]), 2)

    # ---------------------------------------------------------------- codes
    code_old = [f"{CODE[c]}{i + 1:03d}" for c, i, *_ in items]
    code_new = [f"{CODE[c]}{i + 101:03d}" if (c, i) in RELAUNCH else None for c, i, *_ in items]
    relaunch = [pd.Timestamp(RELAUNCH[(c, i)]) if (c, i) in RELAUNCH else None for c, i, *_ in items]
    code_at = np.array([[code_new[n] if relaunch[n] is not None and d >= relaunch[n] else code_old[n] for d in days] for n in range(N)], dtype=object)

    # ---------------------------------------------------------------- answer key
    j, n, a = np.where(np.broadcast_to(is_open[:, None, :], lam.shape))
    pd.DataFrame({"store_id": np.array([s[0] for s in STORES])[j], "item_id": np.array(code_old)[n], "date": days[a], "expected_demand": lam[j, n, a].round(4),
                  "demand": demand[j, n, a], "retail_sold": sold[j, n, a], "b2b_units": b2b_units[j, n, a], "net_sales": net[j, n, a]}).to_parquet(TRUTH / "store_item_day.parquet", index=False)

    # ---------------------------------------------------------------- finance: till Z-report per store-day (the control total)
    zz = net.sum(axis=1); jz, az = np.where(is_open)
    pd.DataFrame({"store_id": np.array([s[0] for s in STORES])[jz], "business_date": days[az].strftime("%Y-%m-%d"), "z_net_sales": zz[jz, az].round(2)}).to_csv(RAW / "till_z_report.csv", index=False)

    # ---------------------------------------------------------------- POS feed with its problems
    j, n, a = np.where(tot > 0)
    pos = pd.DataFrame({"j": j, "n": n, "a": a, "sku": code_at[n, a], "units": tot[j, n, a], "net_sales": net[j, n, a]})
    dates = days.values
    lost = set()                                                                               # whole uploads that never arrived
    for jj, d0, ln in [(4, "2024-03-11", 9), (0, "2024-11-18", 2), (7, "2025-07-03", 4), (2, "2026-02-09", 5), (10, "2026-06-22", 3)]:
        a0 = int(np.searchsorted(days, pd.Timestamp(d0))); lost |= {(jj, x) for x in range(a0, a0 + ln)}
    keyj = pos.j.values * 10000 + pos.a.values
    pos = pos[~np.isin(keyj, [x * 10000 + y for x, y in lost])]
    cut = {}                                                                                   # truncated files: rows after some code are missing
    while len(cut) < 26:
        jj, x = int(rng.integers(S)), int(rng.integers(30, T - 30))
        if is_open[jj, x] and (jj, x) not in lost:
            cut[(jj, x)] = rng.choice(["DE", "FV", "HC", "PC"])
    kk = pd.Series(list(zip(pos.j, pos.a))).map(cut).values
    has = pd.notna(kk); drop = np.zeros(len(pos), bool); drop[has] = pos.sku.values[has].astype(str) >= kk[has].astype(str)
    pos = pos[~drop].reset_index(drop=True)
    pos["loaded_at"] = pd.to_datetime(dates[pos.a]) + pd.Timedelta(hours=26) + pd.to_timedelta(rng.integers(0, 3000, len(pos)), unit="s")
    m = rng.random(len(pos)) < .006                                                            # first version was wrong; corrected next day
    first = pos[m].copy(); add = rng.integers(1, 4, m.sum()); first["net_sales"] = (first.net_sales / first.units * (first.units + add)).round(2); first["units"] += add
    pos.loc[m, "loaded_at"] += pd.Timedelta(days=1)
    pairs = pos[["j", "a"]].drop_duplicates().reset_index(drop=True); re = pairs.iloc[rng.choice(len(pairs), 41, replace=False)]   # whole store-days loaded twice
    dup = pos.merge(re, on=["j", "a"]); dup["loaded_at"] += pd.Timedelta(hours=9)
    pos = pd.concat([first, pos, dup], ignore_index=True)
    fv = pos.sku.astype(str).str.startswith("FV").values; dd = pd.to_datetime(dates[pos.a])
    g = fv & (pos.j == 8) & (dd >= "2025-08-01") & (dd <= "2025-08-31"); pos["units"] = pos.units.astype(float); pos.loc[g, "units"] *= 1000        # grams, not kg
    p = (pos.j == 1) & (dd >= "2025-02-05") & (dd <= "2025-03-03"); pos.loc[p, "net_sales"] = (pos.net_sales[p] * 100).round(0)                       # paise, not rupees
    sid = np.array([s[0] for s in STORES])[pos.j]
    pos["store_code"] = sid
    old = pos.j.isin([2, 6]) & (dd < "2024-07-01")                                             # two stores on an older POS until mid-2024
    pos["business_date"] = np.where(old, dd.strftime("%d/%m/%Y"), dd.strftime("%Y-%m-%d"))
    pos.loc[old, "store_code"] = [f"STR-{x[1:]}" for x in sid[old]]
    r = rng.random(len(pos)); pos.loc[(r < .004) & ~old, "store_code"] = pos.store_code.str.lower()
    r = rng.random(len(pos)); pos.loc[r < .005, "sku"] = pos.sku.str.lower() + " "
    tst = pairs.iloc[rng.choice(len(pairs), 88, replace=False)]
    test = pd.DataFrame({"store_code": [STORES[x][0] for x in tst.j], "sku": rng.choice(["TEST001", "ZZ-DUMMY"], 88), "business_date": days[tst.a].strftime("%Y-%m-%d"), "units": 1.0, "net_sales": 1.0,
                         "loaded_at": days[tst.a] + pd.Timedelta(hours=26)})
    pos = pd.concat([pos, test], ignore_index=True).sort_values(["loaded_at", "store_code", "sku"], kind="stable")
    pos["loaded_at"] = pos.loaded_at.dt.strftime("%Y-%m-%d %H:%M:%S"); pos["units"] = pos.units.astype(int)
    pos[["store_code", "sku", "business_date", "units", "net_sales", "loaded_at"]].to_csv(RAW / "pos_daily_sales.csv", index=False)

    # ---------------------------------------------------------------- stock-out log
    keep = days[ts] >= STOCKOUT_LOG_START
    so = pd.DataFrame({"store_id": np.array([s[0] for s in STORES])[js], "sku": code_at[ns, ts], "d": days[ts], "o": out_min})[keep].copy()
    so["empty_from"] = (so.d + pd.Timedelta(hours=8) + pd.to_timedelta(so.o, unit="min")).dt.strftime("%Y-%m-%d %H:%M")
    so["refilled_at"] = (so.d + pd.Timedelta(hours=31, minutes=30)).dt.strftime("%Y-%m-%d %H:%M")
    so = so[["store_id", "sku", "empty_from", "refilled_at"]]
    so.loc[rng.random(len(so)) < .03, "refilled_at"] = ""                                      # never closed in the app
    so = pd.concat([so, so.sample(frac=.012, random_state=SEED)]).sort_values(["empty_from", "store_id", "sku"], kind="stable"); so.to_csv(RAW / "stockout_log.csv", index=False)

    # ---------------------------------------------------------------- hourly bills (one year of till receipts), reference tables, calendars
    hr = [(s[0], key, int(h), int(b)) for s in STORES[:11] for key in prof for h, b in zip(HOURS, rng.multinomial(int(s[6] * (90000 if key == "weekday" else 52000)), prof[key]))]
    pd.DataFrame(hr, columns=["store_id", "day_type", "hour", "bills"]).to_csv(RAW / "hourly_bills.csv", index=False)
    pd.DataFrame([(s[0], s[1], s[2], s[3], s[4], s[5]) for s in STORES], columns=["store_id", "store_name", "city", "format", "sqft", "open_date"]).to_csv(RAW / "stores.csv", index=False)
    pd.DataFrame(closures, columns=["store_id", "closed_from", "closed_to", "reason"]).to_csv(RAW / "store_closures.csv", index=False)
    pr = []
    for nn, (c, i, name, p0) in enumerate(items):
        pr.append((code_old[nn], name, c if rng.random() > .12 else c.replace("&", "and").upper(), int(c in PERISHABLE), "", str(relaunch[nn].date()) if relaunch[nn] is not None else ""))
        if code_new[nn]:
            pr.append((code_new[nn], name + " (new pack)", c, int(c in PERISHABLE), code_old[nn], ""))
    pd.DataFrame(pr, columns=["sku", "item_name", "category", "perishable", "replaces_sku", "discontinued_on"]).to_csv(RAW / "products.csv", index=False)
    pl = []
    for nn, d, v in prows:
        pl.append((code_at[nn, (d - START).days], str(d.date()), v))
        if relaunch[nn] is not None and d <= relaunch[nn]:
            last = [x for x in prows if x[0] == nn and x[1] <= relaunch[nn]][-1]
            if last[1] == d:
                pl.append((code_new[nn], str(relaunch[nn].date()), v))
    pd.DataFrame(pl, columns=["sku", "effective_from", "net_price"]).drop_duplicates(["sku", "effective_from"], keep="last").sort_values(["sku", "effective_from"]).to_csv(RAW / "price_list.csv", index=False)
    rows = []
    for pidx, nn, d, e, depth, status, created in prom:
        if created > END:                                                                      # not agreed yet on the day the data was cut
            continue
        code = code_new[nn] if relaunch[nn] is not None and d >= relaunch[nn] else code_old[nn]
        x, y, v = d, e, str(depth)
        u = rng.random()
        if u < .03: x, y = e, d                                                                # dates typed the wrong way round
        elif u < .09: v = str(depth / 100)                                                     # 0.2 instead of 20
        rows.append((pidx, code, str(x.date()), str(y.date()), v, status, str(created.date())))
        if rng.random() < .02: rows.append(rows[-1])
    pd.DataFrame(rows, columns=["promo_id", "sku", "start_date", "end_date", "discount_pct", "status", "created_on"]).to_csv(RAW / "promotions.csv", index=False)
    fe = [(f, d, "CONFIRMED") for f, ds in FESTIVALS.items() for d in ds] + [("Eid al-Fitr", "2024-04-10", "TENTATIVE"), ("Eid al-Fitr", "2026-03-20", "TENTATIVE"), ("Dussehra", "2026-10-21", "TENTATIVE")]
    pd.DataFrame(sorted(fe, key=lambda z: z[1]), columns=["festival", "festival_date", "status"]).to_csv(RAW / "festivals.csv", index=False)
    pd.DataFrame([(f"INV{7001 + i}", STORES[j][0], code_at[n, a], str(days[a].date()), u) for i, (j, n, a, u) in enumerate(sorted(b2b, key=lambda z: z[2]))],
                 columns=["invoice_no", "store_id", "sku", "invoice_date", "units"]).to_csv(RAW / "trade_orders.csv", index=False)
    json.dump({"seed": SEED, "true_demand_units": int(demand.sum()), "true_retail_units_sold": int(sold.sum()), "net_sales": round(float(net.sum()), 2),
               "lost_uploads": len(lost), "truncated_files": len(cut), "stockout_store_item_days": int((short | dead).sum()),
               "elasticity": {c: CATS[c]["elast"] for c in cats}}, open(TRUTH / "summary.json", "w"), indent=1)
    print(f"POS rows {len(pos):,} | net sales Rs {net.sum() / 1e7:,.2f} cr | demand {demand.sum():,} sold {sold.sum():,} ({1 - sold.sum() / demand.sum():.2%} lost)"
          f" | stock-out store-item-days {(short | dead).sum() / np.broadcast_to(is_open[:, None, :], lam.shape).sum():.2%}")


if __name__ == "__main__":
    main()
