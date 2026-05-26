#!/usr/bin/env python3
"""Test automation layer with fresh Adobe data (May 2026)."""

from damodaran_auto.model_improved import CompanyData, Assumptions, run_fcff_valuation

# Adobe data from May 2026 Investing.com Pro Research
adobe = CompanyData(
    ticker="ADBE",
    name="Adobe Inc.",
    price=255.00,
    revenue=24.5,  # LTM $24.5B
    ebit=24.5 * 0.3995,  # 39.95% operating margin
    operating_margin=0.3995,
    shares=404.2,  # LTM shares outstanding 404.2M
    beta=0.85,
    total_debt=8.5,  # Estimate
    cash=4.0,  # Estimate
    effective_tax_rate=0.15,
)

# Base assumptions (fade model, smooth 8% → 2.9%)
base_assumptions = Assumptions(
    forecast_years=10,
    forecast_mode="fade",
    revenue_growth_start=0.08,
    revenue_growth_terminal=0.029,  # GDP-linked per FIX #11
    operating_margin_start=0.30,  # Conservative entry margin
    operating_margin_target=0.3995,  # Target mature margin
    tax_rate=0.15,
    beta=0.85,
    pre_tax_cost_of_debt=0.0395,  # Improved from strong credit
    market_value_equity=103_410,  # 404.2M shares × $255
    debt=8_500,
    cash=4_000,
    shares_outstanding=404.2,
    # NEW: Automation fields
    annual_share_repurchase_millions=3.5,  # Conservative pace from $3.89B authorization
    total_authorization_remaining_millions=3_890,
)

print("=" * 80)
print("TEST 1: Base case with automated share count decline")
print("=" * 80)
result1 = run_fcff_valuation(adobe, base_assumptions, base_revenue=24.5)
print(f"Enterprise Value: ${result1.enterprise_value:,.0f}M")
print(f"Equity Value: ${result1.equity_value:,.0f}M")
print(f"Value Per Share (with declining shares): ${result1.value_per_share:.2f}")
print(f"Current Price: ${adobe.price}")
print(f"Upside/(Downside): {(result1.value_per_share / adobe.price - 1) * 100:.1f}%")
print(f"Share Count (Year 10): {result1.forecast['Shares Outstanding'].iloc[-1]:.1f}M")
print(f"\nForecast first 5 rows:\n{result1.forecast[['Year', 'Revenue', 'Shares Outstanding']].head()}")

print("\n" + "=" * 80)
print("TEST 2: With operating margin override (competitive pressure from Figma/Canva)")
print("=" * 80)
competitive_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'operating_margin_target_override': 0.37}  # Dial down to 37% (vs 39.95%)
)
result2 = run_fcff_valuation(adobe, competitive_assumptions, base_revenue=24.5)
print(f"Value Per Share (37% margin override): ${result2.value_per_share:.2f}")
print(f"Upside vs Current: {(result2.value_per_share / adobe.price - 1) * 100:.1f}%")
print(f"Impact from margin compression: ${result1.value_per_share - result2.value_per_share:.2f}/share")

print("\n" + "=" * 80)
print("TEST 3: With revenue phase-shift (freemium funnel dip at Year 3)")
print("=" * 80)
phase_shift_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'revenue_phase_shift_year': 3.0}  # Dip at Year 3
)
result3 = run_fcff_valuation(adobe, phase_shift_assumptions, base_revenue=24.5)
print(f"Value Per Share (with phase-shift): ${result3.value_per_share:.2f}")
print(f"\nRevenue path with phase-shift (Years 1-5):\n{result3.forecast[['Year', 'Revenue', 'Revenue Growth']].head()}")

print("\n" + "=" * 80)
print("TEST 4: With terminal WACC override (CEO execution risk)")
print("=" * 80)
ceo_risk_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'terminal_wacc_override': 0.103}  # Lift WACC to 10.3% for CEO transition risk
)
result4 = run_fcff_valuation(adobe, ceo_risk_assumptions, base_revenue=24.5)
print(f"Value Per Share (CEO transition risk): ${result4.value_per_share:.2f}")
print(f"Terminal WACC: {ceo_risk_assumptions.stable_wacc:.1%}")
print(f"Impact from execution risk: ${result1.value_per_share - result4.value_per_share:.2f}/share")

print("\n" + "=" * 80)
print("TEST 5: All overrides combined (conservative scenario)")
print("=" * 80)
conservative_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'operating_margin_target_override': 0.37,  # Competitive pressure
       'revenue_phase_shift_year': 3.0,  # Freemium dip
       'terminal_wacc_override': 0.103}  # CEO risk
)
result5 = run_fcff_valuation(adobe, conservative_assumptions, base_revenue=24.5)
print(f"Value Per Share (conservative): ${result5.value_per_share:.2f}")
print(f"Upside/(Downside): {(result5.value_per_share / adobe.price - 1) * 100:.1f}%")
print(f"Margin of Safety: {(1 - adobe.price / result5.value_per_share) * 100:.1f}%" if result5.value_per_share > adobe.price else f"Price Premium: {(adobe.price / result5.value_per_share - 1) * 100:.1f}%")

print("\n" + "=" * 80)
print("SUMMARY: Automation + Override Architecture")
print("=" * 80)
print(f"Base (auto share decline): ${result1.value_per_share:.2f}")
print(f"  - Margin override: ${result2.value_per_share:.2f} (impact: -${result1.value_per_share - result2.value_per_share:.2f})")
print(f"  - Phase-shift: ${result3.value_per_share:.2f}")
print(f"  - WACC override: ${result4.value_per_share:.2f} (impact: -${result1.value_per_share - result4.value_per_share:.2f})")
print(f"  - All combined: ${result5.value_per_share:.2f}")
print(f"\nShare count automation verified: {base_assumptions.shares_outstanding:.1f}M → {result1.forecast['Shares Outstanding'].iloc[-1]:.1f}M over 10 years")
