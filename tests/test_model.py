from damodaran_auto.model import Assumptions, CompanyData, bottom_up_beta, run_fcff_valuation


def test_bottom_up_beta_relevers():
    beta = bottom_up_beta(unlevered_beta=0.8, debt=25, equity=100, tax_rate=0.25)
    assert round(beta, 4) == 0.95


def test_fcff_model_produces_per_share_value():
    company = CompanyData(
        ticker="TEST",
        name="Test Co",
        revenue=1_000,
        shares=100,
        market_cap=1_000,
        total_debt=100,
        cash=50,
    )
    assumptions = Assumptions(
        forecast_years=5,
        revenue_growth_start=0.08,
        revenue_growth_terminal=0.03,
        operating_margin_start=0.12,
        operating_margin_target=0.15,
        tax_rate=0.25,
        sales_to_capital=2.0,
        riskfree_rate=0.04,
        equity_risk_premium=0.045,
        beta=1.1,
        pre_tax_cost_of_debt=0.06,
        market_value_equity=1_000,
        debt=100,
        cash=50,
        shares_outstanding=100,
        terminal_wacc=0.09,
    )
    result = run_fcff_valuation(company, assumptions)
    assert result.enterprise_value > 0
    assert result.value_per_share is not None
    assert len(result.forecast) == 5


def test_adoption_curve_reaches_target_revenue():
    company = CompanyData(ticker="YOUNG", name="Young Tech", revenue=100, shares=10, market_cap=500)
    assumptions = Assumptions(
        forecast_years=8,
        forecast_mode="adoption_s_curve",
        adoption_target_revenue=2_000,
        adoption_inflection_year=5,
        adoption_steepness=0.8,
        operating_margin_start=-0.5,
        operating_margin_target=0.22,
        tax_rate=0.25,
        sales_to_capital=1.5,
        riskfree_rate=0.04,
        equity_risk_premium=0.05,
        beta=1.8,
        pre_tax_cost_of_debt=0.08,
        market_value_equity=500,
        shares_outstanding=10,
        terminal_wacc=0.11,
        revenue_growth_terminal=0.03,
    )
    result = run_fcff_valuation(company, assumptions)
    assert round(result.forecast.iloc[-1]["Revenue"], 6) == 2_000
    assert result.forecast.iloc[0]["Revenue Growth"] > 0
    assert "story-driven" in result.warnings[0]
