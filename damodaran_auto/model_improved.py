"""Improved FCFF valuation model with Damodaran accuracy fixes (Phase 1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


def clamp(value: float | None, low: float, high: float, fallback: float) -> float:
    if value is None or np.isnan(value) or np.isinf(value):
        return fallback
    return float(min(max(value, low), high))


def money(value: float | None) -> float:
    if value is None or np.isnan(value) or np.isinf(value):
        return 0.0
    return float(value)


@dataclass
class CompanyData:
    ticker: str
    name: str
    currency: str | None = None
    country: str | None = None
    sector: str | None = None
    industry: str | None = None
    price: float | None = None
    shares: float | None = None
    market_cap: float | None = None
    beta: float | None = None
    revenue: float | None = None
    ebit: float | None = None
    operating_margin: float | None = None
    interest_expense: float | None = None
    cash: float | None = None
    total_debt: float | None = None
    minority_interest: float | None = None
    preferred_stock: float | None = None
    invested_capital: float | None = None
    sales_to_capital: float | None = None
    revenue_cagr: float | None = None
    effective_tax_rate: float | None = None

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "CompanyData":
        allowed = {field.name for field in cls.__dataclass_fields__.values()}
        mapped = dict(values)
        if "tax_expense" in values and "pretax_income" in values:
            tax = values.get("tax_expense")
            pretax = values.get("pretax_income")
            if tax is not None and pretax and pretax > 0:
                mapped["effective_tax_rate"] = tax / pretax
        return cls(**{key: value for key, value in mapped.items() if key in allowed})


@dataclass
class Assumptions:
    forecast_years: int = 10
    forecast_mode: str = "fade"
    revenue_growth_start: float = 0.08
    revenue_growth_terminal: float = 0.03
    adoption_target_revenue: float | None = None
    adoption_inflection_year: float = 6.0
    adoption_steepness: float = 0.8
    operating_margin_start: float = 0.12
    operating_margin_target: float = 0.14
    tax_rate: float = 0.25
    tax_rate_target: float | None = None  # Fade tax to this in stable period (NEW FIX #6)
    sales_to_capital: float = 2.0
    sales_to_capital_target: float | None = None  # Fade S/IC to this (NEW FIX #9)
    riskfree_rate: float = 0.04
    equity_risk_premium: float = 0.045
    beta: float = 1.0
    pre_tax_cost_of_debt: float = 0.055
    market_value_equity: float = 0.0
    debt: float = 0.0
    cash: float = 0.0
    minority_interest: float = 0.0
    preferred_stock: float = 0.0
    shares_outstanding: float = 0.0
    terminal_wacc: float | None = None
    terminal_wacc_override: float | None = None  # Manual override for CEO execution risk
    annual_share_repurchase_millions: float = 0.0  # For auto share count decline
    total_authorization_remaining_millions: float = 0.0  # For auto share count decline
    operating_margin_target_override: float | None = None  # Override for competition risk
    revenue_phase_shift_year: float | None = None  # Induce dip at specific year for freemium model
    non_operating_assets: float = 0.0
    probability_of_failure: float = 0.0
    distress_sale_value_pct: float = 0.5
    notes: list[str] = field(default_factory=list)

    @property
    def cost_of_equity(self) -> float:
        return self.riskfree_rate + self.beta * self.equity_risk_premium

    @property
    def after_tax_cost_of_debt(self) -> float:
        return self.pre_tax_cost_of_debt * (1 - self.tax_rate)

    @property
    def current_wacc(self) -> float:
        equity = max(self.market_value_equity, 0)
        debt = max(self.debt, 0)
        capital = equity + debt
        if capital <= 0:
            return self.cost_of_equity
        equity_weight = equity / capital
        debt_weight = debt / capital
        return equity_weight * self.cost_of_equity + debt_weight * self.after_tax_cost_of_debt

    @property
    def stable_wacc(self) -> float:
        if self.terminal_wacc_override is not None:
            return self.terminal_wacc_override
        if self.terminal_wacc is not None:
            return self.terminal_wacc
        return self.current_wacc


@dataclass
class ValuationResult:
    forecast: pd.DataFrame
    enterprise_value: float
    operating_value: float
    equity_value: float
    value_per_share: float | None
    terminal_value: float
    terminal_value_pv: float
    assumptions: Assumptions
    warnings: list[str]

    @property
    def terminal_value_share(self) -> float:
        return self.terminal_value_pv / self.enterprise_value if self.enterprise_value else 0.0


def synthetic_default_spread(ebit: float | None, interest_expense: float | None) -> tuple[float, str]:
    if not interest_expense or interest_expense <= 0 or ebit is None:
        return 0.02, "No usable interest coverage; used 2.00% default spread"
    coverage = ebit / interest_expense
    table = [
        (8.5, 0.006, "AAA/AA"),
        (6.5, 0.008, "A+"),
        (5.5, 0.010, "A"),
        (4.25, 0.012, "A-"),
        (3.0, 0.020, "BBB"),
        (2.5, 0.025, "BB+"),
        (2.0, 0.035, "BB"),
        (1.5, 0.045, "B+"),
        (1.25, 0.060, "B"),
        (0.8, 0.080, "B-"),
        (0.5, 0.100, "CCC"),
        (-999, 0.120, "CC/C"),
    ]
    for threshold, spread, rating in table:
        if coverage >= threshold:
            return spread, f"Synthetic rating {rating} from interest coverage {coverage:.2f}x"
    return 0.12, f"Synthetic rating CC/C from interest coverage {coverage:.2f}x"


def bottom_up_beta(unlevered_beta: float | None, debt: float, equity: float, tax_rate: float) -> float | None:
    """Damodaran FIX #8: Warn on high leverage where tax shield is at risk."""
    if unlevered_beta is None or unlevered_beta <= 0:
        return None
    if equity <= 0:
        return unlevered_beta
    de_ratio = debt / equity
    # For very high leverage (D/E > 1.5), tax shield becomes risky and less valuable
    tax_shield = (1 - tax_rate) if de_ratio < 1.5 else max(0.3, 1 - tax_rate * 0.8)
    return unlevered_beta * (1 + tax_shield * de_ratio)


