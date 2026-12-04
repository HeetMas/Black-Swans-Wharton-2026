# Sources and provenance

- U.S. Treasury, daily Treasury par yield curve, November 30, 2026: https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?field_tdr_date_value_month=202611&type=daily_treasury_yield_curve
- SEC EDGAR company facts: `https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json`, as used by the original `pit_data.py`.
- SEC company ticker mapping: https://www.sec.gov/files/company_tickers.json
- Yahoo Finance price data through the yfinance package, as used in the supplied screener/backtest code.
- S&P 500 constituent sources and fallback URLs are recorded in `black_swans_model/screener_backtest/data.py`.
- Wharton WInS portfolio export: supplied normalized holdings are preserved in `black_swans_model/data/final_wins_portfolio.csv`.
- Wharton client case and competition requirements: cited in the current report. The original case documents and private team records are not redistributed here.

The current report contains the fuller bibliography. Inclusion in this list describes provenance, not independent certification of all source data. Read `outputs/Calculation_Audit.txt` for verified arithmetic and unresolved evidence limitations. The original README and report are preserved as historical artifacts and must not override the current model documentation.
