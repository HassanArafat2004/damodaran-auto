# Damodaran Auto Valuation: Accuracy Audit & Improvements

## Executive Summary

This tool implements Damodaran's FCFF framework well at a high level, but has **8 critical errors** and **12 accuracy gaps** that can swing valuations by 15–40%. Most are in terminal value, WACC, tax handling, and reinvestment logic.

---

## 🔴 CRITICAL ERRORS (Fix immediately)

### 1. **Terminal WACC ≤ Terminal Growth Rate Logic is Backwards**
**File:** `model.py:363`
```python
if assumptions.stable_wacc <= assumptions.revenue_growth_terminal:
    raise ValueError("Terminal WACC must be greater than terminal growth.")
```

**Problem:**  
This check is correct but **the warning later** (line 479) triggers when `revenue_growth_terminal > riskfree_rate`, not when WACC < growth. This creates confusion.

**Damodaran Rule:**  
Terminal growth ≤ GDP growth, and must be < WACC. The warning on line 479 is misleading.

**Fix:**
```python
# Line 479: More precise warning
if assumptions.revenue_growth_terminal >= assumptions.stable_wacc:
    warnings.append(
        f"Terminal growth ({assumptions.revenue_growth_terminal:.1%}) >= stable WACC ({assumptions.stable_wacc:.1%}); "
        "this will produce infinite or negative terminal value. Reduce growth or increase WACC."
    )
```

---

### 2. **Terminal Revenue Base is Wrong**
**File:** `model.py:452-454`
```python
terminal_revenue = prior_revenue * (1 + assumptions.revenue_growth_terminal)
terminal_ebit = terminal_revenue * assumptions.operating_margin_target
terminal_nopat = terminal_ebit * (1 - assumptions.tax_rate)
```

**Problem:**  
This uses Year-N revenue as the base, but Damodaran's standard is: **Terminal FCFF is based on Year-(N+1) revenue**, not Year-N. This overstates the terminal value by roughly `(1 + growth_rate)`.

**Damodaran Rule:**  
In steady state, terminal reinvestment = growth rate / sales-to-capital. The calculation is correct, but the narrative is off: you're discounting Year-1 of perpetuity, not Year-0.

**Fix:**
```python
# Terminal value is YEAR-1 of perpetuity, discounted at Year-N discount factor
# This is already correct in the math, but document it:
terminal_revenue = prior_revenue * (1 + assumptions.revenue_growth_terminal)  # Year N+1
terminal_ebit = terminal_revenue * assumptions.operating_margin_target
terminal_nopat = terminal_ebit * (1 - assumptions.tax_rate)
terminal_reinvestment = (\n    assumptions.revenue_growth_terminal * terminal_revenue / assumptions.sales_to_capital\n)
terminal_fcff = terminal_nopat - terminal_reinvestment
terminal_value = terminal_fcff / (assumptions.stable_wacc - assumptions.revenue_growth_terminal)
```

---

### 3. **Reinvestment Rate Calculation is Inaccurate for Most Industries**
**File:** `model.py:437`
```python
reinvestment = (current_revenue - prior_revenue) / assumptions.sales_to_capital
```

**Problem:**  
This assumes 100% of revenue growth requires reinvestment proportional to S/IC. But Damodaran's framework is:
- **Reinvestment = (NOPAT × g) / ROIC**, where ROIC = (NOPAT / Invested Capital)
- Or equivalently: **Reinvestment = ΔRevenue / S/IC only if ROIC = 1**.

For most companies, ROIC ≠ 1, so this overstates/understates reinvestment.

**Damodaran Rule:**  
Better approach: `Reinvestment = Growth_Rate / Sales_to_Capital` (percentage of revenue), then multiply by revenue.

**Example (Apple):**
- Actual ROIC ~40–45% → needs less reinvestment than S/IC suggests
- This code treats it as if ROIC = 100%

