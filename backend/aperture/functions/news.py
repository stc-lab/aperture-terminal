"""News screens."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from ..core.errors import ApertureError
from ..core.schemas import utcnow
from .base import Param, View, col, function, news_block, table, text


@function("N", "News", "News", "Grouped headlines from official sources and publishers", [Param("query", "str", "", "Filter", rest=True), Param("kind", "choice", "", "Source type", ("", "official", "regulatory", "media", "aggregator"))], aliases=("NEWS", "TOP"))
async def n(ctx, query, kind) -> View:
    inst = None
    if query:
        try:
            inst = ctx.market.resolve(query)
        except ApertureError:
            pass
    if inst:
        return await cn(ctx, inst.symbol)
    await ctx.news.refresh()
    items = ctx.app.news(text=query, limit=500)
    if kind:
        items = [i for i in items if i.source_type == kind]
    v = View("News" + (f": {query}" if query else ""), refresh=300).warn(*(f"{k}: {s}" for k, s in ctx.news.feed_status.items() if s != "OK"))
    if not items:
        if ctx.news.feed_status and all(s != "OK" for s in ctx.news.feed_status.values()):
            raise ApertureError("No feed could be reached and nothing is stored yet. " + next(iter(v.warnings), ""))
        return v.add(text("No stories match."))
    day = [i for i in items if i.published_at > utcnow() - timedelta(days=1)]
    topics = Counter(t for i in day for t in i.topics if not t.startswith("event:")).most_common(12)
    rss = ctx.providers["rss"]
    v.source(rss.provenance("headlines", "", items[0].published_at, note="Headline, short summary and link only"))
    v.add(news_block(ctx.news.grouped(items)))
    if topics:
        tone = {t: [i.sentiment or 0 for i in day if t in i.topics] for t, _ in topics}
        v.add(table([col("t", "Topic", link="N {t}"), col("n", "Stories", "int"), col("tone", "Mean tone", "chg")], [{"t": t, "n": c, "tone": sum(tone[t]) / len(tone[t])} for t, c in topics], "Last 24 hours"))
    return v


@function("CN", "Security News", "News", "Stories about one security, grouped by event", [Param("symbol", "symbol", "BTC", "Security")], aliases=("COMPANYNEWS",))
async def cn(ctx, symbol) -> View:
    inst = ctx.market.resolve(symbol)
    await ctx.news.refresh()
    warns = await ctx.news.about(inst)
    items = ctx.app.news(inst.id, limit=300)
    v = View(f"{inst.symbol} News", symbol=inst.symbol).warn(*warns)
    if not items:
        return v.add(text(f"No stored story mentions {inst.name}."))
    providers = {i.provider for i in items}
    v.source(*(ctx.providers[p].provenance("headlines", ctx.providers[p].info.url, items[0].published_at) for p in providers if p in ctx.providers.items))
    events = Counter(t[6:] for i in items for t in i.topics if t.startswith("event:"))
    others = Counter(o for i in items for o in i.instruments if o != inst.id).most_common(8)
    v.add(news_block(ctx.news.grouped(items)))
    if events:
        v.add(table([col("e", "Event type"), col("n", "Headlines", "int")], [{"e": e, "n": c} for e, c in events.most_common()], "Detected events"))
    if others:
        rows = [{"s": (o := ctx.app.instrument(i)).symbol, "name": o.name, "n": c} for i, c in others if ctx.app.instrument(i)]
        v.add(table([col("s", "Also mentioned", link="{s} DES"), col("name", "Name"), col("n", "Stories", "int")], rows))
    return v.warn("Tone scores wording in headlines by fixed rules (see the methodology); it is not a view on the security")
