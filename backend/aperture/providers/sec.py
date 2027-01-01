"""SEC EDGAR: company facts (XBRL), filings, insider transactions and 13F holdings."""

from __future__ import annotations

import html
import re
from datetime import date

import pandas as pd
from defusedxml import ElementTree

from ..core.errors import NotFound, ProviderError
from ..core.schemas import DatasetInfo, Fact, Freshness
from .base import Provider, ProviderInfo

BLOCK = re.compile(r"</?(p|div|tr|table|h[1-6]|li|br|ul|ol|section)\b[^>]*>", re.I)


def html_to_text(raw: str) -> str:
    """Visible text of a filing, one block per line. Inline-XBRL headers and scripts are removed."""
    raw = re.sub(r"(?is)<(script|style|ix:header|head)\b.*?</\1>", " ", raw)
    raw = BLOCK.sub("\n", raw)
    raw = html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw)).replace("\xa0", " ")
    lines = (re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines())
    return "\n".join(ln for ln in lines if ln)


class NeedsContact(ProviderError):
    """The user has not given the contact the SEC asks for."""


class SecProvider(Provider):
    info = ProviderInfo(
        id="sec", name="SEC EDGAR", url="https://www.sec.gov/edgar", licence="US Government site; filings are public",
        terms_url="https://www.sec.gov/about/privacy-information", redistribution="public-domain",
        limits="10 requests/s; clients must identify themselves",
        notes="Filing documents need a contact address: SET contact, or APERTURE_CONTACT. It is sent to sec.gov only.")
    hosts = ("data.sec.gov", "www.sec.gov")
    per_second, burst, freshness = 5, 4, Freshness.HISTORICAL
    datasets = [
        DatasetInfo(id="sec.facts", name="XBRL company facts", provider="sec", description="Every tagged number in 10-K, 10-Q, 20-F and 8-K filings, as reported.",
                    asset_classes=["equity"], coverage="2009-", frequency="per filing", latency="minutes", units="as filed", licence="Public",
                    source_url="https://www.sec.gov/search-filings/edgar-application-programming-interfaces", used_by=["FA", "EARN", "EQS", "DVD", "RV"]),
        DatasetInfo(id="sec.filings", name="Filings and exhibits", provider="sec", description="Filing index and documents.",
                    asset_classes=["equity", "etf"], coverage="1993-", frequency="continuous", latency="minutes", licence="Public",
                    source_url="https://www.sec.gov/search-filings", used_by=["FIL", "SRCH", "LANG", "GRAPH"]),
        DatasetInfo(id="sec.form4", name="Insider transactions", provider="sec", description="Form 4 non-derivative transactions.",
                    asset_classes=["equity"], frequency="continuous", latency="within 2 business days of trade", licence="Public",
                    source_url="https://www.sec.gov/search-filings", used_by=["INS", "GRAPH"]),
        DatasetInfo(id="sec.13f", name="Institutional holdings", provider="sec", description="13F-HR information tables by manager.",
                    asset_classes=["equity"], frequency="quarterly", latency="up to 45 days after quarter end", units="USD", licence="Public",
                    source_url="https://www.sec.gov/search-filings", used_by=["HOLD"])]

    def request_headers(self):
        contact = self.settings.contact
        return {"User-Agent": f"ApertureTerminal/0.1 ({contact})"} if contact else {}

    def set_contact(self, contact: str) -> None:
        self.settings.contact = contact
        self.http.set_headers(self.request_headers())

    async def _archive(self, url: str):
        """A filing document. The SEC refuses these to automated tools that do not declare a contact."""
        r = await self.http.get(url, ok_missing=True, missing=(403, 404))
        if r.status_code == 403:
            if not self.settings.contact:
                raise NeedsContact("The SEC only gives filing documents to tools that declare a contact. Enter SET contact and an email address it can reach you at; it is sent to sec.gov only.")
            raise ProviderError("sec: refused the request (HTTP 403). It may be limiting traffic from your network; try again in ten minutes.")
        if r.status_code == 404:
            raise ProviderError("sec: document not found")
        return r

    async def submissions(self, cik: str) -> dict:
        r = await self.http.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", ok_missing=True)
        if r.status_code == 404:
            raise NotFound(f"SEC has no filer with CIK {cik}")
        return r.json()

    async def ticker_map(self) -> dict[str, str]:
        d = await self.http.json("https://www.sec.gov/files/company_tickers.json")
        return {v["ticker"].upper(): str(v["cik_str"]) for v in d.values()}

    async def filings(self, cik: str, forms: set[str] | None = None, limit: int = 60) -> list[dict]:
        sub = await self.submissions(cik)
        recent = pd.DataFrame(sub["filings"]["recent"])
        if forms:
            recent = recent[recent["form"].isin(forms)]
        out = []
        for r in recent.head(limit).to_dict("records"):
            acc = r["accessionNumber"].replace("-", "")
            base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc}"
            out.append({"form": r["form"], "filed": r["filingDate"], "period": r.get("reportDate", ""), "items": r.get("items", ""),
                        "description": r.get("primaryDocDescription") or r["form"], "accession": r["accessionNumber"],
                        "url": f"{base}/{r['primaryDocument']}", "base": base, "accepted": r.get("acceptanceDateTime", "")})
        return out

    async def document(self, url: str) -> str:
        return html_to_text((await self._archive(url)).text)

    async def releases(self, cik: str, limit: int = 4) -> list[dict]:
        """Earnings releases: exhibit 99 of 8-K filings under item 2.02."""
        out = []
        for f in [f for f in await self.filings(cik, {"8-K"}, 200) if "2.02" in f["items"]][:limit]:
            index = (await self._archive(f"{f['base']}/index.json")).json()
            names = [i["name"] for i in index["directory"]["item"] if i["name"].lower().endswith((".htm", ".html", ".txt"))]
            exhibit = next((n for n in names if re.search(r"ex[-_]?\d{0,3}[-_]?99|99[-_.]?(?:0?1)\b|exhibit99|press|release|earnings", n, re.I)), None)
            out.append({**f, "exhibit": f"{f['base']}/{exhibit}" if exhibit else ""})
        return out

    async def facts(self, cik: str, entity: str) -> list[Fact]:
        r = await self.http.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json", ok_missing=True)
        if r.status_code == 404:
            raise NotFound(f"SEC publishes no XBRL facts for {entity}")
        out = []
        for taxonomy in ("us-gaap", "ifrs-full", "dei"):
            for concept, body in r.json().get("facts", {}).get(taxonomy, {}).items():
                for unit, rows in body.get("units", {}).items():
                    for x in rows:
                        out.append(Fact(entity=entity, concept=concept, label=(body.get("label") or concept)[:120], unit=unit,
                                        start=x.get("start"), end=x["end"], value=float(x["val"]), form=x.get("form", ""),
                                        fiscal_year=x.get("fy"), fiscal_period=x.get("fp") or "", filed=x.get("filed", ""),
                                        accession=x.get("accn", "")))
        if not out:
            raise NotFound(f"no usable XBRL facts for {entity}")
        return out

    async def insider(self, cik: str, limit: int = 25) -> list[dict]:
        rows, failed = [], ""
        filings = await self.filings(cik, {"4"}, limit)
        for f in filings:
            url = re.sub(r"/xsl[^/]+/", "/", f["url"])  # the raw XML sits beside the styled view
            try:
                rows += [{**t, "filed": f["filed"], "url": f["url"]} for t in parse_form4((await self._archive(url)).text)]
            except NeedsContact:
                raise
            except (ElementTree.ParseError, ProviderError) as exc:
                failed = str(exc) or type(exc).__name__
        if failed and not rows:  # an empty list would read as "no insider trades"
            raise ProviderError(f"None of {len(filings)} Form 4 filings could be read: {failed}")
        return rows

    async def holdings_13f(self, cik: str) -> tuple[pd.DataFrame, dict]:
        filings = await self.filings(cik, {"13F-HR"}, 1)
        if not filings:
            raise NotFound(f"CIK {cik} has no 13F-HR filing")
        f = filings[0]
        index = (await self._archive(f"{f['base']}/index.json")).json()
        names = [i["name"] for i in index["directory"]["item"] if i["name"].lower().endswith(".xml") and "primary_doc" not in i["name"]]
        if not names:
            raise ProviderError("sec: 13F information table not found")
        return parse_13f((await self._archive(f"{f['base']}/{names[0]}")).text, f["period"]), f


