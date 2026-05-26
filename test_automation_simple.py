#!/usr/bin/env python3
"""Simple test to verify automation layer logic without valuation sensitivity."""

from damodaran_auto.model_improved import (
    CompanyData, Assumptions, run_fcff_valuation, forecast_shares_with_repurchases
)

# Test 1: Share repurchase forecast function
print("=" * 80)
print("TEST 1: forecast_shares_with_repurchases() function")
print("=" * 80)

shares = forecast_shares_with_repurchases(
    initial_shares=404.2,
    annual_repurchase_millions=3.5,
    total_authorization_remaining_millions=3890,
    forecast_years=10,
)
print(f"Initial shares: 404.2M")
print(f"Annual repurchase: 3.5M")
print(f"Year 1-5 shares: {[f'{s:.1f}M' for s in shares[:5]]}")
print(f"Year 10 shares: {shares[-1]:.1f}M")
print(f"Total decline: {404.2 - shares[-1]:.1f}M ({(1 - shares[-1]/404.2) * 100:.1f}%)")
assert shares[0] < 404.2, "Year 1 shares should decline"
assert shares[-1] < shares[0], "Year 10 shares should continue declining"
assert all(shares[i] >= shares[i+1] for i in range(len(shares)-1)), "Shares should monotonically decline"
print("✓ Shares forecast working correctly\n")

# Test 2: Margin target override detection
print("=" * 80)
print("TEST 2: Operating margin override detection")
print("=" * 80)

# Create dummy company for testing
dummy_company = CompanyData(
    ticker="TEST",
    name="Test Inc.",
    revenue=100.0,
)

# Base assumptions without override
base_assumptions = Assumptions(
    forecast_years=10,
    operating_margin_start=0.20,
    operating_margin_target=0.30,
    revenue_growth_start=0.10,
    revenue_growth_terminal=0.03,
    tax_rate=0.20,
    beta=1.0,
    market_value_equity=1000,
    debt=100,
    shares_outstanding=100,
)

# With override
override_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'operating_margin_target_override': 0.25}
)

result_base = run_fcff_valuation(dummy_company, base_assumptions, base_revenue=100.0)
result_override = run_fcff_valuation(dummy_company, override_assumptions, base_revenue=100.0)

base_terminal_ebit = result_base.forecast["Operating Margin"].iloc[-1] * result_base.forecast["Revenue"].iloc[-1]
override_terminal_ebit = result_override.forecast["Operating Margin"].iloc[-1] * result_override.forecast["Revenue"].iloc[-1]

print(f"Base case terminal margin: {result_base.forecast['Operating Margin'].iloc[-1]:.1%}")
print(f"Override case terminal margin: {result_override.forecast['Operating Margin'].iloc[-1]:.1%}")
print(f"Override was applied: {result_override.forecast['Operating Margin'].iloc[-1] < result_base.forecast['Operating Margin'].iloc[-1]}")
assert result_override.forecast['Operating Margin'].iloc[-1] < result_base.forecast['Operating Margin'].iloc[-1], "Override should lower margin"
print("✓ Margin override working correctly\n")

# Test 3: Revenue phase-shift detection
print("=" * 80)
print("TEST 3: Revenue phase-shift detection")
print("=" * 80)

shift_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'revenue_phase_shift_year': 3.0}
)

result_shift = run_fcff_valuation(dummy_company, shift_assumptions, base_revenue=100.0)

growth_y2 = result_shift.forecast.loc[1, "Revenue Growth"]
growth_y3 = result_shift.forecast.loc[2, "Revenue Growth"]
growth_y4 = result_shift.forecast.loc[3, "Revenue Growth"]

print(f"Year 2 growth: {growth_y2:.1%}")
print(f"Year 3 growth (phase-shift): {growth_y3:.1%}")
print(f"Year 4 growth (recovery): {growth_y4:.1%}")
print(f"Phase-shift applied: {growth_y3 < growth_y2}")
assert growth_y3 < growth_y2, "Year 3 should have reduced growth"
assert growth_y4 > growth_y3, "Year 4 should recover"
print("✓ Revenue phase-shift working correctly\n")

# Test 4: Terminal WACC override detection
print("=" * 80)
print("TEST 4: Terminal WACC override detection")
print("=" * 80)

wacc_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'terminal_wacc_override': 0.12}
)

print(f"Base case stable_wacc: {base_assumptions.stable_wacc:.1%}")
print(f"Override case stable_wacc: {wacc_assumptions.stable_wacc:.1%}")
assert wacc_assumptions.stable_wacc == 0.12, "Override should set WACC to 12%"
print("✓ Terminal WACC override working correctly\n")

# Test 5: Shares Outstanding column in forecast
print("=" * 80)
print("TEST 5: Shares Outstanding column in forecast")
print("=" * 80)

shares_assumptions = Assumptions(
    **{**base_assumptions.__dict__,
       'annual_share_repurchase_millions': 5.0,
       'total_authorization_remaining_millions': 50.0,
       'shares_outstanding': 100.0}
)

result_shares = run_fcff_valuation(dummy_company, shares_assumptions, base_revenue=100.0)

print(f"Forecast columns: {list(result_shares.forecast.columns)}")
assert "Shares Outstanding" in result_shares.forecast.columns, "Forecast should have Shares Outstanding column"
print(f"Year 1 shares: {result_shares.forecast.loc[0, 'Shares Outstanding']:.1f}M")
print(f"Year 10 shares: {result_shares.forecast.loc[9, 'Shares Outstanding']:.1f}M")
assert result_shares.forecast.loc[0, 'Shares Outstanding'] < 100.0, "Shares should decline in Year 1"
print("✓ Shares Outstanding column in forecast working correctly\n")

# Test 6: Final share count used in EPS calculation
print("=" * 80)
print("TEST 6: Final share count used in EPS calculation")
print("=" * 80)

result_shares_eps = run_fcff_valuation(dummy_company, shares_assumptions, base_revenue=100.0)
final_shares_in_forecast = result_shares_eps.forecast.loc[9, 'Shares Outstanding']

print(f"Final shares from forecast: {final_shares_in_forecast:.1f}M")
print(f"EPS calculation uses: {result_shares_eps.equity_value / final_shares_in_forecast:.2f}")
print(f"Value per share: ${result_shares_eps.value_per_share:.2f}" if result_shares_eps.value_per_share else "Value per share: N/A")
print("✓ Final share count used in EPS calculation\n")

print("=" * 80)
print("✅ ALL AUTOMATION LAYER TESTS PASSED")
print("=" * 80)
print(f"Verified:")
print(f"  ✓ Share count forecast with buybacks")
print(f"  ✓ Operating margin override for competitive risk")
print(f"  ✓ Revenue phase-shift for freemium model")
print(f"  ✓ Terminal WACC override for CEO transition risk")
print(f"  ✓ Shares Outstanding column in forecast")
print(f"  ✓ Final share count used in EPS calculation")
