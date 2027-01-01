"""A made-up world for tests: every provider's documented response shape, filled with generated numbers.

Nothing here is market data. The company is fictional and prices come from a seeded random walk.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import numpy as np
import pandas as pd

NOW = pd.Timestamp(datetime.now(UTC)).tz_localize(None).normalize()
CIK = 999001


def walk(name: str, index: pd.DatetimeIndex, start: float, vol: float) -> np.ndarray:
    """The same name and date always give the same value, whichever window is asked for."""
    full = pd.date_range("2015-01-01", NOW, freq="D")
    rng = np.random.default_rng(sum(map(ord, name)))
    market = np.random.default_rng(1).normal(0, vol * 0.7, len(full))
    path = start * np.exp(np.cumsum(market + rng.normal(0, vol * 0.7, len(full))) - 0.0)
    return np.round(pd.Series(path, full).reindex(index).to_numpy(), 6)


def ohlc(name: str, index: pd.DatetimeIndex, start=100.0, vol=0.02) -> list[list[float]]:
    c = walk(name, index, start, vol)
    o = walk(name, index - pd.Timedelta(days=1), start, vol)
    o = np.where(np.isfinite(o), o, c)
    return [[a, max(a, b) * 1.01, min(a, b) * 0.99, b] for a, b in zip(o, c, strict=True)]


def ms(t: pd.Timestamp) -> int:
    return int(t.tz_localize("UTC").timestamp() * 1000)


def to_csv(header: list, rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def zipped(name: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, text)
    return buf.getvalue()


# -- company facts -----------------------------------------------------------------------------------------
QUARTERS = pd.date_range(end=NOW - pd.Timedelta(days=50), periods=20, freq="QE")
ENTRIES = {  # concept -> (value per quarter as a share of revenue, unit)
    "RevenueFromContractWithCustomerExcludingAssessedTax": 1.0, "CostOfRevenue": 0.6, "GrossProfit": 0.4, "OperatingIncomeLoss": 0.2, "NetIncomeLoss": 0.15,
    "ResearchAndDevelopmentExpense": 0.08, "NetCashProvidedByUsedInOperatingActivities": 0.22, "PaymentsToAcquirePropertyPlantAndEquipment": 0.05,
    "PaymentsOfDividends": 0.03, "PaymentsForRepurchaseOfCommonStock": 0.04, "IncomeTaxExpenseBenefit": 0.04}
BALANCE = {"Assets": 6.0, "AssetsCurrent": 2.0, "LiabilitiesCurrent": 1.0, "StockholdersEquity": 3.0, "CashAndCashEquivalentsAtCarryingValue": 0.8, "LongTermDebtNoncurrent": 1.2, "InventoryNet": 0.3}


def revenue(q: pd.Timestamp) -> float:
    return round(1e9 * 1.02 ** ((q.year - 2020) * 4 + q.quarter))


def company_facts() -> dict:
    facts: dict = {}
    for c, share in ENTRIES.items():
        rows = []
        for q in QUARTERS:
            first = pd.Timestamp(q.year, 1, 1)
            filed = (q + pd.Timedelta(days=35)).strftime("%Y-%m-%d")
            form = "10-K" if q.month == 12 else "10-Q"
            cash = c.startswith(("Net", "Pay")) and c != "NetIncomeLoss"
            ytd = [x for x in QUARTERS if x.year == q.year and x <= q]
            if len(ytd) == q.quarter:
                rows.append({"start": f"{first:%Y-%m-%d}", "end": f"{q:%Y-%m-%d}", "val": sum(revenue(x) * share for x in ytd), "form": form, "fy": q.year, "fp": "FY" if form == "10-K" else f"Q{q.quarter}", "filed": filed, "accn": "0"})
            if q.month != 12 and not cash:
                rows.append({"start": f"{q - pd.offsets.QuarterEnd(1) + pd.Timedelta(days=1):%Y-%m-%d}", "end": f"{q:%Y-%m-%d}", "val": revenue(q) * share, "form": form, "fy": q.year, "fp": f"Q{q.quarter}", "filed": filed, "accn": "0"})
        facts[c] = {"label": c, "units": {"USD": rows}}
    for c, share in BALANCE.items():
        facts[c] = {"label": c, "units": {"USD": [{"end": f"{q:%Y-%m-%d}", "val": revenue(q) * share, "form": "10-K" if q.month == 12 else "10-Q", "fy": q.year, "fp": "", "filed": f"{q + pd.Timedelta(days=35):%Y-%m-%d}", "accn": "0"} for q in QUARTERS]}}
    eps = [{**r, "val": r["val"] * 0.15 / 1e8 / 0.15 * 0.15} for r in facts["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]]
    facts["EarningsPerShareDiluted"] = {"label": "EPS", "units": {"USD/shares": eps}}
    facts["WeightedAverageNumberOfDilutedSharesOutstanding"] = {"label": "Shares", "units": {"shares": [{**r, "val": 1e8} for r in eps]}}
    return {"cik": CIK, "entityName": "Example Widgets Inc", "facts": {"us-gaap": facts}}


def filings() -> dict:
    rows = []
    for i, q in enumerate(QUARTERS[::-1]):
        f = q + pd.Timedelta(days=35)
        form = "10-K" if q.month == 12 else "10-Q"
        rows.append((form, f, q, f"doc{i}.htm", "", form))
        rows.append(("8-K", f - pd.Timedelta(days=3), q, f"release{i}.htm", "2.02,9.01", "8-K"))
    rows.append(("4", NOW - pd.Timedelta(days=9), NOW - pd.Timedelta(days=10), "xslF345X05/form4.xml", "", "FORM 4"))
    rows.append(("13F-HR", NOW - pd.Timedelta(days=30), QUARTERS[-1], "primary_doc.xml", "", "13F"))
    rows.sort(key=lambda r: r[1], reverse=True)
    keys = ("form", "filingDate", "reportDate", "primaryDocument", "items", "primaryDocDescription")
    recent = {k: [f"{r[i]:%Y-%m-%d}" if i in (1, 2) else r[i] for r in rows] for i, k in enumerate(keys)}
    recent["accessionNumber"] = [f"0000999001-26-{i:06d}" for i in range(len(rows))]
    recent["acceptanceDateTime"] = [f"{r[1]:%Y-%m-%d}T21:05:00.000Z" for r in rows]
    return {"cik": str(CIK), "name": "Example Widgets Inc", "sic": "3490", "sicDescription": "Widgets", "tickers": ["WDGT"], "filings": {"recent": recent}}


FORM4 = """<?xml version="1.0"?><ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>Sample Person</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner><nonDerivativeTable><nonDerivativeTransaction>
<transactionDate><value>2026-01-05</value></transactionDate><transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>50.5</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>5000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""
INFOTABLE = """<?xml version="1.0"?><n1:informationTable xmlns:n1="http://www.sec.gov/edgar/document/thirteenf/informationtable">
<n1:infoTable><n1:nameOfIssuer>EXAMPLE WIDGETS</n1:nameOfIssuer><n1:titleOfClass>COM</n1:titleOfClass><n1:cusip>000000001</n1:cusip><n1:value>3000000</n1:value><n1:shrsOrPrnAmt><n1:sshPrnamt>60000</n1:sshPrnamt></n1:shrsOrPrnAmt></n1:infoTable>
<n1:infoTable><n1:nameOfIssuer>SAMPLE FOODS</n1:nameOfIssuer><n1:titleOfClass>COM</n1:titleOfClass><n1:cusip>000000002</n1:cusip><n1:value>1000000</n1:value><n1:shrsOrPrnAmt><n1:sshPrnamt>9000</n1:sshPrnamt></n1:shrsOrPrnAmt></n1:infoTable></n1:informationTable>"""


