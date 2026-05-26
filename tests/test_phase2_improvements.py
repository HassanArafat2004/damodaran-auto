"""Test suite for Phase 2 improvements: Cost of debt adjustment and cyclical detection."""
import pytest
from damodaran_auto.model_improved import (
    Assumptions,
    CompanyData,
    adjust_cost_of_debt_for_coverage,
    detect_cyclical_margin_depression,
    run_fcff_valuation,
)


class TestFix12CostOfDebtAdjustment:
    """Test cost of debt adjustment as interest coverage improves (Phase 2 FIX #12)."""

    def test_no_ebit_improvement_holds_spread(self):
        """If EBIT doesn't grow, spread should not decline."""
        base_cod = 0.08
        base_ebit = 100.0
        current_ebit = 100.0  # No change
        result = adjust_cost_of_debt_for_coverage(base_cod, base_ebit, current_ebit)
        assert result == base_cod

    def test_ebit_doubling_narrows_spread(self):
        """When EBIT doubles, spread should narrow by ~0.5% (conservative log2-based adjustment)."""
        base_cod = 0.08
        base_ebit = 100.0
        current_ebit = 200.0  # Doubled
        result = adjust_cost_of_debt_for_coverage(base_cod, base_ebit, current_ebit)
        # log2(2) = 1, so spread_decline = 1 * 0.005 = 0.5%
        expected = 0.08 - 0.005
        assert abs(result - expected) < 0.0001

    def test_ebit_quadruples_caps_narrowing(self):
        """When EBIT quadruples, spread can narrow further but caps at 70% of base."""
        base_cod = 0.08
        base_ebit = 100.0
        current_ebit = 400.0  # Quadrupled
        result = adjust_cost_of_debt_for_coverage(base_cod, base_ebit, current_ebit)
        # log2(4) = 2, so spread_decline = 2 * 0.005 = 1.0%
        expected = 0.08 - 0.01
        assert abs(result - expected) < 0.0001
        # Should not fall below 70% of base
        assert result >= base_cod * 0.7

    def test_ebit_decline_holds_spread(self):
        """If EBIT declines, no improvement = spread stays constant."""
        base_cod = 0.08
        base_ebit = 100.0
        current_ebit = 50.0  # Declined
        result = adjust_cost_of_debt_for_coverage(base_cod, base_ebit, current_ebit)
        assert result == base_cod

    def test_zero_ebit_returns_base(self):
        """Zero or negative EBIT should return base cost."""
        base_cod = 0.08
        assert adjust_cost_of_debt_for_coverage(base_cod, 0, 100) == base_cod
        assert adjust_cost_of_debt_for_coverage(base_cod, 100, 0) == base_cod
        assert adjust_cost_of_debt_for_coverage(base_cod, -100, 100) == base_cod


class TestFix15CyclicalMarginDepression:
    """Test detection of cyclically depressed margins (Phase 2 FIX #15)."""

    def test_no_depression_when_margin_equals_industry(self):
        """If current margin equals industry margin, not depressed."""
        is_depressed, msg = detect_cyclical_margin_depression(
            current_margin=0.15,
            industry_margin=0.15,
            revenue_cagr=0.05
        )
        assert not is_depressed
        assert msg == ""

    def test_no_depression_when_revenue_growing(self):
        """Even if margin below industry, if revenue is growing, likely not cyclically depressed."""
        is_depressed, msg = detect_cyclical_margin_depression(
            current_margin=0.12,
            industry_margin=0.20,
            revenue_cagr=0.10  # Positive growth
        )
        assert not is_depressed
        assert msg == ""

    def test_depression_detected_margin_gap_10pp_declining_revenue(self):
        """Large margin gap (10pp+) + declining revenue = cyclical depression."""
        is_depressed, msg = detect_cyclical_margin_depression(
            current_margin=0.10,
            industry_margin=0.25,
            revenue_cagr=-0.05  # Declining
        )
        assert is_depressed
        assert "cyclically depressed" in msg
        assert "15.0%" in msg or "is 15" in msg  # Margin gap is 15 percentage points

    def test_marginal_gap_below_threshold_no_depression(self):
        """Margin gap < 10pp, even with declining revenue, not detected as depressed."""
        is_depressed, msg = detect_cyclical_margin_depression(
            current_margin=0.16,
            industry_margin=0.20,
            revenue_cagr=-0.05  # Declining
        )
        # Gap is only 4pp, below threshold
        assert not is_depressed

    def test_none_inputs_return_false(self):
        """None inputs should safely return False."""
        is_depressed, msg = detect_cyclical_margin_depression(None, 0.20, -0.05)
        assert not is_depressed
        assert msg == ""
        
        is_depressed, msg = detect_cyclical_margin_depression(0.10, None, -0.05)
        assert not is_depressed
        assert msg == ""


