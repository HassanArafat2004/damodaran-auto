from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from damodaran_auto.data_sources import (
    DAMODARAN_BETAS_URL,
    DAMODARAN_CAPEX_URL,
    DAMODARAN_COUNTRY_PREMIA_URL,
    DAMODARAN_MARGIN_ROIC_URL,
    DAMODARAN_MONTHLY_ERP_URL,
    DAMODARAN_WACC_URL,
    fetch_company_data,
    latest_treasury_from_yahoo,
    load_country_premia,
    load_industry_dataset,
    load_monthly_erp,
    match_industry,
    pick_row,
)
from damodaran_auto.export import result_to_excel, result_to_json
from damodaran_auto.model_improved import (
    Assumptions,
    CompanyData,
    bottom_up_beta,
    build_default_assumptions,
    run_fcff_valuation,
    synthetic_default_spread,
)


st.set_page_config(page_title="Damodaran Auto Valuation", layout="wide")


@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def cached_damodaran_data():
    erp_snapshot, erp_history = load_monthly_erp()
    countries = load_country_premia()
    industries = load_industry_dataset()
    return erp_snapshot, erp_history, countries, industries


@st.cache_data(ttl=60 * 15, show_spinner=False)
def cached_company(ticker: str):
    return fetch_company_data(ticker)


@st.cache_data(ttl=60 * 30, show_spinner=False)
def cached_yahoo_treasury():
    return latest_treasury_from_yahoo()


def pct_input(label: str, value: float, min_value: float = -100.0, max_value: float = 100.0, step: float = 0.25):
    return st.number_input(label, value=float(value * 100), min_value=min_value, max_value=max_value, step=step) / 100


def number_or_default(value, default=0.0):
    try:
        if value is None or pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def currency_fmt(value: float | None, currency: str | None = None) -> str:
    if value is None:
        return "n/a"
    suffix = f" {currency}" if currency else ""
    abs_value = abs(value)
    if abs_value >= 1e12:
        return f"{value / 1e12:,.2f}T{suffix}"
    if abs_value >= 1e9:
        return f"{value / 1e9:,.2f}B{suffix}"
    if abs_value >= 1e6:
        return f"{value / 1e6:,.2f}M{suffix}"
    return f"{value:,.2f}{suffix}"


def table_value(value) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(value, float):
        return f"{value:,.4f}"
    return str(value)


def is_early_adoption_company(company: CompanyData) -> bool:
    revenue = number_or_default(company.revenue)
    market_cap = number_or_default(company.market_cap)
    ebit = company.ebit
    operating_margin = company.operating_margin
    revenue_multiple = market_cap / revenue if revenue > 0 else 0
    return (
        (ebit is not None and ebit < 0)
        or (operating_margin is not None and operating_margin < 0)
        or (0 < revenue < 1_000_000_000 and revenue_multiple > 10)
    )


def default_adoption_target_revenue(
    *,
    base_revenue: float,
    company: CompanyData,
    assumptions: Assumptions,
    sales_to_capital: float,
) -> float:
    if base_revenue <= 0:
        base_revenue = 1.0
    enterprise_value = (
        number_or_default(company.market_cap)
        + number_or_default(company.total_debt)
        - number_or_default(company.cash)
    )
    terminal_cash_margin = (
        (1 + assumptions.revenue_growth_terminal)
        * assumptions.operating_margin_target
        * (1 - assumptions.tax_rate)
        - assumptions.revenue_growth_terminal / max(sales_to_capital, 0.01)
    )
    if enterprise_value > 0 and terminal_cash_margin > 0.01:
        discount_factor = (1 + assumptions.stable_wacc) ** assumptions.forecast_years
        implied = enterprise_value * discount_factor * (
            assumptions.stable_wacc - assumptions.revenue_growth_terminal
        ) / terminal_cash_margin
    else:
        implied = base_revenue * 25
    return max(base_revenue * 3, implied)


def source_map():
    return {
        "Damodaran monthly ERP": DAMODARAN_MONTHLY_ERP_URL,
        "Damodaran country risk premiums": DAMODARAN_COUNTRY_PREMIA_URL,
        "Damodaran industry betas": DAMODARAN_BETAS_URL,
        "Damodaran industry cost of capital": DAMODARAN_WACC_URL,
        "Damodaran margin/ROIC": DAMODARAN_MARGIN_ROIC_URL,
        "Damodaran sales-to-capital": DAMODARAN_CAPEX_URL,
        "Company fundamentals": "Yahoo Finance via yfinance",
    }