def filing_text(i: int) -> str:
    mood = "Demand was strong and margins improved." if i % 2 else "Demand weakened and we may face uncertain pricing pressure and possible impairment."
    para = f"{mood} We sell widgets to industrial customers. Artificial intelligence may change our cost structure. " * 12
    return f"<html><body><script>ignored()</script><h2>Item 1A. Risk Factors</h2><p>{para}</p><h2>Item 7. Management Discussion</h2><p>{'Inventory levels were stable and debt was refinanced. ' * 40}</p></body></html>"


# -- router ------------------------------------------------------------------------------------------------
def github(path: str) -> str:
    bdays = pd.bdate_range("2018-01-01", NOW - pd.Timedelta(days=2))
    months = pd.date_range("2000-01-01", NOW - pd.Timedelta(days=40), freq="MS")
    if "vix-daily" in path:
        return to_csv(["DATE", "OPEN", "HIGH", "LOW", "CLOSE"], ([f"{d:%m/%d/%Y}", *r] for d, r in zip(bdays, ohlc("VIX", bdays, 18, 0.03), strict=True)))
    if "exchange-rates" in path:
        rates = {"Euro": 0.9, "Japan": 150, "United Kingdom": 0.8, "Switzerland": 0.88, "Australia": 1.5, "Canada": 1.35, "China": 7.1, "India": 84, "Mexico": 18, "Sweden": 10, "Norway": 10.5, "New Zealand": 1.65}
        return to_csv(["Date", "Country", "Exchange rate"], ([f"{d:%Y-%m-%d}", c, v] for c, s in rates.items() for d, v in zip(bdays, walk(c, bdays, s, 0.003), strict=True)))
    for key, start, idx in (("brent", 80, bdays), ("wti", 75, bdays), ("natural-gas", 3, bdays), ("gold", 1500, months), ("bond-yields", 4, months)):
        if key in path:
            col = "Rate" if key == "bond-yields" else "Price"
            idx = idx[idx >= "2015-01-01"]
            return to_csv(["Date", col], ([f"{d:%Y-%m-%d}", v] for d, v in zip(idx, walk(key, idx, start, 0.01), strict=True)))
    if "s-and-p-500/" in path:
        idx = months[months >= "2015-01-01"]
        return to_csv(["Date", "SP500", "Dividend", "Earnings", "Consumer Price Index", "Long Interest Rate", "Real Price", "Real Dividend", "Real Earnings", "PE10"], ([f"{d:%Y-%m-%d}", v, 60, 200, 300, 4, v, 60, 200, 30] for d, v in zip(idx, walk("SPX", idx, 4000, 0.005), strict=True)))
    if "cpi-us" in path:
        return to_csv(["Date", "Index", "Inflation"], ([f"{d:%Y-%m-%d}", 170 * 1.002**i, 0.2] for i, d in enumerate(months)))
    if "nasdaq-listed" in path:
        return "Symbol,Security Name\nWDGT,Example Widgets Inc - Common Stock\nSMPL,Sample Index ETF\n"
    if "other-listed" in path:
        return "ACT Symbol,Company Name,Security Name,Exchange,CQS Symbol,ETF,Round Lot Size,Test Issue,NASDAQ Symbol\nFOOD,Sample Foods Corp,Sample Foods Corp Common Stock,N,FOOD,N,100.0,N,FOOD\n"
    if "constituents" in path:
        return f"Symbol,Security,GICS Sector,GICS Sub-Industry,Headquarters Location,Date added,CIK,Founded\nWDGT,Example Widgets Inc,Industrials,Machinery,\"Nowhere, XX\",2020-01-01,{CIK},1999\nFOOD,Sample Foods Corp,Consumer Staples,Packaged Foods,\"Nowhere, XX\",2020-01-01,999002,1998\n"
    if "gdp" in path or "inflation" in path:
        return to_csv(["Country Name", "Country Code", "Year", "Value"], ([c, c, y, 2.0 + y % 5] for c in ("USA", "GBR") for y in range(1990, 2025)))
    raise KeyError(path)


