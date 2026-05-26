from __future__ import annotations

import io
import re
import time
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
import yfinance as yf


DAMODARAN_MONTHLY_ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
DAMODARAN_COUNTRY_PREMIA_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/ctryprem.xlsx"
DAMODARAN_BETAS_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/betas.xls"
DAMODARAN_WACC_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/wacc.xls"
DAMODARAN_MARGIN_ROIC_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/mgnroc.xls"
DAMODARAN_CAPEX_URL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/capex.xls"

CACHE_DIR = Path(".cache/damodaran_auto")
USER_AGENT = "damodaran-auto-valuation/0.1 contact=local-user"


@dataclass(frozen=True)
class ErpSnapshot:
    date: pd.Timestamp
    sp500: float
    treasury_10y: float
    erp: float
    source_url: str


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.replace(",", "").replace("$", "").strip()
        if value in {"", "NA", "N/A", "-", "--"}:
            return None
        if value.endswith("%"):
            try:
                return float(value[:-1]) / 100
            except ValueError:
                return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if np.isnan(number) or np.isinf(number):
        return None
    return number


def _download(url: str, *, max_age_seconds: int = 24 * 60 * 60, force: bool = False) -> bytes:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", url.split("//", 1)[-1])
    cache_path = CACHE_DIR / safe_name
    if (
        not force
        and cache_path.exists()
        and time.time() - cache_path.stat().st_mtime < max_age_seconds
    ):
        return cache_path.read_bytes()

    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=45)
    response.raise_for_status()
    cache_path.write_bytes(response.content)
    return response.content


def _excel_file(url: str, *, force: bool = False) -> pd.ExcelFile:
    return pd.ExcelFile(io.BytesIO(_download(url, force=force)))


def load_monthly_erp(force: bool = False) -> tuple[ErpSnapshot, pd.DataFrame]:
    xl = _excel_file(DAMODARAN_MONTHLY_ERP_URL, force=force)
    raw = pd.read_excel(xl, sheet_name="Last 12 months data", header=0)
    raw = raw.rename(
        columns={
            "Date": "date",
            "S&P 500": "sp500",
            "10-year US Treasury": "treasury_10y",
            "ERP": "erp",
        }
    )
    raw["date"] = pd.to_datetime(raw["date"], errors="coerce")
    for col in ["sp500", "treasury_10y", "erp"]:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    data = raw.dropna(subset=["date", "treasury_10y", "erp"]).sort_values("date")
    latest = data.iloc[-1]
    snapshot = ErpSnapshot(
        date=latest["date"],
        sp500=float(latest["sp500"]),
        treasury_10y=float(latest["treasury_10y"]),
        erp=float(latest["erp"]),
        source_url=DAMODARAN_MONTHLY_ERP_URL,
    )
    return snapshot, data


def load_country_premia(force: bool = False) -> pd.DataFrame:
    xl = _excel_file(DAMODARAN_COUNTRY_PREMIA_URL, force=force)
    data = pd.read_excel(xl, sheet_name="ERPs by country", header=7)
    data = data.rename(
        columns={
            "Africa": "Region",
            "Total Equity Risk Premium": "Total ERP",
            "Country Risk Premium": "Country Risk Premium",
            "Sovereign CDS, net of Swiss CDS": "Sovereign CDS",
            "Total Equity Risk Premium2": "CDS Total ERP",
            "Country Risk Premium3": "CDS Country Risk Premium",
        }
    )
    keep = [
        "Country",
        "Region",
        "Moody's rating",
        "Rating-based Default Spread",
        "Total ERP",
        "Country Risk Premium",
        "Sovereign CDS",
        "CDS Total ERP",
        "CDS Country Risk Premium",
    ]
    data = data[[col for col in keep if col in data.columns]].copy()
    data = data.dropna(subset=["Country"])
    numeric_cols = [
        "Rating-based Default Spread",
        "Total ERP",
        "Country Risk Premium",
        "Sovereign CDS",
        "CDS Total ERP",
        "CDS Country Risk Premium",
    ]
    for col in numeric_cols:
        if col in data.columns:
            data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data[pd.to_numeric(data["Total ERP"], errors="coerce").notna()]
    return data.sort_values("Country").reset_index(drop=True)


