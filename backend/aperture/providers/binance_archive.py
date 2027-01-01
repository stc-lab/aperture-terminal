"""Binance's published historical archive (data.binance.vision), read from its public bucket."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from datetime import timedelta

import pandas as pd
from defusedxml import ElementTree

from ..core.errors import ProviderError
from ..core.schemas import DatasetInfo, Freshness, utcnow
from .base import Provider, ProviderInfo

BUCKET = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
METRICS = {"oi": "sum_open_interest_value", "ls": "count_long_short_ratio", "taker": "sum_taker_long_short_vol_ratio"}
METRIC_DAYS = 120  # each day is one file, so first load is bounded


class BinanceArchiveProvider(Provider):
    info = ProviderInfo(
        id="binance_archive", name="Binance public data archive", url="https://data.binance.vision",
        licence="CC-BY-NC-SA-4.0 with Binance Vision Dataset Terms",
        terms_url="https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md",
        redistribution="non-commercial", attribution="Binance Vision", limits="none published",
        notes="Non-commercial research and personal own-account use only. Files appear the day after.")
    hosts = ("s3-ap-northeast-1.amazonaws.com",)
    per_second, burst, concurrency = 80, 32, 24
    datasets = [
        DatasetInfo(id="binance_archive.klines", name="Spot daily candles", provider="binance_archive",
                    description="Daily OHLCV for USDT pairs.", asset_classes=["crypto"], coverage="2017-", frequency="daily",
                    latency="next day", units="USDT", licence="CC-BY-NC-SA-4.0", source_url="https://data.binance.vision",
                    restrictions="Non-commercial", used_by=["GP", "MKT", "BRTH", "CORR", "FNG", "ML", "CSCR"]),
        DatasetInfo(id="binance_archive.funding", name="Perpetual funding rates", provider="binance_archive",
                    description="USD-M perpetual funding, summed per day. Published monthly.", asset_classes=["crypto"],
                    coverage="2020-", frequency="daily", latency="up to 1 month", units="% per day", licence="CC-BY-NC-SA-4.0",
                    source_url="https://data.binance.vision", restrictions="Non-commercial", used_by=["FUND", "FNG"]),
        DatasetInfo(id="binance_archive.metrics", name="Open interest and positioning", provider="binance_archive",
                    description="USD-M open interest, long/short account ratio and taker ratio; last print of each day.",
                    asset_classes=["crypto"], coverage="last 120 days on first load", frequency="daily", latency="next day",
                    units="USD / ratio", licence="CC-BY-NC-SA-4.0", source_url="https://data.binance.vision",
                    restrictions="Non-commercial", used_by=["FUND", "FNG"]),
    ]

    async def _keys(self, prefix: str) -> list[str]:
        out, marker = [], ""
        for _ in range(5):
            xml = await self.http.text(BUCKET, {"prefix": prefix, "marker": marker, "delimiter": "/"})
            root = ElementTree.fromstring(xml)
            ns = root.tag.split("}")[0] + "}"
            keys = [k.text for k in root.iter(ns + "Key")]
            out += [k for k in keys if k and k.endswith(".zip")]
            if root.findtext(ns + "IsTruncated") != "true" or not keys:
                break
            marker = keys[-1]
        return out

    async def _csv(self, key: str) -> list[list[str]]:
        payload = (await self.http.get(f"{BUCKET}/{key}")).content
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as z:
                info = z.infolist()[0]
                if info.file_size > 50_000_000:
                    raise ProviderError("binance_archive: unexpectedly large member")
                text = z.read(info).decode()
        except zipfile.BadZipFile as exc:
            raise ProviderError("binance_archive: corrupt archive") from exc
        return [line.split(",") for line in text.splitlines() if line]

    async def _gather(self, keys: list[str]) -> list[list[str]]:
        parts = await asyncio.gather(*(self._csv(k) for k in keys))
        return [row for part in parts for row in part]

    async def bars(self, inst, start=None):
        ref = inst.refs[self.id]
        now = pd.Timestamp(utcnow()).tz_localize(None)
        since = pd.Timestamp(start) if start else now - pd.Timedelta(days=365 * 5)
        if ref.startswith("um:funding:"):
            symbol = ref.split(":")[2]
            keys = [k for k in await self._keys(f"data/futures/um/monthly/fundingRate/{symbol}/")
                    if re.search(r"(\d{4}-\d{2})\.zip$", k).group(1) >= since.strftime("%Y-%m")]
            rows = [r for r in await self._gather(keys) if r[0].isdigit()]
            if not rows:
                raise ProviderError(f"binance_archive: no funding history for {symbol}")
            s = pd.Series([float(r[2]) * 100 for r in rows], index=pd.to_datetime([int(r[0]) for r in rows], unit="ms"))
            return self.result(s.resample("D").sum(min_count=1), f"funding {symbol}", "https://data.binance.vision",
                               note="Sum of the day's funding payments, percent", freshness=Freshness.HISTORICAL)
        if ref.startswith("um:metrics:"):
            _, _, symbol, metric = ref.split(":")
            since = max(since, now - pd.Timedelta(days=METRIC_DAYS))
            prefix = f"data/futures/um/daily/metrics/{symbol}/{symbol}-metrics-"
            months = {d.strftime("%Y-%m") for d in pd.date_range(since, now, freq="D")}
            listed = await asyncio.gather(*(self._keys(prefix + m) for m in sorted(months)))
            keys = [k for ks in listed for k in ks if k[-14:-4] >= since.strftime("%Y-%m-%d")]
            parts = await asyncio.gather(*(self._csv(k) for k in keys))
            data = {}
            for part in parts:
                col = part[0].index(METRICS[metric])
                last = max(part[1:], key=lambda r: r[0])
                data[pd.Timestamp(last[0]).normalize()] = float(last[col]) if last[col] else float("nan")
            return self.result(pd.Series(data), f"metrics {symbol} {metric}", "https://data.binance.vision",
                               note="Last print of each UTC day")
        root = "data/spot"
        monthly = [k for k in await self._keys(f"{root}/monthly/klines/{ref}/1d/{ref}-1d-")
                   if k[-11:-4] >= since.strftime("%Y-%m")]
        covered = monthly[-1][-11:-4] if monthly else ""
        first_open = pd.Timestamp(covered + "-01") + pd.offsets.MonthBegin(1) if covered else now - timedelta(days=60)
        daily = []
        for month in pd.period_range(first_open, now, freq="M"):
            daily += await self._keys(f"{root}/daily/klines/{ref}/1d/{ref}-1d-{month}")
        rows = [r for r in await self._gather(monthly + daily) if r[0].isdigit()]
        if not rows:
            raise ProviderError(f"binance_archive: no candles for {ref}")
        df = pd.DataFrame([r[:8] for r in rows], columns=["t", "open", "high", "low", "close", "base", "ct", "volume"])
        t = df["t"].astype("int64")
        t = t.where(t < 10**14, t // 1000)  # microseconds since 2025, milliseconds before
        df.index = pd.to_datetime(t.values, unit="ms")
        return self.result(df[["open", "high", "low", "close", "volume"]], f"spot {ref} 1d",
                           "https://data.binance.vision", note="Quoted in USDT; volume in USDT; UTC day")