def _local(root):
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    return root


def parse_form4(xml: str) -> list[dict]:
    root = _local(ElementTree.fromstring(xml))
    text = lambda node, path: (node.findtext(path) or "").strip()  # noqa: E731
    owner = text(root, "reportingOwner/reportingOwnerId/rptOwnerName")
    rel = root.find("reportingOwner/reportingOwnerRelationship")
    role = ""
    if rel is not None:
        flag = lambda tag: text(rel, tag).lower() in ("1", "true")  # noqa: E731
        role = text(rel, "officerTitle") or ("Director" if flag("isDirector") else "10% owner" if flag("isTenPercentOwner") else "")
    out = []
    for t in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        num = lambda path, t=t: float(text(t, path) or "nan")  # noqa: E731
        out.append({"owner": owner, "role": role, "date": text(t, "transactionDate/value"), "code": text(t, "transactionCoding/transactionCode"),
                    "side": text(t, "transactionAmounts/transactionAcquiredDisposedCode/value"),
                    "shares": num("transactionAmounts/transactionShares/value"),
                    "price": num("transactionAmounts/transactionPricePerShare/value"),
                    "after": num("postTransactionAmounts/sharesOwnedFollowingTransaction/value")})
    return out


def parse_13f(xml: str, period: str) -> pd.DataFrame:
    root = _local(ElementTree.fromstring(xml))
    rows = [{"issuer": (n.findtext("nameOfIssuer") or "").strip(), "class": n.findtext("titleOfClass"), "cusip": n.findtext("cusip"),
             "value": float(n.findtext("value") or 0), "shares": float(n.findtext("shrsOrPrnAmt/sshPrnamt") or 0),
             "put_call": n.findtext("putCall") or ""} for n in root.iter("infoTable")]
    df = pd.DataFrame(rows)
    if df.empty:
        raise ProviderError("sec: empty 13F information table")
    if period and date.fromisoformat(period) < date(2022, 12, 31):
        df["value"] *= 1000  # values were reported in thousands before 2023
    df = df.groupby(["cusip", "put_call"], as_index=False).agg({"issuer": "first", "class": "first", "value": "sum", "shares": "sum"})
    return df.sort_values("value", ascending=False).reset_index(drop=True)
