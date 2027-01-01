"""Rule-based tagging of headlines: instruments, countries, topics, event types and duplicate clusters."""

from __future__ import annotations

import re

from ..core.schemas import AssetClass, NewsItem
from ..storage.app import AppStore
from .sentiment import score

SUFFIX = re.compile(r",?\s+(inc|corp|corporation|company|companies|co|plc|ltd|limited|group|holdings?|international|technologies|incorporated|n\.?v|s\.?a|the)\.?$", re.I)
# Company names that are ordinary words; these match only with a ticker or corporate suffix.
AMBIGUOUS = {"target", "gap", "match", "block", "visa", "progressive", "southern", "principal", "global", "general", "public", "loews", "ball", "dover", "pool", "garmin", "news",
             "fox", "everest", "aon", "crown castle", "smith", "western", "american", "united", "national", "first", "near", "compound", "maker", "stellar", "the graph", "curve", "internet", "sui",
             "optimism", "render", "exchange", "artificial", "hedera", "cosmos", "ball corporation", "trade desk", "state street", "ppl", "ge", "ups"}
TOPICS = {"Monetary policy": r"\b(fed|fomc|ecb|boe|boj|central bank|rate (?:cut|hike|decision)s?|interest rates?|monetary policy|quantitative)\b",
          "Inflation": r"\b(inflation|cpi|pce|consumer prices|deflation)\b", "Labour": r"\b(jobs?|payrolls?|unemployment|jobless|wages?|layoffs?|strike)\b",
          "Earnings": r"\b(earnings|quarterly (?:results|profit)|revenue|eps|guidance|results)\b", "M&A": r"\b(merger|acqui\w+|takeover|buyout|bid for|deal to buy)\b",
          "Regulation": r"\b(sec|regulat\w+|antitrust|lawsuit|fined?|probe|charges|settle\w*|enforcement)\b", "Energy": r"\b(oil|crude|opec|natural gas|lng|refiner\w*|gasoline)\b",
          "Trade": r"\b(tariffs?|trade war|exports?|imports?|sanctions?|customs)\b", "Crypto": r"\b(bitcoin|crypto\w*|ethereum|stablecoins?|blockchain|token\w*)\b",
          "Geopolitics": r"\b(war|missile|ceasefire|election|invasion|military|nato)\b", "Technology": r"\b(ai|artificial intelligence|chips?|semiconductors?|cloud|software)\b",
          "Property": r"\b(housing|mortgages?|home (?:sales|prices)|real estate)\b", "Disaster": r"\b(hurricane|earthquake|flood\w*|wildfire|drought|storm)\b"}
EVENTS = {"Earnings release": r"\b(reports?|posts?|beats?|misses?)\b.*\b(earnings|profit|revenue|results|quarter)\b", "Guidance change": r"\b(raises?|cuts?|lowers?|lifts?|withdraws?)\b.*\b(guidance|outlook|forecast)\b",
          "Rate decision": r"\b(holds?|cuts?|raises?|hikes?|leaves?)\b.*\brates?\b", "Acquisition": r"\b(to (?:buy|acquire)|acquires?|merger|takeover)\b", "Buyback": r"\b(buyback|share repurchase)\b",
          "Dividend": r"\bdividend\b", "Bankruptcy": r"\b(bankruptcy|chapter 11|insolven\w+)\b", "Enforcement": r"\b(charges|fines?|sues|lawsuit|settle\w*)\b", "Security incident": r"\b(hack\w*|breach|exploit|stolen)\b",
          "Management change": r"\b(ceo|cfo|chair(?:man)?)\b.*\b(steps down|resigns?|appoint\w*|named|to leave)\b"}
_topics = {k: re.compile(v, re.I) for k, v in TOPICS.items()}
_events = {k: re.compile(v, re.I) for k, v in EVENTS.items()}
_stop = set("the a an of to in for on with by as is are at from and or after over up down new says say its it be will that this us how why what".split())


def short_name(name: str) -> str:
    prev = None
    name = re.sub(r"\s*\([^)]*\)|\s*Class [A-Z]\b.*", "", name).strip()
    while name != prev:
        prev, name = name, SUFFIX.sub("", name).strip().removesuffix(" &").strip()
    return name


class Tagger:
    def __init__(self, app: AppStore):
        self.app = app
        self.reload()

    def reload(self) -> None:
        names: dict[str, str] = {}
        for i in [*(e for e in self.app.instruments(AssetClass.EQUITY) if e.sector), *self.app.instruments(AssetClass.CRYPTO)]:
            n = short_name(i.name)
            if len(n) >= 3 and n.lower() not in AMBIGUOUS:
                names.setdefault(n, i.id)
        names |= {"Google": "equity:US:GOOGL", "Facebook": "equity:US:META", "Brent": "commodity:BRENT", "WTI": "commodity:WTI", "crude": "commodity:WTI", "gold": "commodity:GOLD",
                  "natural gas": "commodity:NATGAS", "VIX": "index:VIX", "S&P 500": "index:SPX"}
        self._names = names
        alternatives = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        self._pattern = re.compile(rf"(?<![\w&])({alternatives})(?![\w&])") if names else None

    def instruments(self, text: str) -> list[str]:
        found = {self._names[m] for m in self._pattern.findall(text)} if self._pattern else set()
        for ticker in re.findall(r"(?:\$|\((?:NYSE|NASDAQ|Nasdaq)(?::\s*))([A-Z]{1,5}(?:\.[A-Z])?)\b", text):
            inst = self.app.instrument(ticker)
            if inst:
                found.add(inst.id)
        return sorted(found)

    def tag(self, n: NewsItem) -> NewsItem:
        text = f"{n.headline}. {n.summary}"
        n.instruments = self.instruments(text)
        n.topics = [k for k, p in _topics.items() if p.search(text)] + [f"event:{k}" for k, p in _events.items() if p.search(n.headline)]
        n.sentiment = round(score(text).score, 3)
        return n


def signature(headline: str) -> set[str]:
    words = [w for w in re.findall(r"[a-z0-9$%.]+", headline.lower()) if w not in _stop]
    return {w[:6] for w in words}


def cluster(items: list[NewsItem], threshold: float = 0.45, hours: float = 48) -> list[list[NewsItem]]:
    """Group coverage of one event by headline overlap within a time window. The earliest story leads the group.

    A number that differs between two headlines blocks a merge, because "beats by 5%" and "beats by 9%" are different facts.
    """
    groups: list[tuple[set[str], list[NewsItem]]] = []
    for n in sorted(items, key=lambda x: x.published_at):
        sig = signature(n.headline)
        nums = {s for s in sig if any(c.isdigit() for c in s)}
        best, home = threshold, None
        for g in reversed(groups[-400:]):
            if (n.published_at - g[1][0].published_at).total_seconds() > hours * 3600:
                continue
            other = {s for s in g[0] if any(c.isdigit() for c in s)}
            if nums and other and not nums & other:
                continue
            j = len(sig & g[0]) / max(len(sig | g[0]), 1)
            if j >= best:
                best, home = j, g
        if home:
            home[1].append(n)
        else:
            groups.append((sig, [n]))
    return [g[1] for g in groups]