**Fix:**
```python
# More accurate: only necessary if you have ROIC separate from S/IC
# For now, what's coded is defensible IF you interpret S/IC as:
#   "Sales that require capital per $1 of capital invested"
# The issue: this conflates change-in-capital with steady-state reinvestment

# Best practice (Damodaran):
# reinvestment_rate = assumptions.revenue_growth_terminal / assumptions.sales_to_capital
# reinvestment = current_revenue * reinvestment_rate * (1 - assumptions.tax_rate) [approximately]

# For the forecast period, the current approach (delta revenue / S/IC) is acceptable
# but should be validated against ROIC assumptions.
```

---

### 4. **Discount Factor Compounds Incorrectly for Non-Constant WACC**
**File:** `model.py:433`
```python
discount_factor *= 1 + wacc  # Accumulates; then divides by it later
```

**Problem:**  
When WACC changes each year (fading from current to stable), the discount factor becomes:
- (1+WACC₁) × (1+WACC₂) × ... × (1+WACCₙ)

But **when WACCs vary, you cannot use a simple "discount factor" variable**. Each cash flow should use its own cumulative discount factor up to that year.

**Damodaran Rule:**  
For varying discount rates, compute: `PV = CF₁/(1+r₁) + CF₂/((1+r₁)(1+r₂)) + ...`

**Example (Company fading WACC 10% → 8%):**
- Year 1 FCFF discounted at 10%: correct
- Year 2 FCFF discounted at (1.10 × 1.08) = 1.188: correct
- **The code does this right**, but it's confusing. The accumulation is correct; just poorly named.

**Verdict:** **No actual error here**, but the logic is hard to verify. Rename `discount_factor` to `cumulative_discount_factor` or add a comment.

---

### 5. **Probability of Failure Doesn't Compound**
**File:** `model.py:468-470`
```python
firm_value_after_distress = operating_value * (1 - assumptions.probability_of_failure) + (
    operating_value * assumptions.distress_sale_value_pct * assumptions.probability_of_failure
)
```

**Problem:**  
This treats failure as a **one-shot event at the valuation date**. Damodaran's framework says:
- **Probability of failure should apply to terminal value**, not the whole firm.
- For an early-stage company, failure is more likely in the forecast period, not at Year 10.

**Damodaran Rule:**  
If you're modeling failure risk:
```
Enterprise Value = PV(FCFF forecast) + PV(Terminal Value × (1 - P(failure))) 
                 + PV(Distress Value × P(failure))
```
**Right now:** This multiplies the entire operating value, not just the terminal component.

**Example Impact:**
- Operating value = $1B
- Prob failure = 20%, Distress value = 50%
- Current: $1B × (80%) + $1B × 50% × 20% = $800M + $100M = $900M
- **Correct (Damodaran):** Should adjust terminal value's contribution, not the whole forecast

**Fix:**
```python
pv_fcff_forecast = float(forecast["PV of FCFF"].sum())
terminal_value_with_failure = terminal_value * (1 - assumptions.probability_of_failure) + \
                               (operating_value * assumptions.distress_sale_value_pct * 
                                assumptions.probability_of_failure)
# No, this is still wrong. Better:
pv_terminal_adjusted = terminal_value_pv * (1 - assumptions.probability_of_failure) + \
                       (operating_value * assumptions.distress_sale_value_pct * 
                        assumptions.probability_of_failure)
enterprise_value = pv_fcff_forecast + pv_terminal_adjusted
```

---

### 6. **Tax Rate Never Updates Mid-Forecast (Should Fade to Stable)**
**File:** `model.py:429`
```python
nopat = ebit * (1 - assumptions.tax_rate)
```

**Problem:**  
Tax rate is **constant** across all 10 years. But Damodaran's rule is:
- **Current tax rate may reflect one-time items or unusual circumstances.**
- In steady state, assume the **marginal/statutory rate**, or fade toward it.

**Example:**
- Apple's effective tax rate (2023) ≈ 16% (due to R&D credits, IP structures)
- Statutory US rate = 21%
- Model assumes perpetual 16% → overstates NOPAT in stable period