def load_industry_betas(force: bool = False) -> pd.DataFrame:
    xl = _excel_file(DAMODARAN_BETAS_URL, force=force)
    data = pd.read_excel(xl, sheet_name="Industry Averages", header=9)
    data = data.rename(
        columns={
            "Industry Name": "Industry",
            "Number of firms": "Number of Firms",
            "Beta ": "Beta",
            "D/E Ratio": "Debt/Equity",
            "Effective Tax rate": "Effective Tax Rate",
            "Unlevered beta": "Unlevered Beta",
            "Cash/Firm value": "Cash/Firm Value",
            "Unlevered beta corrected for cash": "Cash Adjusted Unlevered Beta",
        }
    )
    data = data.dropna(subset=["Industry"])
    return data.reset_index(drop=True)


def load_industry_wacc(force: bool = False) -> pd.DataFrame:
    xl = _excel_file(DAMODARAN_WACC_URL, force=force)
    data = pd.read_excel(xl, sheet_name="Industry Averages", header=18)
    data = data.rename(
        columns={
            "Industry Name": "Industry",
            "Number of Firms": "Number of Firms",
            "E/(D+E)": "Equity Weight",
            "D/(D+E)": "Debt Weight",
            "Cost of debt": "Pre-tax Cost of Debt",
            "Cost of Debt": "Pre-tax Cost of Debt",
            "After-tax Cost of Debt": "After-tax Cost of Debt",
            "Cost of Capital": "Cost of Capital",
            "Tax Rate": "Tax Rate",
        }
    )
    data = data.dropna(subset=["Industry"])
    return data.reset_index(drop=True)


def load_margin_roic(force: bool = False) -> pd.DataFrame:
    xl = _excel_file(DAMODARAN_MARGIN_ROIC_URL, force=force)
    data = pd.read_excel(xl, sheet_name="Industry Averages", header=8)
    data = data.rename(
        columns={
            "Industry name": "Industry",
            "Number of firms": "Number of Firms",
            "After-tax Operating Margin": "After-tax Operating Margin",
            "Sales/ Invested Capital (LTM)": "Sales/Invested Capital",
            "Return on Capital": "Return on Capital",
        }
    )
    data = data.dropna(subset=["Industry"])
    return data.reset_index(drop=True)


def load_capex(force: bool = False) -> pd.DataFrame:
    xl = _excel_file(DAMODARAN_CAPEX_URL, force=force)
    data = pd.read_excel(xl, sheet_name="Industry Averages", header=7)
    data = data.rename(
        columns={
            "Industry Name": "Industry",
            "Number of Firms": "Number of Firms",
            "Net Cap Ex/Sales": "Net Capex/Sales",
            "Net Cap Ex/ EBIT (1-t)": "Net Capex/NOPAT",
            "Sales/ Invested Capital (LTM)": "Sales/Invested Capital",
        }
    )
    data = data.dropna(subset=["Industry"])
    return data.reset_index(drop=True)


def load_industry_dataset(force: bool = False) -> pd.DataFrame:
    betas = load_industry_betas(force=force)
    wacc = load_industry_wacc(force=force)
    margins = load_margin_roic(force=force)
    capex = load_capex(force=force)
    data = betas.merge(wacc, on="Industry", how="outer", suffixes=("", " WACC"))
    data = data.merge(margins, on="Industry", how="outer", suffixes=("", " Margin"))
    data = data.merge(capex, on="Industry", how="outer", suffixes=("", " Capex"))
    return data.sort_values("Industry").reset_index(drop=True)


def latest_treasury_from_yahoo() -> float | None:
    try:
        hist = yf.Ticker("^TNX").history(period="10d")
    except Exception:
        return None
    if hist.empty or "Close" not in hist:
        return None
    value = _to_float(hist["Close"].dropna().iloc[-1])
    if value is None:
        return None
    return value / 100


def _latest_value(df: pd.DataFrame | None, names: list[str]) -> float | None:
    if df is None or df.empty:
        return None
    index_lookup = {str(idx).lower(): idx for idx in df.index}
    for name in names:
        idx = index_lookup.get(name.lower())
        if idx is None:
            continue
        series = pd.to_numeric(df.loc[idx], errors="coerce").dropna()
        if not series.empty:
            return float(series.iloc[0])
    return None


