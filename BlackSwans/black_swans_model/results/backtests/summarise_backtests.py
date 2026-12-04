"""Reproduce the report's backtest table (Table 4) from the 12 saved runs.

Run from the repository root:  python results/backtests/summarise_backtests.py
"""
import glob, os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
s = pd.read_csv(os.path.join(HERE, "backtest_summary_12_start_dates.csv"))
spy_vol = []
for f in sorted(glob.glob(os.path.join(HERE, "equity_curve_*.csv"))):
    c = pd.read_csv(f, index_col=0, parse_dates=True)["S&P 500 (SPY)"]
    spy_vol.append(c.pct_change().std() * np.sqrt(252))

print(f"Runs: {len(s)} start dates, {s.start.min()} to {s.start.max()}, ending {s.end.max()}")
print(f"CAGR        average {s.cagr.mean():.1%}  weakest {s.cagr.min():.1%}  strongest {s.cagr.max():.1%}  SPY {s.spy_cagr.mean():.1%}")
print(f"Volatility  average {s.vol.mean():.1%}  lowest {s.vol.min():.1%}  highest {s.vol.max():.1%}  SPY {np.mean(spy_vol):.1%}")
print(f"Max drawdown average {s.mdd.mean():.1%}  best {s.mdd.max():.1%}  worst {s.mdd.min():.1%}  SPY {s.spy_mdd.mean():.1%}")
print(f"Runs that beat the S&P 500: {(s.cagr > s.spy_cagr).sum()} of {len(s)}")
print(f"Conservative case = (average + weakest) / 2 = {(s.cagr.mean() + s.cagr.min()) / 2:.1%}")