erp_snapshot, erp_history, countries, industries = cached_damodaran_data()

st.title("Damodaran Auto Valuation")

top = st.columns([1.1, 1, 1, 0.8])
with top[0]:
    ticker = st.text_input("Ticker", value=st.session_state.get("ticker", "AAPL")).upper().strip()
with top[1]:
    fetch = st.button("Fetch / Refresh", width="stretch")
with top[2]:
    st.metric("Latest Damodaran ERP", f"{erp_snapshot.erp:.2%}", erp_snapshot.date.strftime("%b %Y"))
with top[3]:
    st.metric("10Y Treasury", f"{erp_snapshot.treasury_10y:.2%}")

if fetch or "company_raw" not in st.session_state or st.session_state.get("ticker") != ticker:
    with st.spinner("Fetching company data and Damodaran datasets..."):
        st.session_state["company_raw"] = cached_company(ticker)
        st.session_state["ticker"] = ticker

company_raw = st.session_state["company_raw"]
company = CompanyData.from_dict(company_raw)
country_choices = countries["Country"].dropna().astype(str).tolist()
industry_choices = industries["Industry"].dropna().astype(str).tolist()

default_country = company.country if company.country in country_choices else "United States"
suggested_industry = match_industry(company.industry, industry_choices)
default_industry = suggested_industry or "Total Market" if "Total Market" in industry_choices else industry_choices[0]

selectors = st.columns(2)
with selectors[0]:
    country = st.selectbox("Country risk premium", country_choices, index=country_choices.index(default_country))
with selectors[1]:
    industry = st.selectbox("Damodaran industry", industry_choices, index=industry_choices.index(default_industry))
selectors = st.columns(2)
with selectors[0]:
    erp_source = st.selectbox(
        "ERP source",
        ["Auto", "Monthly US", "Country total", "Manual"],
    )
with selectors[1]:
    riskfree_source = st.selectbox("Risk-free source", ["Damodaran 10Y", "Yahoo ^TNX", "Manual"])

country_row = pick_row(countries, "Country", country)
industry_row = pick_row(industries, "Industry", industry)

country_erp = number_or_default(country_row.get("Total ERP"), erp_snapshot.erp)
country_crp = number_or_default(country_row.get("Country Risk Premium"), 0.0)
country_tax = number_or_default(country_row.get("Corporate Tax Rate"), None)

if erp_source == "Monthly US":
    selected_erp = erp_snapshot.erp
elif erp_source == "Country total":
    selected_erp = country_erp
elif erp_source == "Manual":
    selected_erp = erp_snapshot.erp
else:
    selected_erp = erp_snapshot.erp if country == "United States" else country_erp

if riskfree_source == "Yahoo ^TNX":
    selected_riskfree = cached_yahoo_treasury() or erp_snapshot.treasury_10y
elif riskfree_source == "Manual":
    selected_riskfree = erp_snapshot.treasury_10y
else:
    selected_riskfree = erp_snapshot.treasury_10y

beta_source = st.sidebar.selectbox("Beta", ["Auto", "Yahoo beta", "Industry bottom-up beta", "Manual"])
cost_debt_source = st.sidebar.selectbox(
    "Cost of debt",
    ["Auto", "Accounting interest/debt", "Damodaran industry cost of debt", "Synthetic rating spread", "Manual"],
)

default_assumptions = build_default_assumptions(
    company,
    erp=selected_erp,
    riskfree_rate=selected_riskfree,
    country_tax_rate=country_tax,
    industry_row=industry_row,
    beta_source=beta_source,
    cost_of_debt_source=cost_debt_source,
)