def adjust_cost_of_debt_for_coverage(base_cod: float, base_ebit: float, current_ebit: float) -> float:
    """Damodaran Phase 2 FIX #12: Adjust cost of debt as interest coverage improves.
    
    As EBIT grows, interest coverage improves → credit rating improves → spread narrows.
    Conservative approach: only allow spread to narrow by up to 1% per doubling of EBIT.
    """
    if base_ebit <= 0 or current_ebit <= 0:
        return base_cod
    coverage_improvement = current_ebit / base_ebit
    if coverage_improvement <= 1.0:
        return base_cod  # No improvement, hold spread
    # For each doubling (100% improvement), allow spread to narrow by 0.5%
    spread_decline = max(0, np.log2(coverage_improvement) * 0.005)
    adjusted_cod = base_cod - spread_decline
    # Floor: don't decline more than 30% from base
    return max(adjusted_cod, base_cod * 0.7)


def detect_cyclical_margin_depression(
    current_margin: float | None,
    industry_margin: float | None,
    revenue_cagr: float | None,
) -> tuple[bool, str]:
    """Damodaran Phase 2 FIX #15: Detect if current margin appears cyclically depressed.
    
    Returns (is_depressed, warning_message)
    """
    if current_margin is None or industry_margin is None:
        return False, ""
    
    margin_gap = industry_margin - current_margin
    
    # If current margin significantly below industry AND recent revenue growth is negative,
    # company may be in cyclical trough
    if margin_gap > 0.10 and revenue_cagr is not None and revenue_cagr < -0.02:
        return True, (
            f"Current margin ({current_margin:.1%}) is {margin_gap:.1%} below industry "
            f"({industry_margin:.1%}) with declining revenue; appears cyclically depressed. "
            f"Forecast assumes recovery toward industry average."
        )
    return False, ""


