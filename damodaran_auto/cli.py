from __future__ import annotations

import argparse
from pathlib import Path

from .data_sources import (
    DAMODARAN_BETAS_URL,
    DAMODARAN_CAPEX_URL,
    DAMODARAN_COUNTRY_PREMIA_URL,
    DAMODARAN_MARGIN_ROIC_URL,
    DAMODARAN_MONTHLY_ERP_URL,
    DAMODARAN_WACC_URL,
    fetch_company_data,
    load_country_premia,
    load_industry_dataset,
    load_monthly_erp,
    match_industry,
    pick_row,
)
from .export import result_to_excel
from .model import CompanyData, build_default_assumptions, run_fcff_valuation


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Damodaran-style FCFF valuation.")
    parser.add_argument("ticker")
    parser.add_argument("--country", default="United States")
    parser.add_argument("--industry", default=None)
    parser.add_argument("--out", default=None, help="Optional .xlsx report path")
    args = parser.parse_args()

    erp_snapshot, _ = load_monthly_erp()
    countries = load_country_premia()
    industries = load_industry_dataset()
    company_raw = fetch_company_data(args.ticker)
    company = CompanyData.from_dict(company_raw)

    country_row = pick_row(countries, "Country", args.country)
    industry_name = args.industry or match_industry(company.industry, industries["Industry"].dropna().astype(str).tolist())
    industry_row = pick_row(industries, "Industry", industry_name)

    country_erp = country_row.get("Total ERP")
    erp = float(country_erp) if country_erp else erp_snapshot.erp
    tax_rate = country_row.get("Corporate Tax Rate") or None
    assumptions = build_default_assumptions(
        company,
        erp=erp,
        riskfree_rate=erp_snapshot.treasury_10y,
        country_tax_rate=tax_rate,
        industry_row=industry_row,
    )
    result = run_fcff_valuation(company, assumptions)

    print(f"{company.ticker} intrinsic value/share: {result.value_per_share:,.2f}")
    print(f"Enterprise value: {result.enterprise_value:,.0f}")
    print(f"WACC: {result.assumptions.current_wacc:.2%}")
    if result.warnings:
        print("Warnings:")
        for warning in result.warnings:
            print(f"- {warning}")

    if args.out:
        sources = {
            "Damodaran monthly ERP": DAMODARAN_MONTHLY_ERP_URL,
            "Damodaran country risk premiums": DAMODARAN_COUNTRY_PREMIA_URL,
            "Damodaran industry betas": DAMODARAN_BETAS_URL,
            "Damodaran industry cost of capital": DAMODARAN_WACC_URL,
            "Damodaran margin/ROIC": DAMODARAN_MARGIN_ROIC_URL,
            "Damodaran capex/sales-to-capital": DAMODARAN_CAPEX_URL,
            "Company fundamentals": "Yahoo Finance via yfinance",
        }
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(result_to_excel(company, result, sources))
        print(f"Wrote {path}")


if __name__ == "__main__":
    main()

