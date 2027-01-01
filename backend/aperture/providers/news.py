"""Publisher RSS feeds and the GDELT index. Only headlines, short feed summaries and links are kept."""

from __future__ import annotations

import asyncio
import email.utils
import html
import logging
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pandas as pd
from defusedxml import ElementTree

from ..core.errors import ProviderError
from ..core.schemas import DatasetInfo, Freshness, NewsItem
from .base import Provider, ProviderInfo

log = logging.getLogger(__name__)
FEEDS = [  # publisher, url, source type, country
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", "official", "US"),
    ("SEC", "https://www.sec.gov/news/pressreleases.rss", "regulatory", "US"),
    ("ECB", "https://www.ecb.europa.eu/rss/press.html", "official", "EU"),
    ("Bank of England", "https://www.bankofengland.co.uk/rss/news", "official", "GB"),
    ("EIA", "https://www.eia.gov/rss/todayinenergy.xml", "official", "US"),
    ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml", "media", "GB"),
    ("CNBC", "https://www.cnbc.com/id/10001147/device/rss/rss.html", "media", "US"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories", "media", "US"),
    ("WSJ Markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", "media", "US"),
    ("Financial Times", "https://www.ft.com/markets?format=rss", "media", "GB"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", "media", "US"),
]


def strip_tags(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def parse_date(raw: str) -> datetime | None:
    try:
        when = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return when.replace(tzinfo=UTC) if when.tzinfo is None else when.astimezone(UTC)


def parse_feed(xml: str, publisher: str, kind: str, country: str) -> list[NewsItem]:
    root = ElementTree.fromstring(xml.lstrip("\ufeff \n\r\t"))
    for el in root.iter():
        el.tag = el.tag.split("}")[-1]
    out = []
    for node in [*root.iter("item"), *root.iter("entry")]:
        link = (node.findtext("link") or "").strip()
        if not link:
            link = next((n.get("href", "") for n in node.findall("link") if n.get("rel", "alternate") == "alternate"), "")
        title = strip_tags(node.findtext("title") or "")
        when = parse_date((node.findtext("pubDate") or node.findtext("date") or node.findtext("updated") or node.findtext("published") or "").strip())
        if urlsplit(link).scheme not in ("http", "https") or not title or when is None:
            continue
        out.append(NewsItem(url=link, headline=title, publisher=publisher, published_at=when, source_type=kind, country=country,
                            summary=strip_tags(node.findtext("description") or node.findtext("summary") or "")[:400],
                            author=strip_tags(node.findtext("creator") or "")[:80], provider="rss"))
    return out


class RssProvider(Provider):
    info = ProviderInfo(
        id="rss", name="Publisher RSS feeds", url="https://www.rssboard.org", licence="Each publisher's RSS terms (personal use)", terms_url="",
        redistribution="personal", attribution="Publisher named on every story", notes="Headline, feed summary and link only. Articles open at the publisher; paywalls apply.")
    hosts = (*{urlsplit(f[1]).hostname for f in FEEDS}, "feeds.bbci.co.uk", "www.ft.com")
    per_second, burst, freshness = 6, 12, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="rss.headlines", name="Financial headlines", provider="rss", description=", ".join(f[0] for f in FEEDS),
                            asset_classes=["equity", "macro", "crypto"], frequency="continuous", latency="minutes", licence="Publisher terms",
                            source_url="", restrictions="Personal use; no article text", used_by=["N", "CN", "FNG", "SRCH"])]

    async def fetch(self) -> tuple[list[NewsItem], dict[str, str]]:
        async def one(feed):
            try:
                xml = await self.http.text(feed[1])
                return feed[0], parse_feed(xml, feed[0], feed[2], feed[3]), ""
            except (ProviderError, ElementTree.ParseError, ValueError) as exc:
                return feed[0], [], str(exc) or type(exc).__name__

        results = await asyncio.gather(*(one(f) for f in FEEDS))
        return [n for _, items, _ in results for n in items], {name: err or "OK" for name, _, err in results}


class GdeltProvider(Provider):
    info = ProviderInfo(
        id="gdelt", name="GDELT Project", url="https://www.gdeltproject.org", licence="Open, unlimited use with citation", terms_url="https://www.gdeltproject.org/about.html#termsofuse",
        redistribution="attribution", attribution="The GDELT Project (https://www.gdeltproject.org/)", limits="1 request / 5 s")
    hosts = ("api.gdeltproject.org",)
    per_second, burst, freshness = 1 / 5.5, 1, Freshness.NEAR_REALTIME
    datasets = [DatasetInfo(id="gdelt.doc", name="Global news index", provider="gdelt", description="Worldwide coverage search, volume and tone timelines.",
                            asset_classes=["equity", "macro", "crypto", "commodity"], coverage="rolling 3 months", frequency="15 min", latency="15 min",
                            licence="Open with citation", source_url="https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/", used_by=["CN", "ATTN"])]
    BASE = "https://api.gdeltproject.org/api/v2/doc/doc"

    async def articles(self, query: str, limit: int = 60) -> list[NewsItem]:
        d = await self.http.json(self.BASE, {"query": f"{query} sourcelang:english", "mode": "ArtList", "maxrecords": limit, "format": "json", "sort": "DateDesc", "timespan": "7d"})
        return [NewsItem(url=a["url"], headline=strip_tags(a["title"]), publisher=a["domain"], country=a.get("sourcecountry", ""),
                         published_at=pd.to_datetime(a["seendate"], format="%Y%m%dT%H%M%SZ").to_pydatetime().replace(tzinfo=UTC),
                         source_type="aggregator", provider="gdelt") for a in d.get("articles", [])
                if urlsplit(a["url"]).scheme in ("http", "https")]

    async def timeline(self, query: str, mode: str) -> tuple[pd.Series, object]:
        d = await self.http.json(self.BASE, {"query": query, "mode": mode, "format": "json", "timespan": "3m"})
        lines = d.get("timeline", [])
        if not lines:
            raise ProviderError("gdelt: no coverage found")
        s = pd.Series({pd.to_datetime(p["date"], format="%Y%m%dT%H%M%SZ"): float(p["value"]) for p in lines[0]["data"]})
        return s, self.provenance(f"{mode}: {query}", self.info.url, s.index[-1])