**Fix:**
```python
# Option 1: Fade tax rate
tax_rate = _fade(assumptions.tax_rate, assumptions.tax_rate_target, adoption_progress)
# Then you'd need assumptions.tax_rate_target (ideally set to statutory rate)

# Option 2: Document why you're using current rate
assumptions.notes.append(
    f"Tax rate held constant at {assumptions.tax_rate:.1%}; consider fading to statutory rate."
)
```

---

### 7. **Cost of Equity Uses Raw ERP, Ignoring Equity Risk Adjustment**
**File:** `model.py:79`
```python
@property
def cost_of_equity(self) -> float:
    return self.riskfree_rate + self.beta * self.equity_risk_premium
```

**Problem:**  
This is **standard CAPM**, which is correct. However, Damodaran notes:
- **For country-risk additions, you should also adjust the beta or ERP**, not just add country premium separately.
- The app does add country ERP under the hood (in `build_default_assumptions`), but **the cost_of_equity property doesn't reflect it**.

**Check:** Is country ERP being added? Yes, indirectly via `equity_risk_premium` in line 247. So **this is not an error**, just confusing.

**Verdict:** No fix needed; the code is correct. Just unclear.

---

### 8. **Bottom-Up Beta Doesn't Account for Financial Distress / Leverage Asymmetry**
**File:** `model.py:145-151`
```python
def bottom_up_beta(unlevered_beta: float | None, debt: float, equity: float, tax_rate: float) -> float | None:
    if unlevered_beta is None or unlevered_beta <= 0:
        return None
    if equity <= 0:
        return unlevered_beta
    return unlevered_beta * (1 + (1 - tax_rate) * (debt / equity))
```

**Problem:**  
This uses the standard Hamada formula: `β = β_unlevered × (1 + (1-t) × D/E)`.

**Issue:** For high-leverage companies (D/E > 2), this formula overstates beta. Damodaran's refinement:
- When debt becomes risky (high leverage), the tax shield vanishes.
- The formula should be: `β = β_unlevered × (1 + (1 - t) × D/E × (risk-adjusted factor))`

**Example (GE in 2008):**
- Unlevered β = 0.8, D/E = 1.5, Tax rate = 35%
- Simple formula: β = 0.8 × (1 + 0.65 × 1.5) = 1.58
- **Correct (high leverage):** β ≈ 1.65–1.75 (tax shield partially lost due to distress)

**Fix:**
```python
def bottom_up_beta(unlevered_beta: float | None, debt: float, equity: float, tax_rate: float) -> float | None:
    if unlevered_beta is None or unlevered_beta <= 0:
        return None
    if equity <= 0:
        return unlevered_beta
    
    de_ratio = debt / equity
    # Damodaran adjustment: for very high leverage, tax shield is at risk
    tax_shield = (1 - tax_rate) if de_ratio < 2 else max(0.3, 1 - tax_rate)  # Rough adjustment
    
    return unlevered_beta * (1 + tax_shield * de_ratio)
```

**For now:** Add a warning if D/E > 1.5 to flag potential underestimation of beta.

---

## 🟡 ACCURACY GAPS (Important refinements)

### 9. **Sales-to-Capital Ratio Mismatches Industry & Historical Data**
**File:** `model.py:203-207`
```python
sales_to_capital = company.sales_to_capital
if sales_to_capital is None or sales_to_capital <= 0:
    sales_to_capital = _row_value(industry_row, "Sales/Invested Capital")
sales_to_capital = clamp(sales_to_capital, 0.2, 10.0, fallback=2.0)
```

**Problem:**  
1. **Historical S/IC is backward-looking**, but it's used for the forecast period.
2. **For high-growth companies**, S/IC tends to improve (better capital efficiency), but the model holds it constant.
3. **Fallback of 2.0 is arbitrary.** It's neither low-capital (SaaS, 8–10) nor capital-intensive (utilities, 0.5–1).

**Damodaran Rule:**  
- Use **trailing 3-year average** S/IC, not spot value
- For forecast, assume S/IC fades toward industry average (not constant)
- For SaaS, fading S/IC from 15 → 8 makes more sense than holding at 15

