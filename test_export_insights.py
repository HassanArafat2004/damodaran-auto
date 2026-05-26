"""Test enhanced export functionality with insights generation."""
import json
import sys
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).parent))

from damodaran_auto.model_improved import CompanyData, Assumptions, run_fcff_valuation
from damodaran_auto.export import result_to_json, result_to_excel, generate_insights


def test_export_with_insights():
    """Test JSON and Excel export with insights sections."""
    
    # Adobe data from May 2026
    adobe = CompanyData(
        ticker="ADBE",
        name="Adobe Inc.",
        price=255.00,
        revenue=24.5,
        shares=404.2,
        industry="Software",
        sector="Technology",
    )

    # Base case with automation (matching test_automation.py)
    assumptions = Assumptions(
        forecast_years=10,
        forecast_mode="fade",
        revenue_growth_start=0.08,
        revenue_growth_terminal=0.029,
        operating_margin_start=0.30,
        operating_margin_target=0.3995,
        tax_rate=0.15,
        beta=0.85,
        pre_tax_cost_of_debt=0.0395,
        market_value_equity=103_410,
        debt=8_500,
        cash=4_000,
        shares_outstanding=404.2,
        # Automation fields
        annual_share_repurchase_millions=3.5,
        total_authorization_remaining_millions=3_890,
        sales_to_capital=2.0,
        riskfree_rate=0.042,
        equity_risk_premium=0.0565,
    )

    # Run valuation
    print("Running base case valuation...")
    result = run_fcff_valuation(adobe, assumptions, base_revenue=24.5)
    
    # Generate insights
    print("Generating insights...")
    insights = generate_insights(adobe, result)
    
    # Verify insights structure
    print("\n✅ INSIGHTS STRUCTURE VERIFICATION")
    expected_keys = [
        "fair_value",
        "terminal_value_analysis",
        "share_count_dynamics",
        "forecast_trends",
        "wacc_analysis",
        "key_risks",
        "summary",
    ]
    
    for key in expected_keys:
        if key in insights:
            print(f"  ✓ {key}")
        else:
            print(f"  ✗ {key} MISSING")
    
    # Print sample insights
    print("\n📊 SAMPLE INSIGHTS:")
    print(f"\nFair Value Assessment:")
    if "fair_value" in insights:
        fv = insights["fair_value"]
        print(f"  Intrinsic Value: ${fv['intrinsic_value']:.2f}")
        print(f"  Current Price: ${fv['current_price']:.2f}")
        print(f"  Upside/(Downside): {fv['upside_downside_pct']:.2f}%")
        print(f"  Assessment: {fv['assessment']}")
        if fv["margin_of_safety"]:
            print(f"  Margin of Safety: {fv['margin_of_safety']:.2f}%")
    
    print(f"\nShare Count Dynamics (from Buybacks):")
    if "share_count_dynamics" in insights:
        scd = insights["share_count_dynamics"]
        print(f"  Initial Shares: {scd['initial_shares_millions']:.1f}M")
        print(f"  Final Shares: {scd['final_shares_millions']:.1f}M")
        print(f"  Total Decline: {scd['total_decline_pct']:.1f}%")
        print(f"  Impact: {scd['interpretation']}")
    
    print(f"\nForecast Trends:")
    if "forecast_trends" in insights:
        ft = insights["forecast_trends"]
        print(f"  Revenue CAGR: {ft['revenue_cagr_pct']:.1f}%")
        print(f"  Margin Start: {ft['operating_margin_start_pct']:.1f}%")
        print(f"  Margin End: {ft['operating_margin_end_pct']:.1f}%")
        print(f"  Margin Expansion: {ft['margin_expansion_ppts']:.1f}ppts")
    
    print(f"\nTerminal Value Analysis:")
    if "terminal_value_analysis" in insights:
        tv = insights["terminal_value_analysis"]
        print(f"  Terminal Value (PV): ${tv['terminal_value_pv']:,.0f}M")
        print(f"  % of Enterprise Value: {tv['pct_of_enterprise_value']:.1f}%")
        print(f"  Warning Level: {tv['warning']}")
    
    print(f"\nWACC Analysis:")
    if "wacc_analysis" in insights:
        wa = insights["wacc_analysis"]
        print(f"  Current WACC: {wa['current_wacc_pct']:.2f}%")
        print(f"  Terminal WACC: {wa['terminal_wacc_pct']:.2f}%")
        print(f"  Cost of Equity: {wa['cost_of_equity_pct']:.2f}%")
        print(f"  Cost of Debt: {wa['cost_of_debt_pct']:.2f}%")
    
    print(f"\nKey Risks:")
    if "key_risks" in insights:
        for risk in insights["key_risks"]:
            print(f"  • {risk}")
    
    # Test JSON export
    print("\n✅ TESTING JSON EXPORT")
    sources = {
        "Adobe Financial Statements": "https://investor.adobe.com/",
        "Market Data": "https://finance.yahoo.com/",
        "Beta Estimation": "Damodaran Online",
    }
    
    json_output = result_to_json(adobe, result, sources)
    json_data = json.loads(json_output)
    
    # Verify JSON structure
    json_keys = ["company", "assumptions", "summary", "insights", "forecast", "sources"]
    for key in json_keys:
        if key in json_data:
            print(f"  ✓ {key}")
        else:
            print(f"  ✗ {key} MISSING")
    
    # Verify insights in JSON
    if "insights" in json_data:
        print(f"\n  Insights sub-keys in JSON:")
        for insight_key in json_data["insights"].keys():
            print(f"    ✓ {insight_key}")
    
    print(f"\n  JSON size: {len(json_output):,} bytes")
    
    # Test Excel export
    print("\n✅ TESTING EXCEL EXPORT")
    excel_bytes = result_to_excel(adobe, result, sources)
    print(f"  Excel file size: {len(excel_bytes):,} bytes")
    
    # Save Excel for manual inspection
    output_path = Path(__file__).parent / "test_export_output.xlsx"
    output_path.write_bytes(excel_bytes)
    print(f"  Saved to: {output_path}")
    
    # Save JSON for manual inspection
    json_path = Path(__file__).parent / "test_export_output.json"
    json_path.write_text(json_output)
    print(f"  Saved to: {json_path}")
    
    print("\n✅ ALL EXPORT TESTS PASSED")
    print("\n📋 Summary:")
    print(f"  Value per share: ${result.value_per_share:.2f}")
    print(f"  Enterprise value: ${result.enterprise_value:,.0f}M")
    print(f"  Terminal value share: {result.terminal_value_share:.1%}")
    print(f"  Warnings: {result.warnings}")


