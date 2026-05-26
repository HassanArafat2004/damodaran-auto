# Automation + Override Architecture

## Overview

The Damodaran FCFF valuation engine now supports **automated mechanical calculations with manual narrative overrides**. This follows the directive: *"auto everything but allow changes."*

All computations are automated by default, but analyst can override key judgmental parameters for competitive risks, execution uncertainty, and alternative scenarios.

## New Assumptions Fields

### Automation Fields (for mechanical calculations)

```python
annual_share_repurchase_millions: float = 0.0
total_authorization_remaining_millions: float = 0.0
```

**Purpose:** Automatically forecast share count decline based on authorized buyback program.

**Usage:**
```python
assumptions = Assumptions(
    shares_outstanding=404.2,  # Starting shares
    annual_share_repurchase_millions=3.5,  # Annual buyback pace
    total_authorization_remaining_millions=3890,  # Total authorization ($M)
)
```

**Output:** Forecast DataFrame includes "Shares Outstanding" column showing year-by-year share decline. Final EPS calculation uses the declining share count, not the initial count.

### Override Fields (for narrative adjustments)

#### 1. Operating Margin Target Override
```python
operating_margin_target_override: float | None = None
```

**Purpose:** Dial down terminal operating margin for competitive pressure (e.g., Figma, Canva).

**Default:** Uses `operating_margin_target` (39.95% for Adobe)

**Usage:**
```python
assumptions = Assumptions(
    operating_margin_target=0.3995,  # Auto-calculated
    operating_margin_target_override=0.37,  # Override for Figma/Canva competition
)
```

**Impact:** Reduces terminal NOPAT and terminal value, lowers intrinsic value per share.

#### 2. Revenue Phase-Shift Year
```python
revenue_phase_shift_year: float | None = None
```

**Purpose:** Model freemium funnel with intentional dip at specified year (e.g., Year 3).

**Default:** No phase-shift (smooth linear fade 8% → 2.9%)

**Usage:**
```python
assumptions = Assumptions(
    revenue_phase_shift_year=3.0,  # Dip at Year 3
)
```

**Mechanics:** At the specified year, revenue growth is reduced to 50% of the calculated fade value. Year 4+ resume normal fade.

**Example:** Year 2 growth 8.6% → Year 3 growth 4.3% → Year 4 growth 7.2%

#### 3. Terminal WACC Override
```python
terminal_wacc_override: float | None = None
```

**Purpose:** Elevate terminal WACC for CEO transition execution risk.

**Default:** Auto-calculated ~8-10% via mature beta regression (0.5 × current_beta + 0.5 × 1.0)

**Usage:**
```python
assumptions = Assumptions(
    terminal_wacc_override=0.103,  # 10.3% for CEO transition risk
)
```

**Impact:** Higher WACC reduces PV of terminal value and intrinsic value per share.

## Example: Adobe (May 2026)

### Base Case (Auto Share Decline)
```python
adobe = CompanyData(
    ticker="ADBE",
    name="Adobe Inc.",
    price=255.00,
    revenue=24.5,  # $24.5B
    shares=404.2,  # 404.2M shares
)

assumptions = Assumptions(
    shares_outstanding=404.2,
    annual_share_repurchase_millions=3.5,
    total_authorization_remaining_millions=3890,
    operating_margin_target=0.3995,
    tax_rate=0.15,
    beta=0.85,
    # ... other fields
)

result = run_fcff_valuation(adobe, assumptions)
# Intrinsic value uses final share count (369.2M after 10 years)
```

### With Competitive Risk Override
```python
competitive_assumptions = Assumptions(
    **{**assumptions.__dict__,
       'operating_margin_target_override': 0.37}  # Dial down from 39.95%
)

result = run_fcff_valuation(adobe, competitive_assumptions)
# Terminal margin = 37% instead of 39.95%
# Lower NOPAT → lower intrinsic value
```

### With Freemium Phase-Shift
```python
freemium_assumptions = Assumptions(
    **{**assumptions.__dict__,
       'revenue_phase_shift_year': 3.0}  # Dip at Year 3
)

result = run_fcff_valuation(adobe, freemium_assumptions)
# Year 3 revenue growth halved (intentional funnel dip)
# Year 4+ resume normal fade curve
```

