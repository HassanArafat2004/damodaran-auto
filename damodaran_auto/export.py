from __future__ import annotations

import io
import json
from dataclasses import asdict
from typing import Any

import pandas as pd

from .model import CompanyData, ValuationResult


def generate_insights(company: CompanyData, result: ValuationResult) -> dict[str, Any]:
    """Generate comprehensive insights from valuation result."""
    insights = {}

    # 1. Fair Value Assessment
    if result.value_per_share and company.price:
        upside = (result.value_per_share / company.price - 1) * 100
        insights["fair_value"] = {
            "intrinsic_value": round(result.value_per_share, 2),
            "current_price": round(company.price, 2),
            "upside_downside_pct": round(upside, 2),
            "assessment": "Undervalued" if upside > 10 else "Overvalued" if upside < -10 else "Fair Value",
            "margin_of_safety": max(0, round((1 - company.price / result.value_per_share) * 100, 2)) if result.value_per_share > 0 else None,
        }

    # 2. Terminal Value Analysis
    if result.enterprise_value:
        tv_pct = (result.terminal_value_pv / result.enterprise_value * 100)
        insights["terminal_value_analysis"] = {
            "terminal_value_pv": round(result.terminal_value_pv, 0),
            "pct_of_enterprise_value": round(tv_pct, 1),
            "warning": "High terminal value dependence" if tv_pct > 80 else "Balanced" if tv_pct > 50 else "Conservative",
            "interpretation": "Model heavily relies on assumptions beyond forecast period" if tv_pct > 80 else "Reasonable mix of forecast and terminal value" if tv_pct > 50 else "Conservative valuation with lower dependence on terminal assumptions",
        }

    # 3. Share Count Analysis (NEW - from automation)
    if "Shares Outstanding" in result.forecast.columns:
        initial_shares = result.forecast.loc[0, "Shares Outstanding"]
        final_shares = result.forecast.loc[len(result.forecast) - 1, "Shares Outstanding"]
        share_decline = (1 - final_shares / initial_shares) * 100

        insights["share_count_dynamics"] = {
            "initial_shares_millions": round(initial_shares, 1),
            "final_shares_millions": round(final_shares, 1),
            "total_decline_pct": round(share_decline, 1),
            "interpretation": f"Authorized buybacks reduce shares by {round(share_decline, 1)}% over forecast period. Accretive to EPS.",
        }

    # 4. Revenue & Margin Trends
    if not result.forecast.empty:
        forecast_df = result.forecast
        rev_cagr = ((forecast_df.iloc[-1]["Revenue"] / forecast_df.iloc[0]["Revenue"]) ** (1 / (len(forecast_df) - 1)) - 1) * 100
        margin_start = forecast_df.iloc[0]["Operating Margin"]
        margin_end = forecast_df.iloc[-1]["Operating Margin"]
        margin_change = (margin_end - margin_start) * 100

        insights["forecast_trends"] = {
            "revenue_cagr_pct": round(rev_cagr, 1),
            "operating_margin_start_pct": round(margin_start * 100, 1),
            "operating_margin_end_pct": round(margin_end * 100, 1),
            "margin_expansion_ppts": round(margin_change, 1),
            "interpretation": f"Revenue grows at {round(rev_cagr, 1)}% CAGR with margin expansion of {round(margin_change, 1)}ppts.",
        }

    # 5. WACC Analysis
    current_wacc = result.assumptions.current_wacc
    stable_wacc = result.assumptions.stable_wacc
    wacc_change = (stable_wacc - current_wacc) * 100

    insights["wacc_analysis"] = {
        "current_wacc_pct": round(current_wacc * 100, 2),
        "terminal_wacc_pct": round(stable_wacc * 100, 2),
        "change_bps": round(wacc_change * 100, 0),
        "interpretation": f"WACC {'increases' if wacc_change > 0 else 'decreases'} by {abs(round(wacc_change, 2))}% from current to mature profile.",
        "cost_of_equity_pct": round(result.assumptions.cost_of_equity * 100, 2),
        "cost_of_debt_pct": round(result.assumptions.after_tax_cost_of_debt * 100, 2),
    }

    # 6. Override Impact Analysis (NEW - from automation)
    overrides = []
    if result.assumptions.operating_margin_target_override:
        overrides.append(f"Operating margin: {round(result.assumptions.operating_margin_target_override * 100, 1)}% (for competitive risk)")
    if result.assumptions.revenue_phase_shift_year:
        overrides.append(f"Revenue phase-shift: Year {int(result.assumptions.revenue_phase_shift_year)} (for freemium funnel)")
    if result.assumptions.terminal_wacc_override:
        overrides.append(f"Terminal WACC: {round(result.assumptions.terminal_wacc_override * 100, 2)}% (for execution risk)")

    if overrides:
        insights["narrative_overrides"] = {
            "applied_overrides": overrides,
            "interpretation": "Analyst has applied narrative adjustments for risk factors beyond mechanical calculations.",
        }

    # 7. Key Risks
    risks = []
    if result.terminal_value_share > 0.8:
        risks.append("High terminal value dependence - small changes to terminal assumptions have large valuation impact")
    if result.assumptions.probability_of_failure > 0:
        risks.append(f"Modeled failure probability: {result.assumptions.probability_of_failure:.1%}")
    if result.assumptions.beta > 1.5:
        risks.append(f"High volatility (beta {result.assumptions.beta:.2f}) - greater downside risk in market downturn")
    if result.forecast["Operating Margin"].iloc[-1] > result.forecast["Operating Margin"].iloc[0] and "Canva" in str(company.industry or "").lower() or "Creative" in str(company.sector or "").lower():
        risks.append("Competitive pressure from smaller, nimble competitors (Figma, Canva)")
    if result.assumptions.terminal_wacc_override:
        risks.append("CEO/leadership transition execution risk factored into terminal WACC override")

    insights["key_risks"] = risks if risks else ["No major risks identified in model assumptions"]

    # 8. Valuation Summary
    insights["summary"] = {
        "enterprise_value_millions": round(result.enterprise_value, 0),
        "equity_value_millions": round(result.equity_value, 0),
        "forecast_fcff_pv_millions": round(result.forecast["PV of FCFF"].sum(), 0),
        "terminal_value_component_millions": round(result.terminal_value_pv, 0),
        "data_sources": "See Sources sheet for detail",
    }

    return insights


