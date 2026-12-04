"""All assumptions used in the Black Swans final report, in one place.

Every number quoted in the report's Section 3 is produced from these values by
the scripts in this folder. Change a value here and re-run to see its effect.
"""

# ---------------------------------------------------------------- screener
# Composite score weights (Table 2 of the report). Each factor is turned into a
# 0-100 percentile score across the S&P 500; the weighted total ranks companies.
SCREENER_WEIGHTS = {
    "P/E vs industry median (lower is better)": 25,
    "P/S vs industry median (lower is better)": 15,
    "Revenue CAGR, up to 5 years (higher is better)": 20,
    "EPS CAGR, up to 5 years (higher is better)": 20,
    "Debt/equity vs industry median (lower is better)": 20,
}

# Selection rules used in the live portfolio and every backtest run
# (see screener_backtest/run_backtests.py for the exact call).
SELECTION_RULES = {
    "holdings": 15,
    "max_per_sector": 3,
    "min_factors_with_data": 4,
    "exclude_commodity_businesses": True,
    "require_positive_free_cash_flow": True,
    "require_positive_revenue_growth": True,
    "require_price_above_50_day_average": True,
    "weighting": "equal weight, reset at each annual rebuild",
    "rebuild": "annual",
    "trading_costs_bps": 0,
}

# ---------------------------------------------------------------- client case
CONTRIBUTIONS = {2027: 300_000, 2028: 150_000}   # made at the start of each year
PAYMENT = 50_000                                 # operating support per year
PAYMENT_YEARS = list(range(2033, 2043))          # 2033..2042, start of each year

# ---------------------------------------------------------------- returns
# From the 12 backtests (results/backtests/backtest_summary_12_start_dates.csv)
CASES = {
    "conservative": 0.121,   # halfway between the 12-run average and the weakest run (9.4%)
    "base": 0.148,           # average CAGR of the 12 runs
    "optimistic": 0.181,     # strongest run
}
VOLATILITY = 0.197           # average annual volatility of the 12 runs
SP500 = {"return": 0.135, "volatility": 0.172}   # SPY averages over the same 12 periods

# ---------------------------------------------------------------- simulation
N_PATHS = 10_000
SEED = 11

# ---------------------------------------------------------------- bonds
# U.S. Treasury daily par yield curve, November 30, 2026 (term in years: yield %)
YIELD_CURVE = {0.5: 4.50, 1: 4.64, 2: 4.74, 3: 4.74, 5: 4.76, 7: 4.83, 10: 4.93, 20: 5.35}
BILL_RATE = 0.0428           # 1-month bill, same date: return on cash waiting for a payment

# Reserve ladder: payment year -> (coupon %, maturity) of the Treasury that funds it
LADDER = {
    2034: (4.5,   "2033-11-15"),
    2035: (4.25,  "2034-11-15"),
    2036: (4.0,   "2035-11-15"),
    2037: (4.5,   "2036-02-15"),
    2038: (5.0,   "2037-05-15"),
    2039: (4.5,   "2038-05-15"),
    2040: (4.375, "2039-11-15"),
    2041: (4.25,  "2040-11-15"),
    2042: (3.125, "2041-11-15"),
}

# Reserve cost and the single blended yield used inside the Monte Carlo
# (both are recomputed by reserve_ladder.py; the simulation uses these values).
RESERVE_COST = 408_278       # reserve value needed at the start of 2033
RESERVE_YIELD = 0.0482       # flat yield that gives the same cost

# ---------------------------------------------------------------- decision rules
FACILITY_SHARE = 0.85        # share of surplus given to the facility; 15% kept in stocks
EARLY_LOCK_MULTIPLE = 1.5    # buy the whole reserve early once stocks >= 1.5x its cost...
EARLY_LOCK_FROM = 2029       # ...checked from this year on
STAGED_YEARS = (2031, 2032)  # otherwise buy half at the start of 2031, the rest at the start of 2032
RANGE_LOW_PCTL = 20          # low end of the co-sponsor range: 20th percentile of the surplus
RANGE_HIGH_PCTL = 80         # high end: 80th percentile of 85% of the surplus
LOW_END_TODAY = 255_000      # low end quoted in the report (rounded)
HIGH_END_TODAY = 600_000     # high end quoted in the report (rounded)