### With CEO Transition Risk
```python
ceo_risk_assumptions = Assumptions(
    **{**assumptions.__dict__,
       'terminal_wacc_override': 0.103}  # 10.3% for execution risk
)

result = run_fcff_valuation(adobe, ceo_risk_assumptions)
# Terminal WACC elevated from ~8% to 10.3%
# Lower PV of terminal value
```

### Conservative Scenario (All Overrides)
```python
conservative = Assumptions(
    **{**assumptions.__dict__,
       'operating_margin_target_override': 0.37,  # Competitive pressure
       'revenue_phase_shift_year': 3.0,  # Freemium dip
       'terminal_wacc_override': 0.103}  # CEO risk
)

result = run_fcff_valuation(adobe, conservative)
# All three risks incorporated
# Lower margin + dipped revenue + higher WACC = conservative valuation
```

## Forecast Output

The forecast DataFrame now includes a "Shares Outstanding" column:

```python
result.forecast[['Year', 'Revenue', 'Operating Margin', 'Shares Outstanding', 'FCFF']]
```

| Year | Revenue | Op Margin | Shares | FCFF |
|------|---------|-----------|--------|------|
| 1    | 26.34   | 30.0%     | 400.7  | ...  |
| 2    | 28.17   | 32.4%     | 397.2  | ...  |
| 3    | 29.08   | 34.8%     | 393.7  | ...  |
| ...  | ...     | ...       | ...    | ...  |
| 10   | ...     | 39.95%    | 369.2  | ...  |

## Internal Implementation Details

### `forecast_shares_with_repurchases()`
Located before `run_fcff_valuation()` in `model_improved.py`:

```python
def forecast_shares_with_repurchases(
    initial_shares: float,
    annual_repurchase_millions: float,
    total_authorization_remaining_millions: float,
    forecast_years: int,
) -> list[float]:
    """Forecast share count decline from authorized buyback program."""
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
```

### Integration in `run_fcff_valuation()`

1. **Shares forecast initialized** (line ~395):
   ```python
   shares_forecast = forecast_shares_with_repurchases(
       initial_shares=assumptions.shares_outstanding,
       annual_repurchase_millions=assumptions.annual_share_repurchase_millions,
       total_authorization_remaining_millions=assumptions.total_authorization_remaining_millions,
       forecast_years=years,
   )
   ```

2. **Margin override applied** (line ~434):
   ```python
   margin_target = assumptions.operating_margin_target_override or assumptions.operating_margin_target
   margin = _fade(assumptions.operating_margin_start, margin_target, adoption_progress)
   ```

3. **Phase-shift applied** (line ~405):
   ```python
   if assumptions.revenue_phase_shift_year is not None and year == int(assumptions.revenue_phase_shift_year):
       growth = growth * 0.5  # 50% reduction in growth year
   ```

4. **Shares added to forecast** (line ~480):
   ```python
   rows.append({
       # ... existing fields ...
       "Shares Outstanding": shares_forecast[year - 1],
   })
   ```

5. **Final share count used in EPS** (line ~510):
   ```python
   final_shares = shares_forecast[-1] if shares_forecast else assumptions.shares_outstanding
   value_per_share = equity_value / final_shares if final_shares and final_shares > 0 else None
   ```

6. **Terminal WACC override** (Assumptions.stable_wacc property, line ~116):
   ```python
   if self.terminal_wacc_override is not None:
       return self.terminal_wacc_override
   ```

## Testing

Run automation layer tests:
```bash
uv run python test_automation_simple.py
```

Run full test suite (should pass all 40 tests):
```bash
uv run pytest tests/ -v
```

## Design Philosophy

- **Automation First:** All mechanical calculations run automatically
- **Override Optional:** Analyst can dial down any parameter based on narrative risks
- **No Silent Defaults:** Missing override field = auto calculation (no hidden assumptions)
- **Transparent Trades:** Each override shows impact on final valuation (compare scenarios)
- **Scenario Analysis:** Easy to A/B test base case vs. competitive risk vs. CEO risk vs. all-in conservative
