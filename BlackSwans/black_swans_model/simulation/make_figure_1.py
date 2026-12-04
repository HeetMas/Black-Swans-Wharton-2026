"""Figure 1 of the report: fan chart of simulated portfolio value, base case.

Run:  python make_figure_1.py   (writes ../results/simulation/figure1_fan_chart.png)
"""
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import config as C
from monte_carlo import simulate

P = simulate(C.CASES["base"], return_paths=True) / 1000
yrs = np.arange(2027, 2034)
q = lambda p: np.percentile(P, p, axis=1)
fig, ax = plt.subplots(figsize=(6.5, 3.3), dpi=200)
ax.fill_between(yrs, q(5), q(95), color="#c9d6e8", label="5th–95th percentile")
ax.fill_between(yrs, q(25), q(75), color="#7f9cc4", label="25th–75th percentile")
ax.plot(yrs, q(50), color="#1f3b66", lw=2, label="Median")
ax.axhline(C.RESERVE_COST / 1000, color="#b03030", ls="--", lw=1.3,
           label=f"Operating reserve needed in 2033 (${C.RESERVE_COST/1000:.0f}k)")
ax.axvspan(2030.95, 2032.05, color="#eeeeee", zorder=0)
ax.text(2031.05, 1300, "reserve moved\nto Treasuries", fontsize=7.5, color="#555")
ax.set_xticks(yrs); ax.set_ylabel("Portfolio value ($ thousands)", fontsize=9)
ax.set_title("Projected portfolio value at the start of each year (base case, 10,000 simulated paths)", fontsize=8.5)
ax.tick_params(labelsize=8); ax.legend(fontsize=7.5, loc="upper left", frameon=False); ax.set_ylim(0, 1500)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
fig.tight_layout()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "simulation", "figure1_fan_chart.png")
fig.savefig(out)
print("saved", os.path.normpath(out))
