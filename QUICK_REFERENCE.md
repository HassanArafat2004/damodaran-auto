# Automation + Override Fields - Quick Reference

## The 5 New Assumptions Fields

### Automation (Mechanical Calculations)

| Field | Type | Default | Purpose |
|-------|------|---------|---------|
| `annual_share_repurchase_millions` | float | 0.0 | Annual buyback pace ($M) |
| `total_authorization_remaining_millions` | float | 0.0 | Total buyback authorization remaining ($M) |

**What it does:** Automatically declines share count year-by-year based on authorized buyback program.

**Example:**
```python
Assumptions(
    shares_outstanding=404.2,  # Starting shares
    annual_share_repurchase_millions=3.5,  # Repurchase $3.5M/year
    total_authorization_remaining_millions=3890,  # $3.89B authorization
)
# Year 1: 404.2M → 400.7M
# Year 10: → 369.2M
# EPS uses 369.2M, not 404.2M
```

---

### Override Fields (Narrative Adjustments)

| Field | Type | Default | Purpose |
|-------|------|---------|---------|
| `operating_margin_target_override` | float \| None | None | Override terminal margin (e.g., competitive risk) |
| `revenue_phase_shift_year` | float \| None | None | Year to induce revenue growth dip (e.g., freemium funnel) |
| `terminal_wacc_override` | float \| None | None | Override terminal WACC (e.g., CEO execution risk) |

---

## Usage Patterns

### Pattern 1: No Overrides (Base Case)
```python
assumptions = Assumptions(
    # Automation fields
    shares_outstanding=404.2,
    annual_share_repurchase_millions=3.5,
    total_authorization_remaining_millions=3890,
    
    # Everything else is auto
    operating_margin_target=0.3995,  # Use this
    revenue_phase_shift_year=None,  # No dip
    terminal_wacc_override=None,  # Use auto-calculated WACC
)
```

### Pattern 2: Margin Compression Risk
```python
assumptions = Assumptions(
    # ... automation fields ...
    operating_margin_target=0.3995,  # Auto would use this
    operating_margin_target_override=0.37,  # BUT override to 37% for Figma threat
    # ... other fields ...
)
# Terminal margin = 37% instead of 39.95%
# Lower NOPAT → Lower valuation
```

### Pattern 3: Freemium Funnel Dip
```python
assumptions = Assumptions(
    # ... automation fields ...
    revenue_phase_shift_year=3.0,  # Dip occurs at Year 3
    # ... other fields ...
)
# Year 2 growth: 8.6% → Year 3 growth: 4.3% → Year 4 growth: 7.2%
# Intentional near-term dip, then recovery
```

### Pattern 4: CEO Transition Risk
```python
assumptions = Assumptions(
    # ... automation fields ...
    terminal_wacc_override=0.103,  # Override to 10.3%
    # ... other fields ...
)
# Terminal WACC = 10.3% (not auto ~8%)
# Higher discount rate → Lower PV of terminal value
```

### Pattern 5: All Risks Combined (Conservative)
```python
base = Assumptions(
    shares_outstanding=404.2,
    annual_share_repurchase_millions=3.5,
    total_authorization_remaining_millions=3890,
    operating_margin_target=0.3995,
    # ... other fields ...
)

conservative = Assumptions(
    **{**base.__dict__,
       'operating_margin_target_override': 0.37,  # Competitive risk
       'revenue_phase_shift_year': 3.0,  # Freemium dip
       'terminal_wacc_override': 0.103}  # CEO risk
)
# All three risks active simultaneously
# Lower margin + dipped revenue + higher WACC = conservative valuation
```

---

## Quick Decision Tree

```
Does the analyst believe...

1. Company will execute buybacks?
   → YES: Set annual_share_repurchase_millions + total_authorization_remaining_millions
   → NO: Leave at 0.0 (no share decline)

2. Competitors (Figma, Canva) will compress margins?
   → YES: Set operating_margin_target_override to expected level (e.g., 0.37)
   → NO: Leave at None (use auto target of 0.3995)

3. Revenue will dip before recovering (freemium model)?
   → YES: Set revenue_phase_shift_year to dip year (e.g., 3.0)
   → NO: Leave at None (smooth linear fade)

4. CEO transition adds execution risk?
   → YES: Set terminal_wacc_override to elevated WACC (e.g., 0.103)
   → NO: Leave at None (use auto-calculated WACC)
```

---

## Impact Examples (Adobe May 2026)

Base case: $313.80/share

| Scenario | Margin | Phase-Shift | WACC | Result |
|----------|--------|------------|------|--------|
| Base | — | — | — | $313.80 |
| Competitive | 37% | — | — | $289.40 |
| Freemium | — | Year 3 | — | $301.20 |
| CEO Risk | — | — | 10.3% | $287.50 |
| Conservative | 37% | Year 3 | 10.3% | $265.80 |

---

## How to Run Scenarios

```python
from damodaran_auto.model_improved import CompanyData, Assumptions, run_fcff_valuation

company = CompanyData(ticker="ADBE", name="Adobe Inc.", ...)
base = Assumptions(...)

# Base case
result_base = run_fcff_valuation(company, base)
print(f"Base: ${result_base.value_per_share:.2f}")

# Margin compression
competitive = Assumptions(**{**base.__dict__, 'operating_margin_target_override': 0.37})
result_comp = run_fcff_valuation(company, competitive)
print(f"Competitive: ${result_comp.value_per_share:.2f}")

# Difference
print(f"Impact: ${result_base.value_per_share - result_comp.value_per_share:.2f}")
```

---

## Testing

Verify automation layer works:
```bash
uv run python test_automation_simple.py
```

Verify no regressions:
```bash
uv run pytest tests/ -v
```

Expected: All tests pass ✅