with st.sidebar:
    st.subheader("Forecast")
    forecast_years = st.slider("Years", min_value=3, max_value=15, value=10)
    lifecycle_options = ["Mature / fade", "Early tech adoption"]
    lifecycle_index = 1 if is_early_adoption_company(company) else 0
    lifecycle_model = st.selectbox("Lifecycle model", lifecycle_options, index=lifecycle_index)
    base_revenue = st.number_input("Base revenue", value=number_or_default(company.revenue), step=1_000_000.0)
    forecast_mode = "adoption_s_curve" if lifecycle_model == "Early tech adoption" else "fade"
    mature_sales_to_capital = number_or_default(
        industry_row.get("Sales/Invested Capital") or industry_row.get("Sales/Invested Capital Capex"),
        default_assumptions.sales_to_capital,
    )
    sales_to_capital_default = (
        mature_sales_to_capital if forecast_mode == "adoption_s_curve" else default_assumptions.sales_to_capital
    )
    adoption_target_revenue = None
    adoption_inflection_year = max(1, round(forecast_years * 0.6))
    adoption_steepness = 0.8
    if forecast_mode == "adoption_s_curve":
        st.subheader("Adoption Curve")
        adoption_target_default = default_adoption_target_revenue(
            base_revenue=base_revenue,
            company=company,
            assumptions=default_assumptions,
            sales_to_capital=sales_to_capital_default,
        )
        adoption_target_revenue = st.number_input(
            f"Year-{forecast_years} target revenue",
            value=float(adoption_target_default),
            min_value=0.0,
            step=max(float(adoption_target_default) * 0.05, 1_000_000.0),
        )
        adoption_inflection_year = st.slider(
            "Adoption inflection year",
            min_value=1,
            max_value=forecast_years,
            value=min(max(1, round(forecast_years * 0.6)), forecast_years),
        )
        adoption_steepness = st.slider(
            "Adoption steepness",
            min_value=0.2,
            max_value=2.0,
            value=0.8,
            step=0.1,
        )
    growth_start = pct_input("Start revenue growth", default_assumptions.revenue_growth_start, -50.0, 100.0)
    growth_terminal = pct_input("Stable growth", default_assumptions.revenue_growth_terminal, -10.0, 10.0)
    margin_start = pct_input("Current operating margin", default_assumptions.operating_margin_start, -80.0, 80.0)
    margin_target = pct_input("Target operating margin", default_assumptions.operating_margin_target, -80.0, 80.0)
    sales_to_capital = st.number_input(
        "Sales / invested capital",
        value=float(sales_to_capital_default),
        min_value=0.05,
        max_value=20.0,
        step=0.1,
    )

    st.subheader("Discount Rate")
    riskfree_rate = pct_input("Risk-free rate", selected_riskfree, -5.0, 25.0)
    erp = pct_input("Equity risk premium", selected_erp, 0.0, 30.0)
    tax_rate = pct_input("Tax rate", default_assumptions.tax_rate, 0.0, 60.0)

    industry_unlevered_beta = number_or_default(
        industry_row.get("Cash Adjusted Unlevered Beta") or industry_row.get("Unlevered Beta"),
        1.0,
    )
    bottom_up = bottom_up_beta(
        industry_unlevered_beta,
        number_or_default(company.total_debt),
        number_or_default(company.market_cap),
        tax_rate,
    )
    beta_default = default_assumptions.beta
    if beta_source == "Manual":
        beta_default = default_assumptions.beta
    elif beta_source == "Yahoo beta":
        beta_default = number_or_default(company.beta, default_assumptions.beta)
    elif beta_source == "Industry bottom-up beta":
        beta_default = number_or_default(bottom_up, default_assumptions.beta)
    beta = st.number_input("Beta", value=float(beta_default), min_value=0.0, max_value=5.0, step=0.05)

    synthetic_spread, synthetic_note = synthetic_default_spread(company.ebit, company.interest_expense)
    accounting_cod = (
        number_or_default(company.interest_expense) / number_or_default(company.total_debt)
        if number_or_default(company.total_debt) > 0 and number_or_default(company.interest_expense) > 0
        else None
    )
    industry_cod = number_or_default(industry_row.get("Pre-tax Cost of Debt"), riskfree_rate + synthetic_spread)
    if cost_debt_source == "Accounting interest/debt" and accounting_cod:
        cod_default = accounting_cod
    elif cost_debt_source == "Damodaran industry cost of debt":
        cod_default = industry_cod
    elif cost_debt_source == "Synthetic rating spread":
        cod_default = riskfree_rate + synthetic_spread
    else:
        cod_default = default_assumptions.pre_tax_cost_of_debt
    pre_tax_cod = pct_input("Pre-tax cost of debt", cod_default, 0.0, 40.0)
    terminal_wacc = pct_input("Terminal WACC", default_assumptions.current_wacc, 0.0, 40.0)

    st.subheader("Bridge to Equity")
    debt = st.number_input("Debt", value=number_or_default(company.total_debt), step=1_000_000.0)
    cash = st.number_input("Cash", value=number_or_default(company.cash), step=1_000_000.0)
    minority_interest = st.number_input("Minority interest", value=number_or_default(company.minority_interest), step=1_000_000.0)
    preferred_stock = st.number_input("Preferred stock", value=number_or_default(company.preferred_stock), step=1_000_000.0)
    shares = st.number_input("Shares outstanding", value=number_or_default(company.shares), step=1_000_000.0)
    non_operating_assets = st.number_input("Other non-operating assets", value=0.0, step=1_000_000.0)
    probability_failure = pct_input("Probability of failure", 0.0, 0.0, 100.0)