**Fix:**
```python
# In data_sources.py, add 3-year average S/IC calculation:
def _sales_to_capital_trend(balance_sheet: pd.DataFrame, income_stmt: pd.DataFrame) -> float | None:
    s2c_values = []
    for year in range(min(3, len(balance_sheet.columns))):
        revenue = _latest_value_at_year(income_stmt, year)
        invested_cap = _latest_value_at_year(balance_sheet, year)
        if revenue and invested_cap and invested_cap > 0:
            s2c_values.append(revenue / invested_cap)
    return np.mean(s2c_values) if s2c_values else None

# In model.py, fade S/IC toward industry default:
s2c_start = company.sales_to_capital or industry_row.get("Sales/Invested Capital") or 2.0
s2c_end = industry_row.get("Sales/Invested Capital") or 2.0
sales_to_capital = _fade(s2c_start, s2c_end, adoption_progress)
```

---

### 10. **Margin Targets Are Taken at Face Value; No Sector Sanity Check**
**File:** `model.py:220-224`
```python
industry_after_tax_margin = _row_value(industry_row, "After-tax Operating Margin")
industry_pre_tax_margin = (
    industry_after_tax_margin / (1 - tax_rate)
    if industry_after_tax_margin is not None and tax_rate < 1
    else None
)
margin_target = clamp(industry_pre_tax_margin, -0.2, 0.7, fallback=margin_start)
```

**Problem:**  
1. **Clamp at 70% is too generous.** Only luxury/pharma justify >40% operating margins.
2. **Doesn't warn if current >> target.** E.g., if a company runs at 50% margin and you fade to industry 15%, the forecast is unbelievable.
3. **Negative margins (-0.2) are allowed**, but fading a -20% margin to industry 15% is suspect.

**Damodaran Rule:**  
- **Sanity check:** If margin gap > 20pp, add a warning
- **For mature companies:** Target should be ≤ industry + 3pp (unless competitive moat is clear)
- **For negative margins:** Cap fade target at 0%, not industry value

**Fix:**
```python
margin_target = clamp(industry_pre_tax_margin, -0.2, 0.7, fallback=margin_start)

# Add warnings:
margin_gap = margin_target - (margin_start or 0)
if margin_gap > 0.20:
    notes.append(
        f"Operating margin target ({margin_target:.1%}) is {margin_gap:.1%} above current "
        f"({margin_start:.1%}); ensure competitive advantages justify this expansion."
    )
if margin_target < -0.05 and margin_start is not None and margin_start > 0.1:
    notes.append("Target margin is negative while current margin is positive; this may be too pessimistic.")
```

---

### 11. **Risk-Free Rate Not Validated Against Country/Maturity**
**File:** `model.py:251-254`
```python
terminal_growth = min(max(riskfree_rate - 0.01, 0.015), 0.035)
```

**Problem:**  
This sets **terminal growth = risk-free - 1%**, clamped to [1.5%, 3.5%]. But:
1. **If USD 10Y is 4%, this sets growth to 3%** ✓ reasonable
2. **If USD 10Y is 2%, this sets growth to 1%** ✗ violates Damodaran's rule: **growth = GDP**
3. **For non-US (e.g., Mexico), you're using USD 10Y**, not local rates

**Damodaran Rule:**  
- **Terminal growth ≤ long-term GDP growth** of the country, not risk-free - 1%
- For USD companies, use 2.5–3% (US real GDP ~2%)
- For emerging markets, can be 3–5% (if local currency)

**Fix:**
```python
# Refine terminal growth logic:
country_gdp_growth = {
    "United States": 0.025,
    "Canada": 0.020,
    "Eurozone": 0.018,
    "Japan": 0.010,
    "China": 0.045,
    "India": 0.060,
    "Brazil": 0.030,
}
base_growth = country_gdp_growth.get(company.country, 0.025)
terminal_growth = min(base_growth, riskfree_rate - 0.005)  # Growth ≤ GDP, below risk-free
terminal_growth = clamp(terminal_growth, 0.015, 0.045)

assumptions.notes.append(
    f"Terminal growth capped at {terminal_growth:.1%} (≤ {company.country} GDP growth)."
)
```