def _series_values(df: pd.DataFrame | None, names: list[str]) -> list[float]:
    if df is None or df.empty:
        return []
    index_lookup = {str(idx).lower(): idx for idx in df.index}
    for name in names:
        idx = index_lookup.get(name.lower())
        if idx is None:
            continue
        series = pd.to_numeric(df.loc[idx], errors="coerce").dropna()
        return [float(x) for x in series.tolist()]
    return []


def _revenue_cagr(income_stmt: pd.DataFrame | None) -> float | None:
    values = _series_values(income_stmt, ["Total Revenue", "Operating Revenue"])
    values = [x for x in values if x and x > 0]
    if len(values) < 2:
        return None
    latest = values[0]
    oldest = values[min(len(values) - 1, 4)]
    years = min(len(values) - 1, 4)
    if oldest <= 0 or years <= 0:
        return None
    return (latest / oldest) ** (1 / years) - 1


def _safe_info_value(info: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = _to_float(info.get(key))
        if value is not None:
            return value
    return None


def fetch_company_data(ticker: str) -> dict[str, Any]:
    ticker = ticker.strip().upper()
    asset = yf.Ticker(ticker)
    errors: list[str] = []
    try:
        info = asset.info or {}
    except Exception as exc:
        info = {}
        errors.append(f"Yahoo info fetch failed: {exc}")

    def frame(getter: str) -> pd.DataFrame:
        try:
            value = getattr(asset, getter)
            return value if isinstance(value, pd.DataFrame) else pd.DataFrame()
        except Exception as exc:
            errors.append(f"Yahoo {getter} fetch failed: {exc}")
            return pd.DataFrame()

    income_stmt = frame("income_stmt")
    balance_sheet = frame("balance_sheet")
    cashflow = frame("cashflow")

    try:
        fast_info = dict(asset.fast_info)
    except Exception:
        fast_info = {}

    market_cap = _safe_info_value(info, "marketCap") or _to_float(fast_info.get("market_cap"))
    price = _safe_info_value(info, "currentPrice", "regularMarketPrice", "previousClose")
    if price is None:
        price = _to_float(fast_info.get("last_price"))
    shares = _latest_value(balance_sheet, ["Ordinary Shares Number", "Share Issued"])
    if shares is None and market_cap and price and price > 0:
        shares = market_cap / price
    if shares is None:
        shares = _safe_info_value(info, "sharesOutstanding", "impliedSharesOutstanding")

    revenue = _latest_value(income_stmt, ["Total Revenue", "Operating Revenue"])
    ebit = _latest_value(income_stmt, ["EBIT", "Operating Income"])
    interest_expense = _latest_value(income_stmt, ["Interest Expense", "Interest Expense Non Operating"])
    tax_expense = _latest_value(income_stmt, ["Tax Provision", "Income Tax Expense"])
    pretax_income = _latest_value(income_stmt, ["Pretax Income", "Income Before Tax"])
    net_income = _latest_value(income_stmt, ["Net Income", "Net Income Common Stockholders"])
    depreciation = _latest_value(cashflow, ["Depreciation And Amortization", "Depreciation"])
    capex = _latest_value(cashflow, ["Capital Expenditure", "Capital Expenditures"])
    change_wc = _latest_value(cashflow, ["Change In Working Capital", "Change In Other Working Capital"])
    operating_cash_flow = _latest_value(cashflow, ["Operating Cash Flow", "Total Cash From Operating Activities"])

    cash = _latest_value(
        balance_sheet,
        [
            "Cash Cash Equivalents And Short Term Investments",
            "Cash And Cash Equivalents",
            "Cash",
        ],
    )
    total_debt = _latest_value(balance_sheet, ["Total Debt"])
    if total_debt is None:
        current_debt = _latest_value(balance_sheet, ["Current Debt", "Current Debt And Capital Lease Obligation"]) or 0
        long_debt = _latest_value(balance_sheet, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"]) or 0
        total_debt = current_debt + long_debt if current_debt or long_debt else None
    minority_interest = _latest_value(balance_sheet, ["Minority Interest"])
    preferred_stock = _latest_value(balance_sheet, ["Preferred Stock Equity", "Preferred Shares Number"])
    invested_capital = _latest_value(balance_sheet, ["Invested Capital"])
    total_assets = _latest_value(balance_sheet, ["Total Assets"])
    total_liabilities = _latest_value(balance_sheet, ["Total Liabilities Net Minority Interest", "Total Liab"])

    if revenue is None:
        revenue = _safe_info_value(info, "totalRevenue")
    if total_debt is None:
        total_debt = _safe_info_value(info, "totalDebt")
    if cash is None:
        cash = _safe_info_value(info, "totalCash")
    if ebit is None:
        ebitda = _safe_info_value(info, "ebitda")
        if ebitda is not None and depreciation is not None:
            ebit = ebitda - depreciation

    operating_margin = ebit / revenue if revenue and ebit is not None and revenue != 0 else None
    effective_tax_rate = (
        tax_expense / pretax_income
        if tax_expense is not None and pretax_income and pretax_income > 0
        else None
    )
    if effective_tax_rate is not None and not (0 <= effective_tax_rate <= 0.5):
        effective_tax_rate = None
    sales_to_capital = revenue / invested_capital if revenue and invested_capital and invested_capital > 0 else None
    revenue_cagr = _revenue_cagr(income_stmt)

    return {
        "ticker": ticker,
        "name": info.get("longName") or info.get("shortName") or ticker,
        "currency": info.get("financialCurrency") or info.get("currency") or fast_info.get("currency"),
        "exchange": info.get("exchange"),
        "country": info.get("country"),
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "market_cap": market_cap,
        "price": price,
        "shares": shares,
        "beta": _safe_info_value(info, "beta"),
        "revenue": revenue,
        "ebit": ebit,
        "operating_margin": operating_margin,
        "interest_expense": abs(interest_expense) if interest_expense is not None else None,
        "tax_expense": tax_expense,
        "pretax_income": pretax_income,
        "net_income": net_income,
        "depreciation": depreciation,
        "capex": abs(capex) if capex is not None else None,
        "change_working_capital": change_wc,
        "operating_cash_flow": operating_cash_flow,
        "cash": cash,
        "total_debt": total_debt,
        "minority_interest": minority_interest,
        "preferred_stock": preferred_stock,
        "invested_capital": invested_capital,
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "sales_to_capital": sales_to_capital,
        "revenue_cagr": revenue_cagr,
        "raw_errors": errors,
    }


def match_industry(yahoo_industry: str | None, choices: list[str]) -> str | None:
    if not yahoo_industry or not choices:
        return None
    aliases = {
        "auto manufacturers": "Auto & Truck",
        "banks - diversified": "Bank (Money Center)",
        "banks - regional": "Banks (Regional)",
        "computer hardware": "Computers/Peripherals",
        "consumer electronics": "Computers/Peripherals",
        "electronic components": "Electronics (General)",
        "internet content & information": "Software (Internet)",
        "information technology services": "Computer Services",
        "scientific & technical instruments": "Electronics (General)",
        "semiconductors": "Semiconductor",
        "software - application": "Software (System & Application)",
        "software - infrastructure": "Software (System & Application)",
    }
    alias = aliases.get(yahoo_industry.casefold())
    if alias in choices:
        return alias
    normalized = {choice.lower(): choice for choice in choices}
    if yahoo_industry.lower() in normalized:
        return normalized[yahoo_industry.lower()]
    matches = get_close_matches(yahoo_industry, choices, n=1, cutoff=0.45)
    return matches[0] if matches else None


def pick_row(data: pd.DataFrame, key_col: str, value: str | None) -> dict[str, Any]:
    if data.empty or not value or key_col not in data:
        return {}
    exact = data[data[key_col].astype(str).str.casefold() == value.casefold()]
    if not exact.empty:
        return exact.iloc[0].to_dict()
    matches = get_close_matches(value, data[key_col].astype(str).tolist(), n=1, cutoff=0.65)
    if matches:
        return data[data[key_col].astype(str) == matches[0]].iloc[0].to_dict()
    return {}