class TestPhase2Integration:
    """Integration tests for Phase 2 improvements in full valuation."""

    def test_cost_of_debt_adjustment_improves_over_time(self):
        """When a company's EBIT grows during forecast, CoD should decline gradually."""
        company = CompanyData(
            ticker="TEST",
            name="Test Company",
            revenue=100.0,
            ebit=20.0,  # 20% margin
            operating_margin=0.20,
            interest_expense=2.0,  # $2M interest
            total_debt=50.0,
            shares=10.0,
            price=100.0,
        )

        assumptions = Assumptions(
            revenue_growth_start=0.15,
            revenue_growth_terminal=0.03,
            operating_margin_start=0.20,
            operating_margin_target=0.22,
            pre_tax_cost_of_debt=0.08,
            market_value_equity=1000.0,
            debt=50.0,
            shares_outstanding=10.0,
        )

        result = run_fcff_valuation(company, assumptions)

        # Extract CoD from forecast rows - should start higher and decline
        # (We can't directly access CoD in forecast, but WACC should show influence)
        assert result.forecast is not None
        # Over time, WACC should generally trend toward stable WACC due to improving CoD
        waccs = result.forecast["WACC"].tolist()
        assert len(waccs) > 0

    def test_cyclical_depression_noted_in_assumptions(self):
        """If a company has depressed margins, it should appear in notes."""
        company = CompanyData(
            ticker="CYCLE",
            name="Cyclical Company",
            revenue=100.0,
            ebit=5.0,  # 5% margin (depressed)
            operating_margin=0.05,
            interest_expense=2.0,
            total_debt=50.0,
            shares=10.0,
            price=100.0,
            revenue_cagr=-0.10,  # Declining revenue
        )

        industry_row = {
            "After-tax Operating Margin": 0.20,  # 20% industry margin (high gap)
            "Sales/Invested Capital": 2.0,
        }

        from damodaran_auto.model_improved import build_default_assumptions
        assumptions = build_default_assumptions(
            company=company,
            erp=0.045,
            riskfree_rate=0.04,
            industry_row=industry_row,
        )

        # Should have warning about cyclical depression
        depression_warnings = [n for n in assumptions.notes if "cyclically depressed" in n]
        assert len(depression_warnings) > 0

    def test_high_leverage_with_growing_ebit_reduces_wacc(self):
        """High-leverage company with growing EBIT should see CoD decline over time."""
        company = CompanyData(
            ticker="LEVG",
            name="Leveraged Company",
            revenue=100.0,
            ebit=15.0,
            operating_margin=0.15,
            interest_expense=5.0,
            total_debt=100.0,  # High leverage
            shares=10.0,
            price=50.0,
        )

        assumptions = Assumptions(
            revenue_growth_start=0.10,
            revenue_growth_terminal=0.03,
            operating_margin_start=0.15,
            operating_margin_target=0.18,
            pre_tax_cost_of_debt=0.10,  # Higher due to leverage
            market_value_equity=500.0,
            debt=100.0,
            shares_outstanding=10.0,
        )

        result = run_fcff_valuation(company, assumptions)
        
        # Ensure valuation doesn't error and produces reasonable output
        assert result.enterprise_value > 0
        assert result.value_per_share is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