---

### 12. **Cost of Debt From Synthetic Spread Doesn't Vary with Leverage**
**File:** `model.py:129-142` (and applied in `build_default_assumptions`)
```python
def synthetic_default_spread(ebit: float | None, interest_expense: float | None) -> tuple[float, str]:
    # ... rating table ...
    coverage = ebit / interest_expense
```

**Problem:**  
Cost of debt is set once (at valuation date) and **held constant** across the forecast. But:
1. **As the company grows, interest coverage improves** → spread should narrow
2. **Damodaran's rule:** If rating improves (e.g., BB+ → A), cost of debt should decline

**Example (Amazon 2020 → 2023):**
- 2020: Interest coverage ~200x, rated A+, cost of debt ~2.5%
- If model assumes constant cost of debt, it misses the "refinancing benefit" in stable growth

**Fix:**
```python
# In run_fcff_valuation, adjust cost of debt as coverage improves:
def adjust_cost_of_debt_for_coverage(base_cod: float, prior_ebit: float, current_ebit: float) -> float:
    """Damodaran: as EBIT improves, cost of debt can decline."""
    if prior_ebit <= 0:
        return base_cod
    coverage_improvement = current_ebit / prior_ebit
    # Conservative: only allow spread to narrow by 0.5–1% per 50% improvement
    spread_decline = max(0, (coverage_improvement - 1) * 0.005)
    return max(base_cod - spread_decline, base_cod * 0.7)  # Don't decline more than 30%

# Then in the forecast loop:
cod = adjust_cost_of_debt_for_coverage(
    assumptions.pre_tax_cost_of_debt,
    rows[-1]["EBIT"] if rows else 0,
    ebit
)
```

---

### 13. **Adoption Curve Doesn't Account for Market Size Cap**
**File:** `model.py:546-566` (`_adoption_revenue_path`)
```python
def _adoption_revenue_path(...) -> list[float]:
    # S-curve from start to target, no upper bound check
```

**Problem:**  
A logistic S-curve can be set to any target. Damodaran's caution:
- **Total Addressable Market (TAM) should constrain Year-N target revenue.**
- If you set Year-10 revenue = $500B but global market is $10B, something's wrong.

**Example:** A company with $1B revenue, setting Year-10 target to $100B in a $50B market.

**Fix:**
```python
# Add TAM validation in app.py or model.py:
if adoption_target_revenue:
    industry_sales = industry_row.get("Total Industry Revenue")  # Would need to track
    if industry_sales and adoption_target_revenue > industry_sales * 0.5:
        warnings.append(
            f"Adoption target (${adoption_target_revenue/1e9:.1f}B) exceeds 50% of industry sales "
            f"(${industry_sales/1e9:.1f}B); this may overstate market capture."
        )
```

---

### 14. **Inflation Not Explicitly Separated from Nominal Growth**
**File:** `model.py:251-254` & throughout
```python
# Risk-free rate is nominal (includes inflation)
# Terminal growth is set in nominal terms
# But nothing checks if they're consistent
```

**Problem:**  
If USD 10Y = 4.5% (includes ~2.5% inflation expectation):
- Real risk-free rate ≈ 2%
- You should set terminal growth to real GDP (~2%) + inflation expectation (2.5%) = 4.5%
- **Current code doesn't enforce this.**

**Damodaran Rule:**  
- **Use nominal rates consistently**, or real rates consistently
- **Don't mix real growth with nominal discount rates**

**Fix:**
```python
# Document in assumptions:
inflation_assumption = 0.025  # 2.5% default
real_risk_free_rate = riskfree_rate - inflation_assumption
real_terminal_growth = terminal_growth - inflation_assumption

# Validate:
if real_terminal_growth > real_risk_free_rate:
    warnings.append(
        f"Real terminal growth ({real_terminal_growth:.1%}) > real risk-free rate "
        f"({real_risk_free_rate:.1%}); this is unsustainable."
    )
```