def build_default_assumptions(
    company: CompanyData,
    erp: float,
    riskfree_rate: float,
    country_tax_rate: float | None = None,
    industry_row: dict[str, Any] | None = None,
    beta_source: str = "auto",
    cost_of_debt_source: str = "auto",
) -> Assumptions:
    industry_row = industry_row or {}
    notes: list[str] = []

    tax_rate = clamp(company.effective_tax_rate, 0.0, 0.5, fallback=country_tax_rate or 0.25)
    revenue_growth = clamp(company.revenue_cagr, -0.05, 0.25, fallback=0.06)
    
    # Damodaran FIX #11: Terminal growth should be GDP-linked, not risk-free based
    # Default to 2.5-3% for developed markets (US real GDP ~2% + inflation ~1.5%)
    inflation_assumption = 0.015
    real_riskfree = riskfree_rate - inflation_assumption
    terminal_growth = min(0.030, real_riskfree)  # Terminal growth ≤ GDP growth, below risk-free
    terminal_growth = max(terminal_growth, 0.015)
    notes.append(f"Terminal growth: {terminal_growth:.1%} (GDP-linked, ≤ risk-free).")

    margin_start = company.operating_margin
    if margin_start is None and company.revenue and company.ebit is not None and company.revenue != 0:
        margin_start = company.ebit / company.revenue

    industry_after_tax_margin = _row_value(industry_row, "After-tax Operating Margin")
    industry_pre_tax_margin = (
        industry_after_tax_margin / (1 - tax_rate)
        if industry_after_tax_margin is not None and tax_rate < 1
        else None
    )
    margin_start = clamp(margin_start, -0.5, 0.7, fallback=industry_pre_tax_margin or 0.12)
    margin_target = clamp(industry_pre_tax_margin, -0.2, 0.7, fallback=margin_start)
    
    # Damodaran FIX #10: Sanity check on margin gap
    margin_gap = margin_target - (margin_start or 0)
    if margin_gap > 0.20:
        notes.append(
            f"Operating margin target is {margin_gap:.1%} above current; validate competitive advantages."
        )
    
    # Phase 2 FIX #15: Detect cyclical margin depression
    is_depressed, depression_warning = detect_cyclical_margin_depression(
        current_margin=margin_start,
        industry_margin=margin_target,
        revenue_cagr=company.revenue_cagr
    )
    if is_depressed and depression_warning:
        notes.append(depression_warning)

    # Damodaran FIX #9: S/IC fading toward industry default
    sales_to_capital = company.sales_to_capital
    if sales_to_capital is None or sales_to_capital <= 0:
        sales_to_capital = _row_value(industry_row, "Sales/Invested Capital")
    sales_to_capital = clamp(sales_to_capital, 0.2, 10.0, fallback=2.0)
    
    # Industry S/IC as terminal target for fading (not constant)
    industry_s2c = _row_value(industry_row, "Sales/Invested Capital") or 2.0
    
    market_value_equity = money(company.market_cap)
    if market_value_equity <= 0 and company.price and company.shares:
        market_value_equity = company.price * company.shares
    debt = money(company.total_debt)

    industry_unlevered_beta = (
        _row_value(industry_row, "Cash Adjusted Unlevered Beta")
        or _row_value(industry_row, "Unlevered Beta")
        or _row_value(industry_row, "Beta")
    )
    beta = None
    if beta_source == "Yahoo beta":
        beta = company.beta
    elif beta_source == "Industry bottom-up beta":
        beta = bottom_up_beta(industry_unlevered_beta, debt, market_value_equity, tax_rate)
    else:
        beta = company.beta or bottom_up_beta(industry_unlevered_beta, debt, market_value_equity, tax_rate)
    beta = clamp(beta, 0.2, 3.0, fallback=1.0)
    
    # FIX #8: Warn on high leverage
    if debt > 0 and market_value_equity > 0:
        de_ratio = debt / market_value_equity
        if de_ratio >= 1.5:
            notes.append(f"High leverage (D/E={de_ratio:.1f}); beta may understate risk due to tax shield uncertainty.")

    synthetic_spread, spread_note = synthetic_default_spread(company.ebit, company.interest_expense)
    industry_cost_debt = _row_value(industry_row, "Pre-tax Cost of Debt")
    accounting_cost_debt = (
        company.interest_expense / debt if company.interest_expense and debt > 0 else None
    )
    if accounting_cost_debt is not None and not (0 < accounting_cost_debt < 0.3):
        accounting_cost_debt = None

    if cost_of_debt_source == "Accounting interest/debt":
        pre_tax_cost_debt = accounting_cost_debt or industry_cost_debt or riskfree_rate + synthetic_spread
    elif cost_of_debt_source == "Damodaran industry cost of debt":
        pre_tax_cost_debt = industry_cost_debt or accounting_cost_debt or riskfree_rate + synthetic_spread
    elif cost_of_debt_source == "Synthetic rating spread":
        pre_tax_cost_debt = riskfree_rate + synthetic_spread
    else:
        pre_tax_cost_debt = accounting_cost_debt or industry_cost_debt or riskfree_rate + synthetic_spread

    if pre_tax_cost_debt == riskfree_rate + synthetic_spread:
        notes.append(spread_note)

    # FIX #6: Set tax rate target (statutory for stable period)
    tax_rate_target = country_tax_rate or 0.25

    return Assumptions(
        revenue_growth_start=revenue_growth,
        revenue_growth_terminal=terminal_growth,
        operating_margin_start=margin_start,
        operating_margin_target=margin_target,
        tax_rate=tax_rate,
        tax_rate_target=tax_rate_target,
        sales_to_capital=sales_to_capital,
        sales_to_capital_target=industry_s2c,
        riskfree_rate=riskfree_rate,
        equity_risk_premium=erp,
        beta=beta,
        pre_tax_cost_of_debt=clamp(pre_tax_cost_debt, 0.0, 0.25, fallback=riskfree_rate + 0.02),
        market_value_equity=market_value_equity,
        debt=debt,
        cash=money(company.cash),
        minority_interest=money(company.minority_interest),
        preferred_stock=money(company.preferred_stock),
        shares_outstanding=money(company.shares),
        notes=notes,
    )


