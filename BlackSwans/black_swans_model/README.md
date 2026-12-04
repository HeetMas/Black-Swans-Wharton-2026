# Black Swans — model behind our Wharton Final Report

Team **Black Swans**, 2026–2027 Wharton Global High School Investment Competition.
Client case: Laura Gao's Creative Residency.

This repository holds the code and saved results behind every figure in our Final Report
(`docs/Black_Swans_Final_Report.pdf`): the stock screener and its backtest, the Treasury
reserve ladder, and the Monte Carlo simulation of Laura's portfolio.

## Quick start

```bash
pip install -r requirements.txt
cd simulation
python reserve_ladder.py      # Table 5: reserve ladder and its $408k cost
python monte_carlo.py         # Tables 6-7 and every probability quoted in Section 3
python make_figure_1.py       # Figure 1 fan chart
cd ..
python results/backtests/summarise_backtests.py   # Table 4 from the 12 saved backtests
```

The simulation scripts need only `numpy` and `matplotlib` and finish in seconds. Their output
is already saved in `results/simulation/`.

## Where each report figure comes from

| Report item | Value | Produced by |
|---|---|---|
| Table 2 – screener weights | P/E 25, P/S 15, revenue growth 20, EPS growth 20, debt/equity 20 | `simulation/config.py`, `screener_backtest/scoring.py` |
| Table 4 – backtests | 14.8% average CAGR (9.4%–18.1%), 19.7% volatility, −39.2% average max drawdown, SPY 13.5% / 17.2%, beat SPY 9 of 12 | `results/backtests/summarise_backtests.py` |
| Table 3 – return cases | conservative 12.1%, base 14.8%, optimistic 18.1% | `simulation/config.py` (from Table 4) |
| Table 5 – reserve ladder | $408,170 total; $413,380 if waiting cash earns 0%; $423,813 if yields fall 1 point | `simulation/reserve_ladder.py` |
| Funding probability | 95.9% / 97.7% / 98.9% (average 97.5%); S&P 500 index 98.2% | `simulation/monte_carlo.py` |
| Table 6 – facility contribution | base 10th $147k, median $368k, 90th $781k; chance of $255k+ 79.8% | `simulation/monte_carlo.py` |
| Co-sponsor range | $255,000–$600,000 today (20th pct of surplus / 80th pct of 85% of surplus) | `simulation/monte_carlo.py` |
| Portfolio before reserve | base 10th $581k, median $841k, 90th $1.33M | `simulation/monte_carlo.py` |
| Shortfall | 2.3% of base paths, median gap $44k | `simulation/monte_carlo.py` |
| Table 7 – 2031 range | e.g. $750,000 in 2031 → $385,000–$585,000 | `simulation/monte_carlo.py` |
| Figure 1 | fan chart, base case | `simulation/make_figure_1.py` |
| Table 1 – WInS holdings | rescaled to $300,000 | `data/final_wins_portfolio.csv` |

All assumptions (weights, contributions, return cases, volatility, yield curve, bonds,
decision rules, number of paths and random seed) are in **`simulation/config.py`**.

## The model in brief

**1. Screener** (`screener_backtest/scoring.py`). Every S&P 500 company gets a 0–100
percentile score on five factors, each compared with its industry (GICS sub-industry, or
sector when there are too few peers), weighted 25/15/20/20/20. Filters: positive free cash
flow, positive revenue growth, price above the 50-day average, no commodity businesses,
data for at least 4 of 5 factors, at most 3 stocks per sector. The top 15 are held equally
weighted and rebuilt once a year.

**2. Backtest** (`screener_backtest/backtest.py`, `run_backtests.py`). On each rebuild date
the model only uses SEC filings already filed before that day plus that day's price, so there
is no look-ahead. Returns include dividends and are split-adjusted; no trading costs. We ran
12 start months (Oct 2013 – Sep 2014), all ending Nov 5, 2026. Known limitation: the stock
list is today's S&P 500, so the backtest has survivorship bias.

**3. Reserve ladder** (`simulation/reserve_ladder.py`). Ten $50,000 payments (2033–2042).
2033 is held in cash; each later payment is covered by a Treasury maturing before it plus the
coupons of all longer Treasuries. Bonds are priced at the Nov 30, 2026 Treasury yield curve.

**4. Monte Carlo** (`simulation/monte_carlo.py`). 10,000 paths, seed 11. Yearly stock
returns are lognormal with the case's return and 19.7% volatility. $300k in 2027 and $150k in
2028; the reserve is bought in full once stocks reach 1.5× its cost (from 2029), otherwise
half in 2031 and the rest in 2032. In 2033 the surplus is split 85% facility / 15% kept in
stocks, with a top-up from the 15% to reach the $255k low end when possible.

## Screener app

`screener_backtest/app.py` is the desktop screener we used to pick the portfolio (Tkinter,
built into Python). It downloads current S&P 500 data, ranks every company, lets you move the
factor weights, click any stock for its full breakdown, and run backtests in its Backtest tab.

```bash
cd screener_backtest
python app.py
```

Its defaults match the report: weights 25/15/20/20/20, top 15, at most 3 per sector, exclude
commodity stocks, positive free cash flow and revenue growth, price above the 50-day average,
and the intrinsic-value filter off. The first run downloads data (about 5–10 minutes).

## Re-running the backtests (optional, slow)

`screener_backtest/run_backtests.py` downloads SEC XBRL filings and Yahoo Finance prices for
the whole S&P 500 (several hundred MB, cached in `screener_backtest/pit_cache/`, not committed).
The SEC asks for a contact in the User-Agent, so set your own first:

```bash
export SEC_USER_AGENT="Your Name your.email@example.com"     # Windows: set SEC_USER_AGENT=...
cd screener_backtest
python run_backtests.py 2013-10-01 2013-11-06 2013-12-02 2014-01-02 2014-02-03 2014-03-03 \
    2014-04-01 2014-05-01 2014-06-02 2014-07-01 2014-08-01 2014-09-02
```

The saved results of exactly this run are in `results/backtests/`.

## Notes

- Built in Python with coding help from a generative AI tool (Anthropic's Claude), as
  disclosed in the report.
- Data sources: SEC EDGAR XBRL company facts, Yahoo Finance prices, U.S. Treasury daily par
  yield curve (Nov 30, 2026), Wharton WInS portfolio export.
- This is a student competition model, not investment advice.