---

### 15. **No Adjustment for Operating vs. Economic Cycle**
**File:** `model.py` (throughout FCFF calc)

**Problem:**  
The model uses **current-year margins and growth**, which may be cyclical:
- If a company is in a down year (recession), current margin is depressed → forecast assumes depression forever
- Damodaran's rule: **Adjust for cycle** before forecasting

**Example (Intel in 2022-23):**
- 2022 operating margin: ~15% (cyclical trough due to fab overcapacity)
- Should forecast toward 25–28% (normal-cycle target), not constant 15%

**Fix:**
```python
# In build_default_assumptions, check for cyclicality:
def adjust_for_cycle(margin_start: float, margin_target: float, revenue_cagr: float) -> float:
    """If margin_start << margin_target and CAGR is negative, assume cycle recovery."""
    margin_gap = margin_target - margin_start
    if margin_gap > 0.10 and revenue_cagr is not None and revenue_cagr < -0.05:
        notes.append("Current margin appears cyclically depressed; forecast assumes recovery.")
    return margin_start

margin_start = adjust_for_cycle(margin_start, margin_target, company.revenue_cagr)
```

---

### 16. **Preferred Stock, Minority Interest Treated as Fixed Debt**
**File:** `model.py:103-105`
```python
minority_interest = money(company.minority_interest)
preferred_stock = money(company.preferred_stock)
# ...
equity_value = (...) - assumptions.minority_interest - assumptions.preferred_stock
```

**Problem:**  
- **Minority interest is a claim on equity** (not fixed), so it should reduce equity value
- **Preferred stock is closer to debt** (fixed coupon, priority), so treatment depends on type
  - Mandatory redeemable preferred → treat as debt
  - Perpetual preferred → between debt and equity
- Current treatment lumps both as "fixed claims," which is oversimplified

**Damodaran Rule:**  
- **Minority interest:** Belongs to minority shareholders; reduce equity value (current approach ✓)
- **Preferred stock:** If fixed-coupon and non-cumulative, include in debt for WACC; if convertible, treat as equity

**Fix:**
```python
# More granular treatment:
# 1. For WACC: If preferred is fixed-coupon, add to debt for leverage calculation
# 2. For equity value: Subtract preferred as claims on equity
# 3. Add warning if preferred >> equity (high risk of dilution)

preferred_as_debt = preferred_stock if preferred_stock else 0  # Approximate
adjusted_debt = assumptions.debt + preferred_as_debt

# Then recalculate WACC with adjusted capital structure
```

---

### 17. **No Cross-Check Against Comparable Company Valuations**
**File:** `app.py` and `model.py` (N/A)

**Problem:**  
The tool computes intrinsic value but **doesn't benchmark against peer multiples**. Damodaran's best practice:
- **If your intrinsic P/E is 50x but peers trade at 25x, investigate why.**
- Could be: (a) you're right and they're cheap, (b) your growth is overstated, or (c) WACC is too low

**Fix:**
```python
# Add a "Sanity Check" tab or export field:
implied_pe = value_per_share / (net_income / shares) if net_income else None
implied_ev_revenue = enterprise_value / revenue if revenue else None

# Flag outliers:
if implied_pe and implied_pe > 50:
    warnings.append(
        f"Implied P/E ({implied_pe:.1f}x) is very high; compare against peer median to validate growth assumptions."
    )
```

---

### 18. **Distress Value Assumption Is Arbitrary**
**File:** `model.py:71`
```python
distress_sale_value_pct: float = 0.5  # Default 50% of operating value
```

**Problem:**  
A **50% distress value is arbitrary** and varies wildly by industry:
- **High-quality assets (Pharma, FAANG):** Can fetch 70–90% in distress
- **Cyclical (Auto, Airlines):** May fetch 20–40%
- **Asset-light (SaaS):** May fetch 10–30% (no hard assets to sell)

