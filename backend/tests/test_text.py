"""Tone, tagging, grouping, chunking, filing text and search."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from aperture.core.errors import ApertureError
from aperture.core.schemas import Document, NewsItem
from aperture.nlp.documents import chunk, compare_language
from aperture.nlp.embeddings import Embedder
from aperture.nlp.entities import Tagger, cluster
from aperture.nlp.guidance import extract
from aperture.nlp.sentiment import score
from aperture.providers.news import parse_feed
from aperture.providers.sec import html_to_text


def test_tone_handles_direction_and_negation():
    assert score("Profits surged and margins improved").score > 0
    assert score("Shares plunge after weak results and layoffs").score < 0
    assert score("The company did not improve margins").score <= 0
    assert score("The meeting is on Tuesday").score == 0


def story(h, hours=1, url=None):
    return NewsItem(url=url or f"https://n.example/{abs(hash(h))}", headline=h, publisher="X", published_at=datetime.now(UTC) - timedelta(hours=hours), source_type="media", provider="rss")


def test_same_event_is_grouped_and_different_events_are_not():
    g = cluster([story("Example Widgets raises full-year guidance after strong quarter"), story("Example Widgets raises guidance after strong quarter", 2), story("Oil prices slide on supply news", 1)])
    assert sorted(len(x) for x in g) == [1, 2]


async def test_company_names_are_tagged_but_common_words_are_not(terminal):
    t = Tagger(terminal.app)
    t.reload()
    assert "equity:US:WDGT" in t.instruments("Example Widgets opens a plant")
    assert "crypto:BTC" in t.instruments("Bitcoin climbs")
    assert t.instruments("A new link between food and health for all") == []


def test_feed_rejects_unsafe_links_and_strips_markup():
    xml = """<rss><channel><item><title>Bad</title><link>javascript:alert(1)</link><pubDate>Mon, 05 Jan 2026 10:00:00 GMT</pubDate></item>
    <item><title>Good &lt;b&gt;news&lt;/b&gt;</title><link>https://ok.example/a</link><pubDate>Mon, 05 Jan 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
    items = parse_feed(xml, "P", "media", "US")
    assert [i.headline for i in items] == ["Good news"] and items[0].published_at.tzinfo


def test_xml_bombs_are_refused():
    from defusedxml import DefusedXmlException

    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><rss><channel><item><title>&b;</title></item></channel></rss>'
    with pytest.raises(DefusedXmlException):
        parse_feed(bomb, "P", "media", "US")


def test_filing_text_and_sections():
    text = html_to_text("<html><head><style>x{}</style></head><body><script>bad()</script><p>Item 1A. Risk Factors</p><p>" + "We may lose customers. " * 80 + "</p></body></html>")
    assert "bad()" not in text and "x{}" not in text
    parts = chunk(text)
    assert parts and all(len(c) < 2500 for _, c in parts) and any("Risk" in s for s, _ in parts)


def test_language_comparison_finds_the_change():
    old = "Demand was strong. Pricing was stable. " * 60
    new = "Demand was weak and tariffs hurt us. Pricing was stable. " * 60
    c = compare_language(old, new)
    assert "tariffs" in {r[0] for r in c["rising"]} and "strong" in {r[0] for r in c["fading"]}
    assert c["tone"][1].score < c["tone"][0].score


async def test_keyword_search_and_deletion(terminal):
    d = terminal.docs
    d.add(Document(id="a", title="A", kind="note", text="Copper supply is tight in Chile.", provider="user", licence="Yours"))
    d.add(Document(id="b", title="B", kind="note", text="The bakery sells bread.", provider="user", licence="Yours"))
    assert [h["title"] for h in d.search("copper Chile")] == ["A"]
    assert d.search('"; DROP TABLE chunks --') is not None
    terminal.app.delete_document("a")
    assert d.search("copper") == []


def test_guidance_is_quoted_not_inferred():
    got = extract("We expect second quarter revenue of $4.1 billion to $4.3 billion. Revenue was $3.9 billion. The company lowered its full-year EPS guidance to $2.10. We expect to open a store. Forward-looking statements: revenue may fall 5%.")
    assert [(g["metric"], g["figure"], g["stance"]) for g in got] == [("Revenue", "$4.1 billion to $4.3 billion", ""), ("EPS", "$2.10", "lowered")]
    assert got[0]["period"] == "second quarter"


def test_wrong_model_file_is_refused(tmp_path, monkeypatch):
    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_bytes(self): yield b"not the model"
    monkeypatch.setattr("aperture.nlp.embeddings.httpx.stream", lambda *a, **k: Reply())
    e = Embedder(tmp_path)
    with pytest.raises(ApertureError, match="checksum"):
        e.install()
    assert not e.installed and not list(tmp_path.rglob("*.onnx"))


async def test_dense_search_ranks_by_meaning(terminal, monkeypatch):
    """A stand-in encoder checks the ranking logic; the real model is exercised by research/retrieval.py."""
    axis = {"copper": 0, "metal": 0, "bread": 1, "bakery": 1}

    def encode(texts, batch=16):
        v = np.full((len(texts), 384), 1e-3, np.float32)
        for i, t in enumerate(texts):
            for w, k in axis.items():
                v[i, k] += w in t.lower()
        return v / np.linalg.norm(v, axis=1, keepdims=True)
    monkeypatch.setattr(type(terminal.embedder), "installed", True)
    monkeypatch.setattr(terminal.embedder, "encode", encode)
    for i, t in (("m", "Copper supply is tight."), ("f", "The bakery sells bread.")):
        terminal.docs.add(Document(id=i, title=i, kind="note", text=t, provider="user", licence="Yours"))
    assert terminal.docs.search("metal", mode="dense")[0]["title"] == "m"