assumptions = Assumptions(
    forecast_years=forecast_years,
    forecast_mode=forecast_mode,
    revenue_growth_start=growth_start,
    revenue_growth_terminal=growth_terminal,
    adoption_target_revenue=adoption_target_revenue,
    adoption_inflection_year=float(adoption_inflection_year),
    adoption_steepness=adoption_steepness,
    operating_margin_start=margin_start,
    operating_margin_target=margin_target,
    tax_rate=tax_rate,
    sales_to_capital=sales_to_capital,
    riskfree_rate=riskfree_rate,
    equity_risk_premium=erp,
    beta=beta,
    pre_tax_cost_of_debt=pre_tax_cod,
    market_value_equity=number_or_default(company.market_cap),
    debt=debt,
    cash=cash,
    minority_interest=minority_interest,
    preferred_stock=preferred_stock,
    shares_outstanding=shares,
    terminal_wacc=terminal_wacc,
    non_operating_assets=non_operating_assets,
    probability_of_failure=probability_failure,
    notes=(
        default_assumptions.notes
        + (
            ["Adoption mode defaults to mature industry sales-to-capital because current early-stage ratios are usually distorted."]
            if forecast_mode == "adoption_s_curve"
            else []
        )
    ),
)

tab_value, tab_forecast, tab_sensitivity, tab_data, tab_sources = st.tabs(["Valuation", "Forecast", "Sensitivity", "Data", "Sources"])

try:
    result = run_fcff_valuation(company, assumptions, base_revenue=base_revenue)
    run_error = None
except Exception as exc:
    result = None
    run_error = exc

with tab_value:
    if run_error:
        st.error(str(run_error))
    else:
        cols = st.columns(3)
        current_price = company.price
        value_per_share = result.value_per_share
        upside = (value_per_share / current_price - 1) if value_per_share and current_price else None
        cols[0].metric("Intrinsic value / share", currency_fmt(value_per_share, company.currency))
        cols[1].metric("Market price", currency_fmt(current_price, company.currency))
        cols[2].metric("Upside / downside", f"{upside:.1%}" if upside is not None else "n/a")
        cols = st.columns(3)
        cols[0].metric("WACC", f"{result.assumptions.current_wacc:.2%}")
        cols[1].metric("Cost of equity", f"{result.assumptions.cost_of_equity:.2%}")
        cols[2].metric("Terminal value share", f"{result.terminal_value_share:.1%}")

        bridge = pd.DataFrame(
            [
                ("Operating value", result.operating_value),
                ("Cash", assumptions.cash),
                ("Non-operating assets", assumptions.non_operating_assets),
                ("Debt", -assumptions.debt),
                ("Minority interest", -assumptions.minority_interest),
                ("Preferred stock", -assumptions.preferred_stock),
                ("Equity value", result.equity_value),
            ],
            columns=["Item", "Value"],
        )
        left, right = st.columns([1, 1])
        with left:
            st.dataframe(
                bridge,
                hide_index=True,
                width="stretch",
                column_config={"Value": st.column_config.NumberColumn(format="%.0f")},
            )
        with right:
            fig = go.Figure()
            fig.add_bar(
                x=["Market", "Intrinsic"],
                y=[current_price or 0, value_per_share or 0],
                marker_color=["#626E7A", "#0F766E"],
            )
            fig.update_layout(margin=dict(l=10, r=10, t=15, b=10), height=320, showlegend=False)
            st.plotly_chart(fig, width="stretch")

        for warning in result.warnings + assumptions.notes:
            st.warning(warning)

        excel_bytes = result_to_excel(company, result, source_map())
        json_text = result_to_json(company, result, source_map())
        dl = st.columns([1, 1, 3])
        dl[0].download_button(
            "Download Excel",
            data=excel_bytes,
            file_name=f"{company.ticker}_damodaran_valuation.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
        dl[1].download_button(
            "Download JSON",
            data=json_text,
            file_name=f"{company.ticker}_damodaran_valuation.json",
            mime="application/json",
            width="stretch",
        )

with tab_forecast:
    if result:
        forecast_display = result.forecast.copy()
        pct_cols = ["Revenue Growth", "Operating Margin", "Tax Rate", "WACC"]
        forecast_display[pct_cols] = forecast_display[pct_cols] * 100
        st.dataframe(
            forecast_display,
            hide_index=True,
            width="stretch",
            column_config={
                "Revenue Growth": st.column_config.NumberColumn(format="%.2f%%"),
                "Operating Margin": st.column_config.NumberColumn(format="%.2f%%"),
                "Tax Rate": st.column_config.NumberColumn(format="%.2f%%"),
                "WACC": st.column_config.NumberColumn(format="%.2f%%"),
            },
        )
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=result.forecast["Year"], y=result.forecast["Revenue"], name="Revenue"))
        fig.add_trace(go.Scatter(x=result.forecast["Year"], y=result.forecast["FCFF"], name="FCFF"))
        fig.update_layout(margin=dict(l=10, r=10, t=15, b=10), height=360)
        st.plotly_chart(fig, width="stretch")