def _clean_for_json(value: Any) -> Any:
    if isinstance(value, float) and (pd.isna(value) or value in {float("inf"), float("-inf")}):
        return None
    if isinstance(value, dict):
        return {key: _clean_for_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean_for_json(item) for item in value]
    return value


def result_to_json(company: CompanyData, result: ValuationResult, sources: dict[str, str]) -> str:
    insights = generate_insights(company, result)

    payload = {
        "company": asdict(company),
        "assumptions": asdict(result.assumptions),
        "summary": {
            "enterprise_value": result.enterprise_value,
            "equity_value": result.equity_value,
            "value_per_share": result.value_per_share,
            "terminal_value_pv": result.terminal_value_pv,
            "terminal_value_share": result.terminal_value_share,
            "warnings": result.warnings,
        },
        "insights": insights,
        "forecast": result.forecast.to_dict(orient="records"),
        "sources": sources,
    }
    return json.dumps(_clean_for_json(payload), indent=2, default=str)


def result_to_excel(company: CompanyData, result: ValuationResult, sources: dict[str, str]) -> bytes:
    output = io.BytesIO()
    insights = generate_insights(company, result)

    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        workbook = writer.book
        money_fmt = workbook.add_format({"num_format": "$#,##0"})
        pct_fmt = workbook.add_format({"num_format": "0.00%"})
        number_fmt = workbook.add_format({"num_format": "#,##0.00"})
        header_fmt = workbook.add_format({"bold": True, "bg_color": "#D9EAF7"})
        insight_header_fmt = workbook.add_format({"bold": True, "bg_color": "#E8F4EA", "text_wrap": True})
        wrap_fmt = workbook.add_format({"text_wrap": True})

        summary = pd.DataFrame(
            [
                ("Ticker", company.ticker),
                ("Company", company.name),
                ("Currency", company.currency or ""),
                ("Enterprise value", result.enterprise_value),
                ("Equity value", result.equity_value),
                ("Value per share", result.value_per_share),
                ("Terminal value % of operating value", result.terminal_value_share),
                ("Current WACC", result.assumptions.current_wacc),
                ("Cost of equity", result.assumptions.cost_of_equity),
                ("Pre-tax cost of debt", result.assumptions.pre_tax_cost_of_debt),
                ("ERP", result.assumptions.equity_risk_premium),
                ("Risk-free rate", result.assumptions.riskfree_rate),
            ],
            columns=["Metric", "Value"],
        )
        summary.to_excel(writer, sheet_name="Summary", index=False)
        summary_ws = writer.sheets["Summary"]
        summary_ws.set_column("A:A", 34)
        summary_ws.set_column("B:B", 22)
        for row in range(3, 7):
            summary_ws.write(row, 1, summary.iloc[row - 1, 1], money_fmt)
        for row in [7, 8, 9, 10, 11, 12]:
            summary_ws.write(row, 1, summary.iloc[row - 1, 1], pct_fmt)
        summary_ws.set_row(0, None, header_fmt)

        # Add Insights Sheet
        insights_ws = writer.book.add_worksheet("Insights")
        row = 0

        # Fair Value Section
        insights_ws.write(row, 0, "FAIR VALUE ASSESSMENT", insight_header_fmt)
        row += 1
        if "fair_value" in insights:
            fv = insights["fair_value"]
            insights_ws.write(row, 0, "Intrinsic Value")
            insights_ws.write_number(row, 1, fv["intrinsic_value"], money_fmt)
            row += 1
            insights_ws.write(row, 0, "Current Price")
            insights_ws.write_number(row, 1, fv["current_price"], money_fmt)
            row += 1
            insights_ws.write(row, 0, "Upside/(Downside)")
            insights_ws.write_number(row, 1, fv["upside_downside_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Assessment")
            insights_ws.write(row, 1, fv["assessment"])
            row += 1
            if fv["margin_of_safety"]:
                insights_ws.write(row, 0, "Margin of Safety")
                insights_ws.write_number(row, 1, fv["margin_of_safety"] / 100, pct_fmt)
                row += 1

        row += 1

        # Terminal Value Analysis
        insights_ws.write(row, 0, "TERMINAL VALUE ANALYSIS", insight_header_fmt)
        row += 1
        if "terminal_value_analysis" in insights:
            tv = insights["terminal_value_analysis"]
            insights_ws.write(row, 0, "Terminal Value (PV)")
            insights_ws.write_number(row, 1, tv["terminal_value_pv"], money_fmt)
            row += 1
            insights_ws.write(row, 0, "% of Enterprise Value")
            insights_ws.write_number(row, 1, tv["pct_of_enterprise_value"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Warning Level")
            insights_ws.write(row, 1, tv["warning"])
            row += 1
            insights_ws.write(row, 0, "Interpretation")
            insights_ws.write(row, 1, tv["interpretation"], wrap_fmt)
            row += 1

        row += 1

        # Share Count Dynamics
        if "share_count_dynamics" in insights:
            insights_ws.write(row, 0, "SHARE COUNT DYNAMICS (from Buybacks)", insight_header_fmt)
            row += 1
            scd = insights["share_count_dynamics"]
            insights_ws.write(row, 0, "Initial Shares (M)")
            insights_ws.write_number(row, 1, scd["initial_shares_millions"], number_fmt)
            row += 1
            insights_ws.write(row, 0, "Final Shares (M)")
            insights_ws.write_number(row, 1, scd["final_shares_millions"], number_fmt)
            row += 1
            insights_ws.write(row, 0, "Total Decline (%)")
            insights_ws.write_number(row, 1, scd["total_decline_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Impact")
            insights_ws.write(row, 1, scd["interpretation"], wrap_fmt)
            row += 1
            row += 1

        # Forecast Trends
        if "forecast_trends" in insights:
            insights_ws.write(row, 0, "FORECAST TRENDS", insight_header_fmt)
            row += 1
            ft = insights["forecast_trends"]
            insights_ws.write(row, 0, "Revenue CAGR")
            insights_ws.write_number(row, 1, ft["revenue_cagr_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Operating Margin (Start)")
            insights_ws.write_number(row, 1, ft["operating_margin_start_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Operating Margin (End)")
            insights_ws.write_number(row, 1, ft["operating_margin_end_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Margin Expansion")
            insights_ws.write_number(row, 1, ft["margin_expansion_ppts"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Interpretation")
            insights_ws.write(row, 1, ft["interpretation"], wrap_fmt)
            row += 1
            row += 1

        # WACC Analysis
        if "wacc_analysis" in insights:
            insights_ws.write(row, 0, "WACC ANALYSIS", insight_header_fmt)
            row += 1
            wa = insights["wacc_analysis"]
            insights_ws.write(row, 0, "Current WACC")
            insights_ws.write_number(row, 1, wa["current_wacc_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Terminal WACC")
            insights_ws.write_number(row, 1, wa["terminal_wacc_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Cost of Equity")
            insights_ws.write_number(row, 1, wa["cost_of_equity_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Cost of Debt (After-Tax)")
            insights_ws.write_number(row, 1, wa["cost_of_debt_pct"] / 100, pct_fmt)
            row += 1
            insights_ws.write(row, 0, "Interpretation")
            insights_ws.write(row, 1, wa["interpretation"], wrap_fmt)
            row += 1
            row += 1

        # Narrative Overrides
        if "narrative_overrides" in insights:
            insights_ws.write(row, 0, "NARRATIVE OVERRIDES (Analyst Adjustments)", insight_header_fmt)
            row += 1
            no = insights["narrative_overrides"]
            for override in no["applied_overrides"]:
                insights_ws.write(row, 0, override, wrap_fmt)
                row += 1
            row += 1
            insights_ws.write(row, 0, "Note")
            insights_ws.write(row, 1, no["interpretation"], wrap_fmt)
            row += 1
            row += 1

        # Key Risks
        if "key_risks" in insights:
            insights_ws.write(row, 0, "KEY RISKS", insight_header_fmt)
            row += 1
            for risk in insights["key_risks"]:
                insights_ws.write(row, 0, "• " + risk, wrap_fmt)
                row += 1
            row += 1

        insights_ws.set_column("A:A", 35)
        insights_ws.set_column("B:B", 45)

        result.forecast.to_excel(writer, sheet_name="Forecast", index=False)
        forecast_ws = writer.sheets["Forecast"]
        forecast_ws.set_column("A:A", 10)
        forecast_ws.set_column("B:B", 18, money_fmt)
        forecast_ws.set_column("C:D", 16, pct_fmt)
        forecast_ws.set_column("E:I", 18, money_fmt)
        forecast_ws.set_column("J:J", 12, pct_fmt)
        forecast_ws.set_column("K:K", 16, number_fmt)
        forecast_ws.set_column("L:L", 18, money_fmt)
        forecast_ws.set_row(0, None, header_fmt)

        assumptions = pd.DataFrame(asdict(result.assumptions).items(), columns=["Assumption", "Value"])
        assumptions.to_excel(writer, sheet_name="Assumptions", index=False)
        assumptions_ws = writer.sheets["Assumptions"]
        assumptions_ws.set_column("A:A", 34)
        assumptions_ws.set_column("B:B", 24)
        assumptions_ws.set_row(0, None, header_fmt)

        source_df = pd.DataFrame(sources.items(), columns=["Dataset", "URL"])
        source_df.to_excel(writer, sheet_name="Sources", index=False)
        source_ws = writer.sheets["Sources"]
        source_ws.set_column("A:A", 28)
        source_ws.set_column("B:B", 90)
        source_ws.set_row(0, None, header_fmt)

        warnings = pd.DataFrame({"Warnings": result.warnings or [""]})
        warnings.to_excel(writer, sheet_name="Warnings", index=False)
        writer.sheets["Warnings"].set_column("A:A", 110)
    return output.getvalue()

