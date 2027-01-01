"""Statements, ratios and valuation from XBRL facts. Reported and calculated figures stay distinguishable."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..core.errors import InsufficientData


@dataclass(frozen=True)
class Line:
    name: str
    concepts: tuple[str, ...]  # first available wins, period by period
    statement: str
    flow: bool = True
    unit: str = "USD"


def _l(name, statement, concepts, flow=True, unit="USD"):
    return Line(name, tuple(concepts.split()), statement, flow, unit)


LINES = [
    _l("Revenue", "IS", "RevenueFromContractWithCustomerExcludingAssessedTax Revenues SalesRevenueNet RevenueFromContractWithCustomerIncludingAssessedTax SalesRevenueGoodsNet Revenue"),
    _l("Cost of revenue", "IS", "CostOfRevenue CostOfGoodsAndServicesSold CostOfGoodsSold CostOfSales"),
    _l("Gross profit", "IS", "GrossProfit"),
    _l("R&D", "IS", "ResearchAndDevelopmentExpense ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
    _l("SG&A", "IS", "SellingGeneralAndAdministrativeExpense GeneralAndAdministrativeExpense"),
    _l("Operating income", "IS", "OperatingIncomeLoss ProfitLossFromOperatingActivities"),
    _l("Interest expense", "IS", "InterestExpense InterestExpenseNonoperating InterestExpenseDebt FinanceCosts"),
    _l("Pre-tax income", "IS", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments ProfitLossBeforeTax"),
    _l("Income tax", "IS", "IncomeTaxExpenseBenefit"),
    _l("Net income", "IS", "NetIncomeLoss ProfitLoss"),
    _l("EPS basic", "IS", "EarningsPerShareBasic", unit="USD/shares"), _l("EPS diluted", "IS", "EarningsPerShareDiluted DilutedEarningsLossPerShare", unit="USD/shares"),
    _l("Diluted shares", "IS", "WeightedAverageNumberOfDilutedSharesOutstanding", unit="shares"),
    _l("Dividends per share", "IS", "CommonStockDividendsPerShareDeclared CommonStockDividendsPerShareCashPaid", unit="USD/shares"),
    _l("Cash", "BS", "CashAndCashEquivalentsAtCarryingValue CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents CashAndCashEquivalents", False),
    _l("Short-term investments", "BS", "MarketableSecuritiesCurrent ShortTermInvestments AvailableForSaleSecuritiesDebtSecuritiesCurrent", False),
    _l("Receivables", "BS", "AccountsReceivableNetCurrent ReceivablesNetCurrent", False), _l("Inventory", "BS", "InventoryNet Inventories", False),
    _l("Current assets", "BS", "AssetsCurrent CurrentAssets", False), _l("Goodwill", "BS", "Goodwill", False),
    _l("Intangibles", "BS", "IntangibleAssetsNetExcludingGoodwill FiniteLivedIntangibleAssetsNet", False), _l("Total assets", "BS", "Assets", False),
    _l("Payables", "BS", "AccountsPayableCurrent AccountsPayableTradeCurrent", False), _l("Short-term debt", "BS", "DebtCurrent LongTermDebtCurrent ShortTermBorrowings CommercialPaper", False),
    _l("Current liabilities", "BS", "LiabilitiesCurrent CurrentLiabilities", False), _l("Long-term debt", "BS", "LongTermDebtNoncurrent LongTermDebt LongTermDebtAndCapitalLeaseObligations", False),
    _l("Total liabilities", "BS", "Liabilities", False), _l("Equity", "BS", "StockholdersEquity StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest Equity", False),
    _l("Operating cash flow", "CF", "NetCashProvidedByUsedInOperatingActivities NetCashProvidedByUsedInOperatingActivitiesContinuingOperations CashFlowsFromUsedInOperatingActivities"),
    _l("Capital expenditure", "CF", "PaymentsToAcquirePropertyPlantAndEquipment PaymentsToAcquireProductiveAssets"),
    _l("D&A", "CF", "DepreciationDepletionAndAmortization DepreciationAmortizationAndAccretionNet DepreciationAndAmortization Depreciation"),
    _l("Stock compensation", "CF", "ShareBasedCompensation"), _l("Investing cash flow", "CF", "NetCashProvidedByUsedInInvestingActivities"),
    _l("Financing cash flow", "CF", "NetCashProvidedByUsedInFinancingActivities"), _l("Dividends paid", "CF", "PaymentsOfDividendsCommonStock PaymentsOfDividends"),
    _l("Buybacks", "CF", "PaymentsForRepurchaseOfCommonStock"), _l("Debt issued", "CF", "ProceedsFromIssuanceOfLongTermDebt ProceedsFromIssuanceOfDebt"),
    _l("Debt repaid", "CF", "RepaymentsOfLongTermDebt RepaymentsOfDebt"),
]
BY_NAME = {ln.name: ln for ln in LINES}
NON_ADDITIVE = {"EPS basic", "EPS diluted", "Diluted shares"}  # cannot be obtained by subtracting year-to-date figures


def income_flow(row: pd.Series) -> tuple[list[dict], list[dict]] | None:
    """Revenue followed down to net income as nodes and links that add up. None when the filed lines do not allow it.

    What the filing leaves between two lines is shown as an "other" amount, which is arithmetic on filed figures, not an estimate.
    """
    def at(name: str) -> float | None:
        v = row.get(name)
        return float(v) if v is not None and np.isfinite(v) else None

    rev, net, op, tax = at("Revenue"), at("Net income"), at("Operating income"), at("Income tax")
    if not rev or rev <= 0 or not net or net <= 0 or (op is not None and not 0 < op <= rev):
        return None
    tiny, col = rev * 0.004, 0
    nodes = [{"id": "rev", "label": "Revenue", "value": rev, "col": 0, "tone": "in"}]
    links: list[dict] = []

    def add(src: str, key: str, label: str, value: float, tone: str) -> None:
        if value > tiny:
            nodes.append({"id": key, "label": label, "value": value, "col": col, "tone": tone})
            links.append({"from": src, "to": key, "value": value})

    base, left = "rev", rev
    cost, gross = at("Cost of revenue"), at("Gross profit")
    if op is not None:
        if cost and gross and cost > 0 and gross >= op and abs(rev - cost - gross) <= rev * 0.01:
            col += 1
            add(base, "gross", "Gross profit", gross, "keep")
            add(base, "cost", "Cost of sales", rev - gross, "cost")
            base, left = "gross", gross
        col += 1
        add(base, "op", "Operating profit", op, "keep")
        known = [(k, n, v) for k, n in (("rd", "R&D"), ("sga", "Selling and admin")) if (v := at({"rd": "R&D", "sga": "SG&A"}[k])) and v > 0]
        if sum(v for *_, v in known) > left - op + tiny:
            known = []  # the lines overlap or the profit includes other income, so they cannot be split
        for k, n, v in known:
            add(base, k, n, v, "cost")
        add(base, "otherop", "Other operating" if known else "Operating costs", left - op - sum(v for *_, v in known), "cost")
        base, left = "op", op
    col += 1
    tax = tax if tax and tax > 0 else 0.0
    gap = left - tax - net
    extra = -gap if gap < -tiny else 0.0
    if extra >= net:
        return None
    nodes.append({"id": "net", "label": "Net income", "value": net, "col": col, "tone": "keep"})
    links.append({"from": base, "to": "net", "value": net - extra})
    add(base, "tax", "Income tax", tax, "cost")
    add(base, "rest", "Interest and other" if op is not None else "All other costs", gap, "cost")
    if extra:
        nodes.append({"id": "extra", "label": "Other income", "value": extra, "col": col - 1, "tone": "in"})
        links.append({"from": "extra", "to": "net", "value": extra})
    return nodes, links


def _rows(facts: pd.DataFrame, concept: str, unit: str) -> pd.DataFrame:
    f = facts[(facts["concept"] == concept) & (facts["unit"] == unit)]
    return f.assign(s=pd.to_datetime(f["start"]), e=pd.to_datetime(f["end"]), filed=f["filed"].fillna(""))


def statement(facts: pd.DataFrame, period: str = "annual", as_of: str | None = None) -> dict:
    """Pivot facts to line x period end.

    ``as_of`` limits facts to those filed by that date, giving a point-in-time view without look-ahead.
    Quarters that are not filed directly (Q4, and most cash-flow quarters) are derived from year-to-date figures and flagged.
    """
    if as_of:
        facts = facts[facts["filed"] <= as_of]
    values: dict[str, dict] = {}
    derived: set[tuple[str, pd.Timestamp]] = set()
    restated: list[dict] = []
    source: dict[tuple[str, pd.Timestamp], str] = {}
    for line in LINES:
        got: dict[pd.Timestamp, float] = {}
        for concept in line.concepts:
            f = _rows(facts, concept, line.unit)
            if f.empty:
                continue
            if not line.flow:
                pick = f[f["form"].str.startswith(("10-K", "20-F", "40-F"))] if period == "annual" else f
                pairs = pick.sort_values("filed").groupby("e")
                series, first = pairs["value"].last(), pairs["value"].first()
            else:
                f = f.assign(days=(f["e"] - f["s"]).dt.days)
                lo, hi = (340, 385) if period == "annual" else (75, 105)
                pairs = f[f["days"].between(lo, hi)].sort_values("filed").groupby("e")
                series, first = pairs["value"].last(), pairs["value"].first()
                if period == "quarterly" and line.name not in NON_ADDITIVE:
                    ytd = f[f["days"].between(75, 385)].sort_values("filed").drop_duplicates(["s", "e"], keep="last").sort_values(["s", "e"])
                    for _, g in ytd.groupby("s"):
                        ends, vals = list(g["e"]), list(g["value"])
                        for i in range(1, len(ends)):
                            if 75 <= (ends[i] - ends[i - 1]).days <= 105 and ends[i] not in series.index:
                                series.loc[ends[i]] = vals[i] - vals[i - 1]
                                derived.add((line.name, ends[i]))
            for end, v in series.items():
                if end not in got:
                    got[end] = float(v)
                    source[(line.name, end)] = concept
                    if end in first.index and (line.name, end) not in derived and abs(first[end] - v) > 0.005 * max(abs(v), 1e-9):
                        restated.append({"line": line.name, "period": end, "first": float(first[end]), "latest": float(v), "change": float(v / first[end] - 1) if first[end] else np.nan})
        if got:
            values[line.name] = got
    if "Revenue" not in values and "Net income" not in values:
        raise InsufficientData("Filed XBRL facts contain no recognisable income statement")
    table = pd.DataFrame(values).T
    anchor = [n for n in ("Revenue", "Net income", "Operating cash flow") if n in table.index]
    keep = table.loc[anchor].notna().any()
    table = table.loc[:, keep].sort_index(axis=1)
    table = table.reindex([ln.name for ln in LINES if ln.name in table.index])
    return {"table": table, "derived": derived, "restated": [r for r in restated if r["period"] in table.columns], "source": source, "period": period}


def _g(t: pd.DataFrame, name: str) -> pd.Series:
    return t.loc[name] if name in t.index else pd.Series(np.nan, t.columns)


def ratios(stmt: dict) -> pd.DataFrame:
    """Terminal calculations. Missing inputs give a missing ratio; optional items (short-term debt, investments) count as zero only when the core item exists."""
    t = stmt["table"]
    lag = 1 if stmt["period"] == "annual" else 4
    scale = 1 if stmt["period"] == "annual" else 4  # simple annualisation of quarterly flows in return ratios
    rev, ni, op, cfo = _g(t, "Revenue"), _g(t, "Net income"), _g(t, "Operating income"), _g(t, "Operating cash flow")
    gross = _g(t, "Gross profit").fillna(rev - _g(t, "Cost of revenue"))
    ebitda = op + _g(t, "D&A")
    fcf = cfo - _g(t, "Capital expenditure")
    ltd, std = _g(t, "Long-term debt"), _g(t, "Short-term debt")
    debt = (ltd.fillna(0) + std.fillna(0)).where(ltd.notna() | std.notna())
    cash = _g(t, "Cash") + _g(t, "Short-term investments").fillna(0)
    eq, assets, cl = _g(t, "Equity"), _g(t, "Total assets"), _g(t, "Current liabilities")
    tax = (_g(t, "Income tax") / _g(t, "Pre-tax income")).clip(0, 0.5)
    invested = debt.fillna(0) + eq - cash
    avg = lambda s: (s + s.shift(lag)) / 2  # noqa: E731
    pos = lambda s: s.where(s > 0)  # noqa: E731
    growth = lambda s: s / pos(s.shift(lag)) - 1  # noqa: E731
    return pd.DataFrame({
        "Gross margin": gross / rev, "Operating margin": op / rev, "Net margin": ni / rev, "FCF margin": fcf / rev, "EBITDA": ebitda, "Free cash flow": fcf, "Total debt": debt, "Net debt": debt - cash,
        "ROE": ni * scale / pos(avg(eq)), "ROA": ni * scale / avg(assets), "ROIC": op * (1 - tax) * scale / pos(avg(invested)), "Asset turnover": rev * scale / avg(assets),
        "Current ratio": _g(t, "Current assets") / cl, "Quick ratio": (cash + _g(t, "Receivables")) / cl, "Debt / equity": debt / pos(eq), "Net debt / EBITDA": (debt - cash) / pos(ebitda * scale),
        "Interest coverage": op / pos(_g(t, "Interest expense")), "Revenue growth": growth(rev), "Net income growth": growth(ni), "EPS growth": growth(_g(t, "EPS diluted")),
        "Payout ratio": _g(t, "Dividends paid") / pos(ni), "SBC / revenue": _g(t, "Stock compensation") / rev, "Accruals / assets": (ni - cfo) * scale / avg(assets)}).T


def piotroski(stmt: dict) -> list[tuple[str, bool | None]]:
    """F-score (Piotroski 2000), latest year against the previous one. None marks a test whose inputs are missing."""
    t, r = stmt["table"], ratios(stmt)
    if t.shape[1] < 2:
        return []
    a, b = t.columns[-1], t.columns[-2]
    assets = _g(t, "Total assets")
    lever, shares = _g(t, "Long-term debt") / assets, _g(t, "Diluted shares")

    def test(ok: bool, *inputs) -> bool | None:
        return bool(ok) if all(pd.notna(i) for i in inputs) else None

    ni, cfo = _g(t, "Net income")[a], _g(t, "Operating cash flow")[a]
    roa = _g(t, "Net income") / assets
    pair = lambda s: (s[a], s[b])  # noqa: E731
    return [("Net income positive", test(ni > 0, ni)), ("Operating cash flow positive", test(cfo > 0, cfo)), ("Return on assets rising", test(roa[a] > roa[b], *pair(roa))),
            ("Cash flow exceeds net income", test(cfo > ni, cfo, ni)), ("Leverage falling", test(lever[a] < lever[b], *pair(lever))),
            ("Current ratio rising", test(r.loc["Current ratio", a] > r.loc["Current ratio", b], *pair(r.loc["Current ratio"]))),
            ("No share dilution", test(shares[a] <= shares[b] * 1.001, *pair(shares))),
            ("Gross margin rising", test(r.loc["Gross margin", a] > r.loc["Gross margin", b], *pair(r.loc["Gross margin"]))),
            ("Asset turnover rising", test((_g(t, "Revenue") / assets)[a] > (_g(t, "Revenue") / assets)[b], *pair(_g(t, "Revenue") / assets)))]


def ttm(stmt: dict) -> dict[str, float]:
    """Trailing twelve months from the last four quarters; balance-sheet items from the latest quarter."""
    t = stmt["table"]
    if t.shape[1] < 4:
        raise InsufficientData("Fewer than four quarters on file")
    last = t.iloc[:, -4:]
    if (last.columns[-1] - last.columns[0]).days > 300:
        raise InsufficientData("The last four quarters on file are not consecutive")
    out = {}
    for name in t.index:
        line, row = BY_NAME[name], last.loc[name]
        if name == "Diluted shares" or not line.flow:
            v = row.dropna()
            out[name] = float(v.iloc[-1]) if len(v) else np.nan
        else:
            out[name] = float(row.sum()) if row.notna().all() else np.nan
    if np.isnan(out.get("EPS diluted", np.nan)) and out.get("Diluted shares"):
        out["EPS diluted"] = out.get("Net income", np.nan) / out["Diluted shares"]  # Q4 EPS is not filed separately
    return out


def valuation(price: float, x: dict[str, float], growth: float | None = None) -> dict[str, float]:
    g = lambda k, d=np.nan: v if (v := x.get(k, np.nan)) == v else d  # noqa: E731
    shares = g("Diluted shares")
    cap = price * shares
    debt = g("Long-term debt", 0) + g("Short-term debt", 0)
    ev = cap + debt - g("Cash", 0) - g("Short-term investments", 0)
    ebitda, fcf = g("Operating income") + g("D&A"), g("Operating cash flow") - g("Capital expenditure")
    ratio = lambda a, b: a / b if b > 0 else np.nan  # noqa: E731 - multiples of negative earnings are not meaningful
    pe = ratio(price, g("EPS diluted"))
    return {"Market cap": cap, "Enterprise value": ev, "P/E": pe, "P/S": ratio(cap, g("Revenue")), "P/B": ratio(cap, g("Equity")), "EV/EBITDA": ratio(ev, ebitda), "EV/EBIT": ratio(ev, g("Operating income")),
            "EV/FCF": ratio(ev, fcf), "PEG": pe / (growth * 100) if growth and growth > 0 else np.nan, "FCF yield": fcf / cap, "Earnings yield": g("Net income") / cap,
            "Dividend yield": g("Dividends per share") / price, "Buyback yield": g("Buybacks", 0) / cap}


def reverse_dcf(cap_net: float, fcf: float, discount: float = 0.09, terminal: float = 0.025, years: int = 10) -> float:
    """Growth rate in free cash flow over ``years`` that would justify today's enterprise value."""
    from scipy.optimize import brentq

    if fcf <= 0 or cap_net <= 0:
        raise InsufficientData("Reverse DCF needs positive free cash flow and enterprise value")

    def value(g: float) -> float:
        t = np.arange(1, years + 1)
        flows = fcf * (1 + g) ** t
        return float((flows / (1 + discount) ** t).sum() + flows[-1] * (1 + terminal) / (discount - terminal) / (1 + discount) ** years) - cap_net

    return float(brentq(value, -0.9, 2.0))