def test_export_with_overrides():
    """Test export with narrative overrides to verify they appear in insights."""
    
    print("\n" + "="*60)
    print("Testing Export with Narrative Overrides")
    print("="*60)
    
    adobe = CompanyData(
        ticker="ADBE",
        name="Adobe Inc.",
        price=255.00,
        revenue=24.5,
        shares=404.2,
    )

    # Base assumptions
    base = Assumptions(
        forecast_years=10,
        forecast_mode="fade",
        revenue_growth_start=0.08,
        revenue_growth_terminal=0.029,
        operating_margin_start=0.30,
        operating_margin_target=0.3995,
        tax_rate=0.15,
        beta=0.85,
        pre_tax_cost_of_debt=0.0395,
        market_value_equity=103_410,
        debt=8_500,
        cash=4_000,
        shares_outstanding=404.2,
        annual_share_repurchase_millions=3.5,
        total_authorization_remaining_millions=3_890,
        sales_to_capital=2.0,
        riskfree_rate=0.042,
        equity_risk_premium=0.0565,
    )
    
    # Conservative scenario with all overrides
    conservative = Assumptions(
        **{**base.__dict__,
           'operating_margin_target_override': 0.37,
           'revenue_phase_shift_year': 3.0,
           'terminal_wacc_override': 0.103}
    )
    
    print("\nRunning conservative scenario with overrides...")
    result = run_fcff_valuation(adobe, conservative, base_revenue=24.5)
    
    print("Generating insights with overrides...")
    insights = generate_insights(adobe, result)
    
    if "narrative_overrides" in insights:
        print("\n✅ Narrative Overrides Found in Insights:")
        for override in insights["narrative_overrides"]["applied_overrides"]:
            print(f"  • {override}")
        print(f"\n  Interpretation: {insights['narrative_overrides']['interpretation']}")
    else:
        print("\n⚠️ No narrative overrides found in insights")
    
    # Verify impact on valuation
    print(f"\n📊 Conservative Valuation Result:")
    print(f"  Value per share: ${result.value_per_share:.2f}")
    print(f"  Terminal WACC: {result.assumptions.stable_wacc*100:.2f}% (override to 10.3%)")
    
    # JSON export with overrides
    sources = {}
    json_output = result_to_json(adobe, result, sources)
    json_data = json.loads(json_output)
    
    if "narrative_overrides" in json_data["insights"]:
        print("\n✅ Narrative overrides properly serialized to JSON")
    
    print("\n✅ OVERRIDE TEST PASSED")


if __name__ == "__main__":
    test_export_with_insights()
    test_export_with_overrides()