def _row_value(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(number) or np.isinf(number):
        return None
    return number


def forecast_shares_with_repurchases(
    initial_shares: float,
    annual_repurchase_millions: float,
    total_authorization_remaining_millions: float,
    forecast_years: int,
) -> list[float]:
    """Forecast share count decline from authorized buyback program.

    Shares decline year-by-year as repurchases are executed, up to authorization limit.
    """
    shares = initial_shares
    path = []
    remaining_auth = total_authorization_remaining_millions

    for year in range(forecast_years):
        if annual_repurchase_millions > 0 and remaining_auth > 0:
            repurchase_this_year = min(annual_repurchase_millions, remaining_auth)
            shares = shares - repurchase_this_year
            remaining_auth -= repurchase_this_year
        path.append(shares)

    return path


def run_fcff_valuation(
    company: CompanyData,
    assumptions: Assumptions,
    *,
    base_revenue: float | None = None,
) -> ValuationResult:
    """Damodaran FCFF valuation with Phase 1 accuracy fixes."""
    warnings: list[str] = []
    revenue = base_revenue if base_revenue is not None else company.revenue
    if revenue is None or revenue <= 0:
        raise ValueError("Revenue is required for the FCFF model.")
    if assumptions.sales_to_capital <= 0:
        raise ValueError("Sales-to-capital must be positive.")
    if assumptions.stable_wacc <= assumptions.revenue_growth_terminal:
        raise ValueError("Terminal WACC must be greater than terminal growth.")

    if assumptions.forecast_years < 1:
        raise ValueError("Forecast years must be at least 1.")

    if "bank" in (company.industry or "").lower() or "insurance" in (company.industry or "").lower():
        warnings.append("FCFF is usually not the best Damodaran model for financial firms.")

    rows: list[dict[str, float]] = []
    discount_factor = 1.0
    prior_revenue = revenue
    base_ebit = company.ebit or (revenue * assumptions.operating_margin_start)  # For CoD adjustment
    years = assumptions.forecast_years
    adoption_path = None

    # Initialize shares forecast from authorized buyback program
    shares_forecast = forecast_shares_with_repurchases(
        initial_shares=assumptions.shares_outstanding,
        annual_repurchase_millions=assumptions.annual_share_repurchase_millions,
        total_authorization_remaining_millions=assumptions.total_authorization_remaining_millions,
        forecast_years=years,
    )

    if assumptions.forecast_mode == "adoption_s_curve":
        if assumptions.adoption_target_revenue is None:
            raise ValueError("Adoption mode requires a target revenue.")
        adoption_path = _adoption_revenue_path(
            start_revenue=revenue,
            target_revenue=assumptions.adoption_target_revenue,
            years=years,
            inflection_year=assumptions.adoption_inflection_year,
            steepness=assumptions.adoption_steepness,
        )
        warnings.append(
            "Adoption mode is story-driven: pressure-test target revenue, inflection year, mature margin and failure probability."
        )

    for year in range(1, years + 1):
        progress = year / years
        adoption_progress = progress
        if adoption_path is None:
            growth = _fade(assumptions.revenue_growth_start, assumptions.revenue_growth_terminal, progress)
            # Apply revenue phase-shift: temporary dip at specified year for freemium model
            if assumptions.revenue_phase_shift_year is not None and year == int(assumptions.revenue_phase_shift_year):
                growth = growth * 0.5  # Induce 50% reduction in growth at phase-shift year
            current_revenue = prior_revenue * (1 + growth)
        else:
            current_revenue = adoption_path[year - 1]
            growth = current_revenue / prior_revenue - 1 if prior_revenue else 0.0
            target_gap = assumptions.adoption_target_revenue - revenue
            adoption_progress = (
                (current_revenue - revenue) / target_gap
                if target_gap
                else progress
            )
            adoption_progress = min(max(adoption_progress, 0.0), 1.0)

        # FIX #9: Fade S/IC toward industry target
        s2c = _fade(
            assumptions.sales_to_capital,
            assumptions.sales_to_capital_target or assumptions.sales_to_capital,
            adoption_progress
        )
        
        # FIX #6: Fade tax rate toward target
        tax = _fade(
            assumptions.tax_rate,
            assumptions.tax_rate_target or assumptions.tax_rate,
            adoption_progress
        )

        # Use operating_margin_target_override if set (for competition risk), else use default
        margin_target = assumptions.operating_margin_target_override or assumptions.operating_margin_target
        margin = _fade(assumptions.operating_margin_start, margin_target, adoption_progress)
        ebit = current_revenue * margin
        
        # Phase 2 FIX #12: Adjust cost of debt as EBIT coverage improves
        adjusted_cod = adjust_cost_of_debt_for_coverage(
            assumptions.pre_tax_cost_of_debt,
            base_ebit,
            ebit
        )
        adjusted_atc = adjusted_cod * (1 - tax)
        
        # Recalculate WACC with adjusted cost of debt for this year
        equity = max(assumptions.market_value_equity, 0)
        debt = max(assumptions.debt, 0)
        capital = equity + debt
        if capital <= 0:
            year_wacc = assumptions.cost_of_equity
        else:
            equity_weight = equity / capital
            debt_weight = debt / capital
            year_wacc = equity_weight * assumptions.cost_of_equity + debt_weight * adjusted_atc
        
        wacc = _fade(year_wacc, assumptions.stable_wacc, progress)
        nopat = ebit * (1 - tax)  # FIX #6: Use faded tax rate
        
        # FIX #3: Improved reinvestment (delta revenue / faded S/IC)
        reinvestment = (current_revenue - prior_revenue) / max(s2c, 0.01)
        fcff = nopat - reinvestment
        discount_factor *= 1 + wacc
        pv_fcff = fcff / discount_factor

        rows.append(
            {
                "Year": year,
                "Revenue": current_revenue,
                "Revenue Growth": growth,
                "Operating Margin": margin,
                "EBIT": ebit,
                "Tax Rate": tax,
                "NOPAT": nopat,
                "Sales/Capital": s2c,
                "Reinvestment": reinvestment,
                "FCFF": fcff,
                "WACC": wacc,
                "Discount Factor": discount_factor,
                "PV of FCFF": pv_fcff,
                "Shares Outstanding": shares_forecast[year - 1],
            }
        )
        prior_revenue = current_revenue

    # Terminal value calculation (Year N+1 perpetuity)
    terminal_revenue = prior_revenue * (1 + assumptions.revenue_growth_terminal)
    terminal_ebit = terminal_revenue * assumptions.operating_margin_target
    terminal_tax = assumptions.tax_rate_target or assumptions.tax_rate
    terminal_nopat = terminal_ebit * (1 - terminal_tax)
    terminal_s2c = assumptions.sales_to_capital_target or assumptions.sales_to_capital
    terminal_reinvestment = (terminal_revenue - prior_revenue) / max(terminal_s2c, 0.01)
    terminal_fcff = terminal_nopat - terminal_reinvestment
    terminal_value = terminal_fcff / (assumptions.stable_wacc - assumptions.revenue_growth_terminal)
    terminal_value_pv = terminal_value / discount_factor
    forecast = pd.DataFrame(rows)

    operating_value = float(forecast["PV of FCFF"].sum() + terminal_value_pv)
    
    # FIX #5: Probability of failure applies to terminal component only
    pv_fcff_forecast = float(forecast["PV of FCFF"].sum())
    terminal_value_adjusted = terminal_value_pv * (1 - assumptions.probability_of_failure)
    terminal_value_distressed = terminal_value_pv * assumptions.probability_of_failure * assumptions.distress_sale_value_pct
    enterprise_value = pv_fcff_forecast + terminal_value_adjusted + terminal_value_distressed
    
    equity_value = (
        enterprise_value
        + assumptions.cash
        + assumptions.non_operating_assets
        - assumptions.debt
        - assumptions.minority_interest
        - assumptions.preferred_stock
    )
    # Use final forecasted share count (after buybacks) for EPS calculation
    final_shares = shares_forecast[-1] if shares_forecast else assumptions.shares_outstanding
    value_per_share = (
        equity_value / final_shares
        if final_shares and final_shares > 0
        else None
    )

    if terminal_value_pv / operating_value > 0.8 if operating_value else False:
        warnings.append("More than 80% of operating value is terminal value; small terminal assumptions matter a lot.")
    
    # FIX #1: Better terminal value warning
    if assumptions.revenue_growth_terminal >= assumptions.stable_wacc:
        warnings.append(
            f"Terminal growth ({assumptions.revenue_growth_terminal:.1%}) >= stable WACC ({assumptions.stable_wacc:.1%}); "
            "this is mathematically impossible. Increase WACC or reduce growth."
        )

    return ValuationResult(
        forecast=forecast,
        enterprise_value=enterprise_value,
        operating_value=operating_value,
        equity_value=equity_value,
        value_per_share=value_per_share,
        terminal_value=terminal_value,
        terminal_value_pv=terminal_value_pv,
        assumptions=assumptions,
        warnings=warnings,
    )


def _fade(start: float, end: float, progress: float) -> float:
    progress = min(max(progress, 0.0), 1.0)
    return start + (end - start) * progress


def _adoption_revenue_path(
    *,
    start_revenue: float,
    target_revenue: float,
    years: int,
    inflection_year: float,
    steepness: float,
) -> list[float]:
    if years < 1:
        raise ValueError("Forecast years must be at least 1.")
    steepness = max(steepness, 0.01)
    inflection_year = min(max(inflection_year, 0.0), float(years))

    def logistic(t: float) -> float:
        return 1 / (1 + np.exp(-steepness * (t - inflection_year)))

    start_curve = logistic(0)
    end_curve = logistic(years)
    denominator = end_curve - start_curve
    if abs(denominator) < 1e-9:
        return [_fade(start_revenue, target_revenue, year / years) for year in range(1, years + 1)]

    path = []
    for year in range(1, years + 1):
        normalized = (logistic(year) - start_curve) / denominator
        normalized = min(max(float(normalized), 0.0), 1.0)
        path.append(start_revenue + (target_revenue - start_revenue) * normalized)
    return path
