# Tamarind Lane: what the forecasts are worth, and what to do first

**To:** CEO, CFO, Head of Supply and store managers · **From:** Analytics · **Data to:** 29 Nov 2026 · **Basis:**
[`notebooks/06_impact.ipynb`](../notebooks/06_impact.ipynb), [`sql/09_impact.sql`](../sql/09_impact.sql),
[`src/impact.py`](../src/impact.py) (15 tie-out checks), the day-4 forecasts in [`data/models/`](../data/models/)

Tamarind Lane is a fictional chain and the data are generated (see the [README](../README.md#method)). Every figure below is printed
by the notebook or by `src/impact.py`; nothing is typed in by hand.

## In one paragraph

The forecast is worth money in the stores, not in the cash plan. If every store orders Prophet's demand forecast with a buffer sized
to serve 97% of customers, it buys **10.1%** more stock than customers want, against **16.4%** with the best simple rule (the mean of
the last four same weekdays) and **21.2%** copying last year. On the holdout, which the buffers never saw, Prophet still served
**97.0%** of demand while the rule slipped to 95.4%. Valued with stated assumptions, that is about **Rs 36 lakh a year** against the
rule (measured interval Rs 26 to 45 lakh) and **Rs 82 lakh** against copying last year, and **99.5%** of it is in milk, bread and
vegetables, where spare stock is thrown away. The revenue forecast gets Finance the weekly timing right (4.9% against 7.3% WAPE on
the holdout), but on 13-week totals it is no better than a copy of last year, so it **does not earn a smaller cash buffer**: the
1-in-10 buffer is Rs 1.02 cr on ETS against Rs 0.83 cr, and 16 quarters cannot tell the two apart. Right now, the old rule would buy
**Rs 75 lakh** more stock at cost for the four weeks after Diwali than Prophet's plan, Rs 47 lakh of it in Snacks & Sweets.

![The levers side by side](../images/06_levers.png)

## The levers

Rs lakh. "Low" and "high" combine the measured interval with the least and most favourable corner of the assumptions.

| # | Lever | Kind | Low | Base | High | What sets the range |
|---|---|---|---:|---:|---:|---|
| 1 | Stores order from Prophet instead of the 4-weekday rule, a year | measured x assumed | 14.9 | **35.9** | 66.2 | write-off share (30% to 70%) more than the measurement (26.4 to 44.5 at base) |
| 2 | Stores order from Prophet instead of copying last year, a year | measured x assumed | 40.5 | **82.2** | 137.5 | same; measured interval 72.0 to 92.5 at base |
| 3 | Cash buffer sized on ETS instead of copying last year, a year | measured x cost of funds | -4.6 | **-1.9** | 4.8 | 16 quarters: the gap in buffer runs from -Rs 58 lakh to +Rs 40 lakh |
| 4 | Extra stock the 4-weekday rule would buy, 30 Nov to 27 Dec 2026 | exposure, at cost | 70.5 | **75.2** | 79.9 | gross margin only; assumes Prophet is right |

Rows 1 and 2 are alternatives (2 includes 1). Row 4 is stock bought, not money lost: most of it is storable and would be carried into
January.

## Recommendations

### 1. Order perishables from the Prophet forecast first (Owner: Head of Supply)

![Fill rate against spare stock](../images/06_tradeoff.png)

- **What the data show.** At every service level from 90% to 99%, Prophet buys the same service with less spare stock: 6.7% against
  11.0% at 95% fill, 10.1% against 16.4% at 97%, 18.4% against 29.3% at 99%. The buffers that make it work are small and stable:
  orders = forecast x 1.04 (Dairy & Eggs) to 1.13 (Personal Care).
- **What it is worth.** Rs 35.9 lakh a year at base assumptions (20% gross margin, half of spare perishables written off): Dairy &
  Eggs Rs 15.7 lakh, Fruits & Vegetables Rs 12.6 lakh, Bakery Rs 7.5 lakh. The five storable categories together add Rs 0.2 lakh,
  because a spare packet of rice costs a few days of capital, not the packet.
- **Why perishables first.** Nearly all the value is there, and the order cycle is daily, which is the cycle the comparison models.
  Storables can follow later for service reasons; in rupees they do not justify the change on their own.
- **Measured in the holdout.** Over the 84 holdout days (Diwali included) Prophet's orders cost Rs 32.6 lakh in lost margin and spare
  stock, against Rs 47.4 lakh for the rule and Rs 61.2 lakh copying last year, and served more customers.

![Where the saving is](../images/06_spare_stock_cost.png)

### 2. Run it as a matched-store pilot that logs waste (Owner: Head of Supply with Analytics)
The write-off share is assumed, and it moves lever 1 from Rs 20 lakh to Rs 53 lakh (at the measured point). Stores do not log waste
today. Put six stores on the new orders and keep six on the rule for eight weeks, pairing stores by size and city, and log what is
thrown away and what runs out. That turns the biggest assumption into a measurement before the chain commits.

### 3. Cut the December orders the rule would place (Owner: store managers, this week)

![The live 28 days](../images/06_live_orders.png)

The last four weeks contained Diwali, and the rule repeats them. Prophet knows the festival is over: Snacks & Sweets 21.6% below the
rule, Beverages 15.0% below. Ordered by the rule with its buffers, the chain would buy Rs 75.2 lakh more stock at cost in four weeks,
Rs 9.8 lakh of it perishable (Dairy & Eggs, Fruits & Vegetables), where it would be written off. Bakery goes the other way: Prophet
orders more, for Christmas. Check the five largest store-level cuts with the store managers before the orders go out.

### 4. Plan cash on ETS's weekly profile, keep the buffer at about 5% of plan (Owner: CFO)

![Quarter errors](../images/06_cash_buffer.png)

- **What the data show.** ETS beats a copy of last year on weeks (4.8% against 5.7% WAPE on the backtest, 4.9% against 7.3% on the
  holdout). On 13-week totals the two are close: 2.9% against 3.1% average miss over 16 quarters, and on the holdout quarter the copy
  was closer (+1.1% against +3.8%).
- **What follows.** The buffer that survives 9 quarters in 10 is 5.3% of plan on ETS (Rs 1.02 cr on Rs 19.40 cr) and 4.1% on the
  copy (Rs 0.83 cr on Rs 20.22 cr). The difference is noise at 16 quarters and worth about -Rs 1.9 lakh a year at a 10% cost of funds.
  Do not count a cash saving from the model.
- **What the model does give Finance.** A plan that is Rs 82.5 lakh lower for the quarter and lower in all 13 weeks, because the
  damped trend has seen growth slow; the copy of last year assumes last year's growth carries on. Plan plus buffer gives a floor of
  Rs 18.38 cr on ETS and Rs 19.39 cr on the copy; both held in the holdout quarter (actual Rs 19.79 cr). Use the ETS floor: it is the
  more cautious of two that the data cannot separate, and it costs about Rs 1.9 lakh a year to hold.

### 5. Flag the Diwali build-up week by hand until a festival model can be chosen (Owner: FP&A)
ETS missed the week holding most of Diwali's build-up by about a quarter in both Diwalis it has seen: -25.3% in the week of 13 Oct
2025 (backtest) and -25.7% in the week of 2 Nov 2026 (holdout, Rs 55.0 lakh short). The copy aligned to last year's Diwali halved the
2025 build-up miss (-12.2%) but overshot the Diwali week itself by 20.4%, so no simple switch fixes both. With one Diwali in the
backtest, a festival-adjusted model cannot be chosen honestly yet; until there are two, the plan should carry a review note on that
week with these two misses beside it. The demand forecast already handles festivals (bias -0.4% in the fortnight before them).

## Assumptions

| Assumption | Low | Base | High | Used for |
|---|---:|---:|---:|---|
| Gross margin, share of selling price | 15% | 20% | 25% | unit cost of spare stock; lost margin on customers not served |
| Share of spare perishable units written off | 30% | 50% | 70% | perishable spare stock (the rest sells next day or at a markdown that recovers cost) |
| Yearly carrying cost of storable stock | 15% | 20% | 25% | storable spare stock, per day held |
| Cost of funds | 8% | 10% | 12% | Finance's cash buffer |
| Fill-rate target | 95% | 97% | 99% | buffer size; the saving is Rs 23.5 / 35.9 / 70.8 lakh at these targets |

Prices are measured: each category's net sales over units sold for 1 Dec 2025 to 29 Nov 2026 (Rs 64 a unit for Beverages to Rs 203 for
Snacks & Sweets), and the year's net sales tie to the company mart (Rs 75.12 cr).

## Limits
- **Each store-category-day is treated on its own.** Real ordering has lead times, pack sizes and shelf space, and storable stock
  carries over. The spare-stock ratio compares methods fairly; it is not a stock plan.
- **Lost sales are valued at margin only.** A customer who finds no milk may take the whole basket elsewhere. That would make the
  holdout service gains worth more.
- **The buffers were sized on the backtest**, so backtest fill rates are exactly 97% by construction. The holdout is the fair test,
  and it held for Prophet (97.0%).
- **The data are synthetic.** The method carries over; the rupees describe a fictional chain.
- **One Diwali in the backtest.** Every festival conclusion rests on it and on a holdout that has already been seen.

## Next steps
1. This week: store managers review the December cuts in Snacks & Sweets and Beverages (recommendation 3).
2. January: six-store pilot of Prophet orders for perishables, with waste and stock-out logging (recommendation 2).
3. March: rescore the pilot; if the write-off share is near the base case, roll out to all 12 stores' perishables.
4. After Diwali 2027: with two Diwalis in the backtest, test a festival-adjusted revenue model on the backtest alone.