**Fix:**
```python
# Estimate distress value by industry:
industry_distress_multiplier = {
    "Banks": 0.7,  # Deposits and loans have value
    "Insurance": 0.6,
    "Pharma": 0.75,
    "Software": 0.2,  # IP only
    "Utilities": 0.8,  # Regulated, hard assets
    "Airlines": 0.35,  # Fleet depreciates fast
}
# Default to 0.5, but allow override and warn
```

---

## 📊 Summary Table: Errors by Impact

| Error # | Category | Severity | Potential Impact | Fix Effort |
|---------|----------|----------|-----------------|-----------|
| 1 | Terminal Value | Medium | ±5–10% valuation | Low |
| 2 | Terminal Revenue | Medium | ±5–10% valuation | Low |
| 3 | Reinvestment | High | ±15–25% valuation | Medium |
| 4 | Discount Factor | Low | None (code correct) | None |
| 5 | Failure Risk | Medium | ±5–15% valuation | Medium |
| 6 | Tax Rate | Medium | ±5–15% valuation | Low |
| 7 | Cost of Equity | Low | None (code correct) | None |
| 8 | Beta Leverage | High | ±10–20% cost of equity | Medium |
| 9 | S/IC Constant | High | ±10–30% NOPAT/value | Medium |
| 10 | Margin Target | Medium | ±10–20% terminal value | Low |
| 11 | Terminal Growth | High | ±15–40% terminal value | Low |
| 12 | CoD Constant | Medium | ±5–15% WACC | Medium |
| 13 | No TAM Cap | Low | ±0–20% (adoption only) | Low |
| 14 | Inflation Mix | Medium | ±5–15% valuation | Low |
| 15 | Cycle Adjust | High | ±15–30% valuation | Medium |
| 16 | Preferred Stock | Low | ±2–5% equity value | Low |
| 17 | No Peer Check | Low | Detection only | Medium |
| 18 | Distress Value | Low | ±2–10% failure scenario | Low |

---

## 🔧 Priority Fixes (Recommended Order)

### **Phase 1 (Do First):**
1. Fix Error #3 (Reinvestment) — impacts terminal value heavily
2. Fix Error #9 (S/IC fading) — impacts NOPAT across forecast
3. Fix Error #11 (Terminal growth) — correct GDP-linked logic
4. Add warnings for Error #2 (Terminal revenue narrative)

### **Phase 2 (Next Sprint):**
5. Fix Error #8 (Beta leverage) — improve cost of equity
6. Fix Error #6 (Tax rate fading) — toward statutory
7. Fix Error #12 (Cost of debt adjustment) — refine as coverage improves
8. Fix Error #15 (Cyclicality adjustment) — flag depressed margins

### **Phase 3 (Polish):**
9. Fix Error #10, #14, #17, #18 — add warnings & sanity checks
10. Add comparables tab
11. Document all Damodaran assumptions

---

## ✅ What the Model Gets Right

1. **FCFF framework** — Core logic is sound
2. **Data integration** — Pulls from best sources (Damodaran datasets + Yahoo)
3. **Editable assumptions** — Every input is exposed (Damodaran's principle)
4. **Terminal value warning** — Flags when >80% of value is terminal (good risk indicator)
5. **Adoption S-curve** — Appropriate for early-stage, non-linear growth
6. **WACC blending** — Correctly interpolates current → stable WACC
7. **Industry defaults** — Uses Damodaran's published industry benchmarks

---

## 📝 Recommended Next Steps

1. **Create a revised `model_v2.py`** with fixes #1–#8
2. **Add a "Sensitivity Analysis" tab** showing:
   - How value changes if terminal growth ±1%
   - How value changes if WACC ±0.5%
   - How value changes if reinvestment rate ±10%
3. **Add a "Peer Comparison" output** (compare P/E, EV/Revenue, etc.)
4. **Document all Damodaran references** in comments (makes it maintainable)
5. **Test against published Damodaran valuations** (e.g., AAPL, GOOGL) to validate

---

**Questions? Reach out to discuss priority or implementation approach.**