def bucket(q: dict, path: str) -> httpx.Response:
    if "prefix" in q:
        p = q["prefix"][0]
        names: list[str] = []
        if "monthly/klines" in p or "fundingRate" in p:
            stem = p if p.endswith("-") else p + p.rstrip("/").split("/")[-1] + "-fundingRate-"
            names = [f"{stem}{m}.zip" for m in pd.period_range(NOW - pd.Timedelta(days=1000), NOW - pd.offsets.MonthEnd(1), freq="M")]
        else:
            month = pd.Period(p[-7:], "M")
            names = [f"{p}-{d:%d}.zip" for d in pd.date_range(month.start_time, min(month.end_time.normalize(), NOW - pd.Timedelta(days=1)))]
        body = "".join(f"<Contents><Key>{n}</Key></Contents>" for n in names)
        return httpx.Response(200, text=f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>{body}</ListBucketResult>')
    stem = path.rsplit("/", 1)[-1][:-4]
    sym = stem.split("-")[0]
    date = stem.split("-1d-")[-1] if "-1d-" in stem else stem.split("-metrics-")[-1] if "metrics" in stem else stem[-7:]
    days = pd.date_range(date, periods=1) if len(date) == 10 else pd.date_range(pd.Period(date, "M").start_time, pd.Period(date, "M").end_time.normalize())
    if "metrics" in stem:
        text = to_csv(["create_time", "symbol", "sum_open_interest", "sum_open_interest_value", "count_toptrader_long_short_ratio", "sum_toptrader_long_short_ratio", "count_long_short_ratio", "sum_taker_long_short_vol_ratio"], [[f"{date} 23:55:00", sym, 1000, 1e9 + days[0].day * 1e7, 1.1, 1.2, 1.5, 0.95]])
    elif "fundingRate" in stem:
        text = to_csv(["calc_time", "funding_interval_hours", "last_funding_rate"], [[ms(d + pd.Timedelta(hours=h)), 8, 0.0001] for d in days for h in (0, 8, 16)])
    else:
        rows = [[ms(d) * (1000 if d.year >= 2025 else 1), *r, 10, ms(d) + 86399999, 1000 * r[3], 5, 5, 500, 0] for d, r in zip(days, ohlc(sym, days, 100, 0.03), strict=True)]
        text = "\n".join(",".join(map(str, r)) for r in rows)
    return httpx.Response(200, content=zipped(stem + ".csv", text))


def treasury(q: dict, path: str) -> str:
    year = int(path.split("/")[-2])
    days = pd.bdate_range(f"{year}-01-01", min(pd.Timestamp(year, 12, 31), NOW - pd.Timedelta(days=1)))[::-1]
    if "real" in q["type"][0]:
        return to_csv(["Date", "5 YR", "7 YR", "10 YR", "20 YR", "30 YR"], ([f"{d:%m/%d/%Y}", 1.5, 1.6, 1.8, 2.0, 2.1] for d in days))
    drift = {d: v for d, v in zip(days, walk("UST", days, 1, 0.004), strict=True)}
    base = [4.3, 4.3, 4.25, 4.2, 4.0, 3.9, 3.9, 4.0, 4.1, 4.3, 4.7, 4.6]
    return to_csv(["Date", "1 Mo", "2 Mo", "3 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr", "30 Yr"], ([f"{d:%m/%d/%Y}", *(round(b * drift[d], 2) for b in base)] for d in days))


def deribit(q: dict) -> dict:
    kind, cur = q["kind"][0], q["currency"][0]
    out = []
    for days in (7, 30, 90):
        e = f"{NOW + pd.Timedelta(days=days):%d%b%y}".upper().lstrip("0")
        if kind == "future":
            out.append({"instrument_name": f"{cur}-{e}", "mark_price": 100 * (1 + days / 5000), "estimated_delivery_price": 100.0, "open_interest": 5e6, "volume_usd": 1e6})
        else:
            for k in range(60, 145, 5):
                iv = 50 + 0.02 * (k - 100) ** 2 - 0.1 * (k - 100)
                out += [{"instrument_name": f"{cur}-{e}-{k}-{t}", "mark_iv": iv, "bid_price": 0.01, "ask_price": 0.02, "mark_price": 0.015, "open_interest": 100 + k, "volume": 5, "underlying_price": 100.0} for t in "CP"]
    if kind == "future":
        out.append({"instrument_name": f"{cur}-PERPETUAL", "mark_price": 100.1, "estimated_delivery_price": 100.0, "open_interest": 9e6, "volume_usd": 9e6})
    return {"result": out}


def feed() -> str:
    t = datetime.now(UTC)
    rows = [("Example Widgets beats estimates and raises guidance", 1), ("Example Widgets Inc raises guidance after results beat estimates", 2), ("Bitcoin falls as traders cut risk", 3), ("Central bank holds rates steady", 5)]
    items = "".join(f"<item><title>{h}</title><link>https://news.example/{i}</link><pubDate>{(t - timedelta(hours=a)):%a, %d %b %Y %H:%M:%S} GMT</pubDate><description>Made-up story for tests.</description></item>" for i, (h, a) in enumerate(rows))
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{items}</channel></rss>'


def respond(request: httpx.Request) -> httpx.Response:
    u = urlsplit(str(request.url))
    q, host, path = parse_qs(u.query, keep_blank_values=True), u.hostname, u.path
    js = lambda x: httpx.Response(200, content=json.dumps(x, default=str), headers={"content-type": "application/json"})  # noqa: E731
    txt = lambda x: httpx.Response(200, text=x)  # noqa: E731
    iso = datetime.now(UTC).isoformat()
    span = pd.date_range(end=NOW, periods=900)
    if host == "raw.githubusercontent.com":
        return txt(github(path))
    if host == "s3-ap-northeast-1.amazonaws.com":
        return bucket(q, path)
    if host == "api.exchange.coinbase.com":
        if path.endswith("ticker"):
            return js({"price": "101.5", "bid": "101.4", "ask": "101.6", "volume": "1234", "time": iso})
        if path == "/products/stats":
            return js({f"{c}-USD": {"stats_24hour": {"open": "100", "high": "103", "low": "99", "last": last, "volume": "1234"}} for c, last in (("BTC", "101.5"), ("ETH", "50"))})
        if path.endswith("stats"):
            return js({"open": "100", "high": "103", "low": "99", "last": "101.5", "volume": "1234"})
        if path.endswith("book"):
            return js({"bids": [[str(100 - i * 0.05), "500", 1] for i in range(200)], "asks": [[str(100.05 + i * 0.05), "400", 1] for i in range(200)], "time": iso})
        days = pd.date_range(q["start"][0][:10], q["end"][0][:10])
        return js([[ms(d) // 1000, r[2], r[1], r[0], r[3], 50] for d, r in zip(days, ohlc(path.split("/")[2], days), strict=True)][::-1])
    if host == "api.kraken.com":
        pair = q["pair"][0]
        if path.endswith("Ticker"):
            return js({"error": [], "result": {pair: {"a": ["50.2", "1", "1"], "b": ["50.0", "1", "1"], "c": ["50.1", "1"], "v": ["10", "20"], "h": ["51", "52"], "l": ["49", "48"], "o": "49.5"}}})
        days = pd.date_range(end=NOW, periods=700)
        return js({"error": [], "result": {pair: [[ms(d) // 1000, *map(str, r), "0", "100", 5] for d, r in zip(days, ohlc(pair, days, 50, 0.015), strict=True)], "last": 0}})
    if host == "www.okx.com":
        row = {"funding-rate": {"fundingRate": "0.0001", "fundingTime": str(ms(NOW) + 86400000)}, "open-interest": {"oiCcy": "1000", "oiUsd": "100000"}, "index-tickers": {"idxPx": "100"}, "ticker": {"last": "100.1"}}
        return js({"code": "0", "data": [row[path.split("/")[-1]]]})
    if host == "www.deribit.com":
        if "volatility" in path:
            return js({"result": {"data": [[ms(d), 50, 52, 48, 51] for d in span], "continuation": None}})
        return js(deribit(q))
    if host == "home.treasury.gov":
        return txt(treasury(q, path))
    if host == "api.fiscaldata.treasury.gov":
        if "auctions" in path:
            return js({"data": [{"auction_date": f"{NOW - pd.Timedelta(days=7 * i):%Y-%m-%d}", "issue_date": "2026-01-01", "maturity_date": "2036-01-01", "security_type": "Note", "security_term": "10-Year", "cusip": f"00000000{i % 9}", "offering_amt": "42000000000", "high_yield": "null" if i == 0 else "4.2", "high_investment_rate": "null", "bid_to_cover_ratio": "null" if i == 0 else "2.5", "total_tendered": "1", "total_accepted": "1"} for i in range(20)]})
        return js({"data": [{"record_date": f"{d:%Y-%m-%d}", "tot_pub_debt_out_amt": "36000000000000.00", "debt_held_public_amt": "1", "intragov_hold_amt": "1"} for d in span[::-1][:400]]})
    if host == "markets.newyorkfed.org":
        if path.endswith("latest.json"):
            return js({"refRates": [{"effectiveDate": f"{NOW:%Y-%m-%d}", "type": t, "percentRate": 4.3, "volumeInBillions": 100, "percentPercentile1": 4.2, "percentPercentile99": 4.4} for t in ("SOFR", "EFFR")]})
        ref = path.split("/")[-2]
        days = pd.bdate_range("2018-04-02", NOW)
        return js({"refRates": [{"effectiveDate": f"{d:%Y-%m-%d}", "type": ref, "percentRate": round(v, 2)} for d, v in zip(days, walk(ref, days, 4, 0.002), strict=True)]})
    if host == "www.financialresearch.gov":
        days = pd.bdate_range("2018-01-01", NOW)
        return txt(to_csv(["Date", "OFR FSI", "Credit", "Equity valuation", "Safe assets", "Funding", "Volatility"], ([f"{d:%Y-%m-%d}", *([round(np.sin(i / 50), 3)] * 6)] for i, d in enumerate(days))))
    if host == "api.worldbank.org":
        ids = path.split("/")[3].split(";")
        ids = ["US", "GB", "JP", "1W"] if ids == ["all"] else ids
        return js([{"page": 1}, [{"country": {"id": c}, "date": str(y), "value": 2.0 + y % 4 + i} for i, c in enumerate(ids) for y in range(1995, 2025)]])
    if host == "api.db.nomics.world":
        if path.endswith("/search"):
            return js({"results": {"docs": [{"provider_code": "XX", "code": "CPI", "name": "Made-up prices", "nb_series": 3}]}})
        idx = pd.date_range("2015-01-01", NOW - pd.Timedelta(days=40), freq="MS")
        return js({"series": {"docs": [{"series_name": "Made-up series", "@frequency": "monthly", "period_start_day": [f"{d:%Y-%m-%d}" for d in idx], "value": [100 * 1.002**i for i in range(len(idx))]}]}})
    if host == "api.bls.gov":
        months = pd.date_range(end=NOW.normalize() - pd.Timedelta(days=35), periods=36, freq="MS")
        data = [{"year": str(d.year), "period": f"M{d.month:02d}", "value": f"{4 + d.month / 100:.2f}"} for d in months[::-1]]
        return js({"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": [{"seriesID": path.split("/")[-1], "data": data}]}})
    if host == "publicreporting.cftc.gov":
        return js([{"report_date_as_yyyy_mm_dd": f"{NOW - pd.Timedelta(days=7 * i + 3):%Y-%m-%d}T00:00:00.000", "open_interest_all": "100000", "noncomm_positions_long_all": str(30000 + 100 * (i % 50)), "noncomm_positions_short_all": "25000", "comm_positions_long_all": "40000", "comm_positions_short_all": "45000"} for i in range(200)])
    if host == "cdn.finra.org":
        if int(path[-6:-4]) % 5 == 0:  # as on holidays
            return httpx.Response(403, text="AccessDenied")
        return txt("Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n20260102|WDGT|40|1|100|Q\n")
    if host in ("data.sec.gov", "www.sec.gov"):
        if "/Archives/" in path and "@" not in request.headers["user-agent"]:
            return httpx.Response(403, text="Undeclared Automated Tool")
        if "companyfacts" in path:
            return js(company_facts()) if str(CIK) in path else httpx.Response(404)
        if "submissions" in path:
            return js(filings())
        if path.endswith("company_tickers.json"):
            return js({"0": {"cik_str": CIK, "ticker": "WDGT", "title": "Example Widgets Inc"}})
        if path.endswith("index.json"):
            return js({"directory": {"item": [{"name": "primary_doc.xml"}, {"name": "infotable.xml"}, {"name": "ex99-1.htm"}]}})
        if path.endswith("infotable.xml"):
            return txt(INFOTABLE)
        if path.endswith("form4.xml"):
            return txt(FORM4)
        if path.endswith(".rss"):
            return txt(feed())
        if path.endswith("ex99-1.htm"):
            return txt("<p>Example Widgets reported results.</p><p>For the first quarter of fiscal 2027 the company expects revenue of $1.60 billion to $1.70 billion.</p><p>The company raised its full-year gross margin outlook to approximately 41%.</p><p>These forward-looking statements involve risks and uncertainties; actual revenue may differ by 10%.</p>")
        return txt(filing_text(int("".join(c for c in path.split("/")[-1] if c.isdigit()) or 0)))
    if host == "api.gdeltproject.org":
        if q["mode"][0] == "ArtList":
            return js({"articles": [{"url": "https://news.example/g1", "title": "Example Widgets opens plant", "domain": "news.example", "sourcecountry": "US", "seendate": f"{datetime.now(UTC) - timedelta(hours=4):%Y%m%dT%H%M%SZ}"}]})
        return js({"timeline": [{"data": [{"date": f"{d:%Y%m%dT000000Z}", "value": 1 + d.day / 30} for d in span[-90:]]}]})
    if host == "api.alternative.me":
        return js({"data": [{"value": str(40 + d.day), "timestamp": str(ms(d) // 1000)} for d in span[::-1]]})
    if host == "api.blockchain.info":
        return js({"name": path.split("/")[-1], "values": [{"x": ms(d) // 1000, "y": 1000 + i} for i, d in enumerate(span)]})
    if host == "mempool.space":
        return js({"recommended": {"fastestFee": 5, "halfHourFee": 4, "hourFee": 3}, "mempool": {"count": 1000, "vsize": 5000000}, "difficulty-adjustment": {"difficultyChange": 1.5, "remainingBlocks": 900}}[path.split("/")[-1]])
    if host == "api.llama.fi":
        return js([{"name": "Pool", "category": "Lending", "tvl": 1e9, "change_1d": 1, "change_7d": 2, "mcap": 5e8, "chains": ["A"]}] if "protocols" in path else [{"date": ms(d) // 1000, "tvl": 1e11 + i * 1e7} for i, d in enumerate(span)])
    if host == "stablecoins.llama.fi":
        return js([{"date": str(ms(d) // 1000), "totalCirculatingUSD": {"peggedUSD": 2e11 + i * 1e8}} for i, d in enumerate(span)])
    if host == "mba.tuck.dartmouth.edu":
        days = pd.bdate_range("2018-01-01", NOW - pd.Timedelta(days=45))
        cols = ["Mom"] if "Momentum" in path else ["Mkt-RF", "SMB", "HML", "RMW", "CMA", "RF"]
        rng = np.random.default_rng(3)
        body = "\n".join(f"{d:%Y%m%d}," + ",".join(f"{0.01 if c == 'RF' else x:.2f}" for c, x in zip(cols, rng.normal(0, 1, len(cols)), strict=True)) for d in days)
        return httpx.Response(200, content=zipped("f.csv", f"Made-up factors\n\n,{','.join(cols)}\n{body}\n\nCopyright\n"))
    if host == "api.gleif.org":
        return js({"data": [{"id": "00000000000000000000", "attributes": {"entity": {"legalName": {"name": "EXAMPLE WIDGETS INC"}, "jurisdiction": "US-DE", "status": "ACTIVE", "headquartersAddress": {"city": "Nowhere", "country": "US"}}}}]})
    if host == "api.openalex.org":
        return js({"group_by": [{"key": str(y), "count": y - 2000} for y in range(2010, 2026)]} if "group_by" in q else {"results": [{"id": "https://openalex.org/W1", "title": "A made-up paper", "publication_year": 2020, "cited_by_count": 5, "doi": None}]})
    if host == "earthquake.usgs.gov":
        return js({"features": [{"properties": {"time": ms(NOW), "mag": 5.1, "place": "Nowhere", "url": "https://earthquake.usgs.gov/x", "tsunami": 0}}]})
    if host == "api.weather.gov":
        return js({"features": [{"properties": {"event": "Test Warning", "severity": "Severe", "areaDesc": "Nowhere County", "ends": iso}}]})
    if host == "api.open-meteo.com":
        return js([{"daily": {"temperature_2m_max": [20.0] * 21, "temperature_2m_min": [10.0] * 21, "precipitation_sum": [1.0] * 21}} for _ in q["latitude"][0].split(",")])
    if host == "api.carbonintensity.org.uk":
        return js({"data": {"generationmix": [{"fuel": "wind", "perc": 40.0}, {"fuel": "gas", "perc": 60.0}]}} if "generation" in path else {"data": [{"from": iso, "intensity": {"forecast": 100, "actual": 98, "index": "low"}}]})
    if host == "data-api.ecb.europa.eu":
        days = pd.bdate_range("2018-01-01", NOW)
        return txt(to_csv(["KEY", "TIME_PERIOD", "OBS_VALUE"], (["x", f"{d:%Y-%m-%d}", v] for d, v in zip(days, walk(path, days, 1.1, 0.003), strict=True))))
    if host == "www.bankofengland.co.uk" and "iadb" in path:
        return txt("DATE,IUDBEDR\n01 Jul 2026,4.25\n02 Jul 2026,4.0\n")
    if path.endswith((".xml", ".html", ".rss")) or "rss" in (path + u.query):
        return txt(feed())
    return httpx.Response(404, text="not part of the fake world")


def transport(broken: set[str] | None = None) -> httpx.MockTransport:
    """``broken`` names hosts that refuse connections; {"*"} breaks everything."""
    def handler(request: httpx.Request) -> httpx.Response:
        if broken and ("*" in broken or request.url.host in broken):
            raise httpx.ConnectError("refused", request=request)
        return respond(request)
    return httpx.MockTransport(handler)
