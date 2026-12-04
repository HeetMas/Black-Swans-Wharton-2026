# Black Swans — investment and funding model

Supporting model and saved evidence for the Black Swans Wharton Global High School Investment Competition report, 2026–27.

**Use `outputs/revised_model/` for the current funding calculations.** The original model is preserved in `black_swans_model/` for provenance; its simulation results, report and README contain superseded numbers and descriptions.

## Contents

| Location | Contents and status |
|---|---|
| `outputs/revised_model/analysis.py` | Current Monte Carlo scenarios and conditional 2031 ranges |
| `outputs/revised_model/config.py` | Shared inputs and reference assumptions; also inspect parameters in analysis.py |
| `outputs/revised_model/reserve_ladder.py` | Treasury cash-flow valuation |
| `outputs/revised_model/results.json` | Saved current scenario results |
| `outputs/revised_model/checks.py` | Existing model consistency checks |
| `outputs/revised_model/audit.py` | Existing independent scalar simulation and backtest-metric audit |
| `black_swans_model/screener_backtest/` | Original stock screener, desktop app and historical backtest code |
| `black_swans_model/results/backtests/` | All 12 saved equity curves, summary CSV and table summarizer |
| `black_swans_model/simulation/` | Original, superseded simulation and chart scripts |
| `black_swans_model/results/simulation/` | Original, superseded saved simulation outputs and fan chart |
| `black_swans_model/data/` | Supplied normalized portfolio CSV |
| `black_swans_model/docs/` | Original report, retained for provenance |
| `outputs/Black_Swans_Final_Report_Polished.pdf` | Current report, including the current chart and references |
| `outputs/Black_Swans_Final_Report_Polished.docx` | Editable current report; required by the existing audit |
| `outputs/Calculation_Audit.txt` | Numerical audit and remaining evidence limitations |
| `outputs/Revision_and_Verification_Notes.txt` | Revision notes |

The original relative directory structure is deliberately preserved so the existing audit runs without code changes. All Python files are copied unchanged. Document-building scripts and private team rosters are outside the model package. The current chart is embedded in the current report; the standalone original chart is historical, not the revised figure.

## Install — Arch Linux and Fish

Run from this repository's root folder:

```fish
sudo pacman -S --needed python tk
python -m venv .venv
source .venv/bin/activate.fish
python -m pip install -r requirements.txt
```

Tk is needed for the desktop screener. `python-docx` is needed for the audit. PyYAML is not required to run the model or to upload CITATION.cff. Dependencies are unpinned because the supplied project does not include a tested lockfile.

## Reproduce the current model offline

```fish
python outputs/revised_model/checks.py
python outputs/revised_model/audit.py
python outputs/revised_model/analysis.py
python outputs/revised_model/reserve_ladder.py
python black_swans_model/results/backtests/summarise_backtests.py
```

Run these commands from the repository root. `analysis.py` rewrites the adjacent `results.json`; the other commands display their findings. Saved backtest metrics can be recalculated offline without downloading market data.

Current baseline: reserve cost $408,169.85; modeled funding probability 97.66%; median additional facility gift $367,772.26. Ten $50,000 payments run from 2033 through 2042. The simulation includes $300,000 in 2027 and $150,000 in 2028. The revised early-lock trigger uses total assets and purchases only the outstanding reserve. The gift rule includes a buffer top-up toward $255,000 where possible. Conditional 2031 ranges assume a secured reserve.

## Screener and optional fresh backtests

These require internet access. From the repository root:

```fish
set -x SEC_USER_AGENT "Your Name your.email@example.com"
cd black_swans_model/screener_backtest
python app.py
```

Replace the contact string with your own details. For fresh backtests, from that same directory:

```fish
python run_backtests.py 2013-10-01 2013-11-06 2013-12-02 2014-01-02 2014-02-03 2014-03-03 2014-04-01 2014-05-01 2014-06-02 2014-07-01 2014-08-01 2014-09-02
```

New outputs are written in the working directory. Fresh downloads and the current universe can change results; they are not a guaranteed reconstruction of the supplied saved runs. Raw historical pricing/SEC caches and dated selection logs were not supplied.

## Evidence and limitations

The saved curves' performance statistics reproduce, and the independent scalar baseline matches all 10,000 simulated terminal values. See the audit for scope. This verifies calculations, not the entire historical data pipeline or future outcomes. Historical tests use a current constituent universe, overlapping windows and zero trading costs. Potential selection bias remains.

The Treasury ladder uses approximate valuation yields, fractional face values and simplified reinvestment assumptions. Security availability and executable prices remain unconfirmed. The 4.82% reserve accumulation rate is an assumption. Simulated annual returns are independent lognormal draws; stress cases can fail the funding target. No outside financing is counted toward the ten required payments.

## Sources and citation

See [SOURCES.md](SOURCES.md), the report's reference page and `CITATION.cff`. Citation metadata uses the team name; no repository URL, DOI, individual author identity or release date has been invented. Once published, the actual repository/release URL can be added.

Original code development used Claude; subsequent revisions and verification used OpenAI Codex. This packaging step added documentation and metadata only, with no new or modified model code.

No software license has been selected for this package. Publication alone does not grant an open-source license; choose a license only if the authors intend to grant those rights.
