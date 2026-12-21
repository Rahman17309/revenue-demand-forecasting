# Learning log: Revenue and Demand Forecasting

What I built each day, the concepts behind it, and the interview questions it prepares me for.

## Day 1 (Mon 21 Dec 2026): problem, data, cleaning and forecast design

### What I did
- Split "forecast the business" into two forecasts, because finance (company revenue, 13 weeks) and supply (store-category units,
  28 days) make different decisions and pay for different mistakes.
- Built a seeded generator for a 12-store grocery chain: 855,030 POS rows, a till control total, a stock-out log, offers, closures and
  festivals, plus an answer key for true demand.
- Wrote the cleaning pipeline: 24 logged rules, 12 checks, all 13,363 store-days tied to the till.
- Repaired demand hidden by empty shelves and scored the repair against the answer key.
- Wrote the backtest rules before fitting anything.

### Key concepts
- **Censored demand.** Sales = min(demand, stock). On a sold-out day you only know demand was at least what you sold. Training on sales
  creates a loop: forecast low, order low, sell out, record low sales, forecast low again.
- **Unconstraining by hour.** If 60 units sold before the shelf emptied, and shops normally do 75% of the day's trade by that hour,
  demand was about 60 / 0.75 = 80. When the shelf empties very early the divisor is tiny and the result is noisy, so below 30% I use
  the same weekday over the previous 8 weeks.
- **The easy fix is biased.** Dropping sold-out days looks safe, but shelves empty on busy days, so dropping them removes the busiest
  days from training.
- **Missing is not zero.** Closed, empty shelf, lost file and no buyers all look the same in a feed that only records sales. A full
  store x item x day spine is what makes them visible.
- **Control totals find missing data.** The POS cannot tell you a file is missing. The till report can.
- **Ratio tests find unit errors.** Price per unit divided by list price should be near 1. A value near 100 is paise; near 0.001 is
  grams. The rule needs no store or date list, so it catches the next case too.
- **Moving festivals.** Diwali moved from 20 Oct (2025) to 8 Nov (2026). Any method that repeats the calendar puts the peak in the wrong
  week, so festivals must be inputs based on days to the festival.
- **Leakage in inputs, not only in targets.** Offers are agreed 30 to 59 days ahead. A backtest that uses the final offer calendar 13
  weeks out knows things no planner knew. Each offer carries a `known_from` date for this reason.

### Interview Q&A

**Q: What is the first thing you check before building a demand forecast?**
A: Whether the target is demand at all. Sales are capped by stock. Here sales understated true demand by 1.3% overall, but by 2.6% in the
week before Diwali, which is when under-ordering costs most. An average can look harmless while the error sits in the worst week.

**Q: How do you estimate demand on a day the item sold out?**
A: I find what time it sold out and what share of a normal day's trade is done by then, and divide. If it sold out too early for that to
be stable, I use recent same-weekday history. On the days repaired by the hour, sales were 15.0% below true demand and the repaired
figure was within 0.1% in total. That is on synthetic data whose hourly pattern matches my assumption, so I would expect worse live and
would check it on days with no stock-out by hiding the afternoon and predicting it.

**Q: Why not use a plain train/test split?**
A: One split tests one season. If the test weeks hold Diwali, the result says little about March. A rolling origin repeats the forecast
from many dates, so I get an average error, its spread, and how error grows with horizon. A random split is worse: it trains on the
future.

**Q: Why WAPE and not MAPE?**
A: MAPE divides by each actual, so near-zero days explode it, and it favours forecasts that are too low. WAPE divides total error by
total actual, so it reads as "units wrong per 100 sold". I report bias next to it, because WAPE does not show direction.

**Q: Why start with a seasonal naive?**
A: It is free, everyone understands it, and many complex models fail to beat it. If Prophet only wins by less than the difference between
backtest windows, I cannot justify maintaining it.

**Q: What is data leakage in a forecast with promotions?**
A: Using a promotion before it was agreed. For a 13-week forecast, today's plan has no offers yet for 5 of the 13 weeks. So
the backtest may use only the offers known on each forecast date.

**Q: Why synthetic data?**
A: To test the stock-out repair I need the true demand behind an empty shelf, which no shop records. The cost is that the size of
effects comes from my assumptions, so I claim the method works, not that the rupee figures describe a real company.
