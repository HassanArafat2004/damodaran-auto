# Damodaran Auto Valuation

A local browser app for Damodaran-style FCFF valuation. It pulls fixed market inputs from Aswath Damodaran's NYU datasets, fetches company fundamentals through `yfinance`, fills missing assumptions from industry tables when possible, and keeps every assumption editable.

## Run It

```bash
uv run streamlit run app.py
```

Then open the local URL Streamlit prints, usually `http://localhost:8501`.

## What It Automates

- Company fundamentals, market cap, shares, beta, cash, debt, statements: Yahoo Finance through `yfinance`
- US implied ERP and 10Y Treasury: Damodaran monthly ERP spreadsheet
- Country ERP and country risk premium: Damodaran country risk premium spreadsheet
- Industry beta and bottom-up beta inputs: Damodaran industry beta spreadsheet
- Industry cost of debt and cost of capital: Damodaran WACC spreadsheet
- Margin, ROIC, and sales-to-capital defaults: Damodaran margin/ROIC and capex spreadsheets
- FCFF valuation: revenue growth fades to stable growth, operating margin fades to target margin, reinvestment is computed from change in revenue divided by sales-to-capital, and FCFF is discounted at WACC
- Early tech/adoption valuation: optional S-curve revenue path for companies where past financials understate the adoption story; set year-N target revenue, inflection year, steepness, mature margin, reinvestment, and failure probability

## CLI

You can also generate a report without opening the UI:

```bash
uv run python -m damodaran_auto.cli AAPL --country "United States" --out outputs/aapl.xlsx
```

## Notes

This is an analyst model, not investment advice. The app intentionally exposes the assumptions because Damodaran's framework is powerful only when the story and numbers match. FCFF is best for non-financial operating companies; banks and insurers usually need an equity/excess-return model.

## Primary Sources

- Damodaran monthly ERP: https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx
- Damodaran country risk premiums: https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctryprem.xlsx
- Damodaran industry betas: https://pages.stern.nyu.edu/~adamodar/pc/datasets/betas.xls
- Damodaran industry WACC: https://pages.stern.nyu.edu/~adamodar/pc/datasets/wacc.xls
- Damodaran margin/ROIC: https://pages.stern.nyu.edu/~adamodar/pc/datasets/mgnroc.xls
- Damodaran capex and sales-to-capital: https://pages.stern.nyu.edu/~adamodar/pc/datasets/capex.xls