with tab_data:
    left, right = st.columns(2)
    with left:
        st.subheader("Company")
        company_view = pd.DataFrame(
            [(key, value) for key, value in company_raw.items() if key != "raw_errors"],
            columns=["Field", "Value"],
        )
        company_view["Value"] = company_view["Value"].map(table_value)
        st.dataframe(company_view, hide_index=True, width="stretch")
    with right:
        st.subheader("Selected Benchmarks")
        benchmark = pd.DataFrame(
            [
                ("Country", country),
                ("Country ERP", country_erp),
                ("Country risk premium", country_crp),
                ("Industry", industry),
                ("Industry unlevered beta", industry_unlevered_beta),
                ("Industry cost of debt", industry_cod),
                ("Synthetic cost of debt", riskfree_rate + synthetic_spread),
                ("Synthetic note", synthetic_note),
            ],
            columns=["Field", "Value"],
        )
        benchmark["Value"] = benchmark["Value"].map(table_value)
        st.dataframe(benchmark, hide_index=True, width="stretch")
    if company_raw.get("raw_errors"):
        for err in company_raw["raw_errors"]:
            st.warning(err)

with tab_sensitivity:
    if result:
        st.subheader("Terminal Value Sensitivity")
        st.markdown("""
Analyze how intrinsic value changes with ±1% terminal growth, ±0.5% WACC, and ±10% reinvestment rate.
Damodaran's framework: terminal value ∝ [FCFF / (WACC - g)]. Small changes in these drivers have large impacts.
        """)
        
        # Sensitivity: terminal growth (−1% to +1%)
        growth_range = [g - 0.01 for g in [assumptions.revenue_growth_terminal]]
        growth_range = [max(0.005, g) for g in growth_range] + [assumptions.revenue_growth_terminal] + [assumptions.revenue_growth_terminal + 0.01]
        growth_range = list(set(growth_range))
        growth_range.sort()
        
        # Sensitivity: terminal WACC (−0.5% to +0.5%)
        wacc_range = [w - 0.005 for w in [assumptions.stable_wacc]]
        wacc_range += [assumptions.stable_wacc] + [assumptions.stable_wacc + 0.005]
        wacc_range = [max(assumptions.revenue_growth_terminal + 0.001, w) for w in wacc_range]
        wacc_range = list(set(wacc_range))
        wacc_range.sort()
        
        # Sensitivity: reinvestment rate (sales-to-capital, ±10%)
        s2c_base = assumptions.sales_to_capital
        s2c_range = [s2c_base * 0.9, s2c_base, s2c_base * 1.1]
        s2c_range = [max(0.1, s) for s in s2c_range]
        s2c_range = list(set(s2c_range))
        s2c_range.sort()
        
        # Build 2D sensitivity table: terminal growth vs. WACC
        sensitivity_matrix = []
        for g in growth_range:
            row = []
            for w in wacc_range:
                try:
                    test_assumptions = Assumptions(
                        **{k: getattr(assumptions, k) for k in assumptions.__dataclass_fields__}
                    )
                    test_assumptions.revenue_growth_terminal = g
                    test_assumptions.terminal_wacc = w
                    test_result = run_fcff_valuation(company, test_assumptions, base_revenue=base_revenue)
                    row.append(test_result.value_per_share or 0)
                except:
                    row.append(None)
            sensitivity_matrix.append(row)
        
        sensitivity_df = pd.DataFrame(
            sensitivity_matrix,
            index=[f"{g:.2%}" for g in growth_range],
            columns=[f"{w:.2%}" for w in wacc_range],
        )
        sensitivity_df.index.name = "Terminal Growth"
        
        left, right = st.columns(2)
        with left:
            st.write("**Terminal Growth vs. WACC (Value per Share)**")
            st.dataframe(
                sensitivity_df,
                width="stretch",
                column_config={col: st.column_config.NumberColumn(format="$%.2f") for col in sensitivity_df.columns},
            )
        
        with right:
            # Heatmap
            fig_heat = go.Figure(
                data=go.Heatmap(
                    z=sensitivity_df.values,
                    x=[f"{w:.2%}" for w in wacc_range],
                    y=[f"{g:.2%}" for g in growth_range],
                    colorscale="RdYlGn",
                    text=sensitivity_df.values,
                    texttemplate="$%{text:.0f}",
                    textfont={"size": 10},
                )
            )
            fig_heat.update_layout(
                title="Value/Share Heatmap",
                xaxis_title="Terminal WACC",
                yaxis_title="Terminal Growth",
                height=400,
                margin=dict(l=10, r=10, t=30, b=10),
            )
            st.plotly_chart(fig_heat, width="stretch")
        
        # Single-variable sensitivities
        st.subheader("Single-Variable Sensitivities")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.write("**Terminal Growth**")
            growth_sens = []
            for g in sorted(set([assumptions.revenue_growth_terminal * 0.9, assumptions.revenue_growth_terminal, assumptions.revenue_growth_terminal * 1.1])):
                try:
                    test_assumptions = Assumptions(
                        **{k: getattr(assumptions, k) for k in assumptions.__dataclass_fields__}
                    )
                    test_assumptions.revenue_growth_terminal = max(0.005, g)
                    test_result = run_fcff_valuation(company, test_assumptions, base_revenue=base_revenue)
                    growth_sens.append((f"{g:.2%}", test_result.value_per_share or 0))
                except:
                    pass
            if growth_sens:
                growth_df = pd.DataFrame(growth_sens, columns=["Growth Rate", "Value/Share"])
                st.dataframe(growth_df, hide_index=True, width="stretch", column_config={"Value/Share": st.column_config.NumberColumn(format="$%.2f")})
        
        with col2:
            st.write("**Terminal WACC**")
            wacc_sens = []
            for w in sorted(set([assumptions.stable_wacc * 0.98, assumptions.stable_wacc, assumptions.stable_wacc * 1.02])):
                try:
                    test_assumptions = Assumptions(
                        **{k: getattr(assumptions, k) for k in assumptions.__dataclass_fields__}
                    )
                    test_assumptions.terminal_wacc = max(assumptions.revenue_growth_terminal + 0.001, w)
                    test_result = run_fcff_valuation(company, test_assumptions, base_revenue=base_revenue)
                    wacc_sens.append((f"{w:.2%}", test_result.value_per_share or 0))
                except:
                    pass
            if wacc_sens:
                wacc_df = pd.DataFrame(wacc_sens, columns=["WACC", "Value/Share"])
                st.dataframe(wacc_df, hide_index=True, width="stretch", column_config={"Value/Share": st.column_config.NumberColumn(format="$%.2f")})
        
        with col3:
            st.write("**Sales/Capital (Reinvestment)**")
            s2c_sens = []
            for s in sorted(set([s2c_base * 0.9, s2c_base, s2c_base * 1.1])):
                try:
                    test_assumptions = Assumptions(
                        **{k: getattr(assumptions, k) for k in assumptions.__dataclass_fields__}
                    )
                    test_assumptions.sales_to_capital = max(0.1, s)
                    test_result = run_fcff_valuation(company, test_assumptions, base_revenue=base_revenue)
                    s2c_sens.append((f"{s:.2f}x", test_result.value_per_share or 0))
                except:
                    pass
            if s2c_sens:
                s2c_df = pd.DataFrame(s2c_sens, columns=["Sales/Capital", "Value/Share"])
                st.dataframe(s2c_df, hide_index=True, width="stretch", column_config={"Value/Share": st.column_config.NumberColumn(format="$%.2f")})
    else:
        st.info("Run valuation first to see sensitivity analysis")

with tab_sources:
    st.dataframe(pd.DataFrame(source_map().items(), columns=["Dataset", "URL"]), hide_index=True, width="stretch")
    st.line_chart(erp_history.set_index("date")["erp"])
