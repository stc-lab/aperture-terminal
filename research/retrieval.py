"""Keyword search against local embeddings against both, on questions worded differently from the text.

Corpus: the terminal's own function descriptions. Each question has one correct function, written before any run.
This is a small, home-made set; it measures wording mismatch, not filing search.
"""

import asyncio
import time

from aperture.core.schemas import Document
from aperture.functions import load_all
from aperture.functions.base import FUNCTIONS
from common import experiment

QUESTIONS = {
    "how nervous are investors right now": ("FNG",), "would my holdings survive another 2008": ("PRISK",), "is this company cheap": ("VAL",), "who sits on the shares at the big funds": ("HOLD",),
    "are executives buying their own stock": ("INS",), "how steep is the treasury term structure": ("CRV",), "two assets that drift apart and come back": ("PAIR",), "what is priced in for bitcoin swings": ("OMON", "VOLS", "SURF"),
    "cost of keeping a leveraged perpetual open": ("FUND",), "what did they say differently this year": ("LANG",), "tell me when price crosses a level": ("ALRT",), "find stocks with high returns on capital": ("EQS",),
    "time of year effects": ("SEAG",), "random simulations of future wealth": ("MC",), "best mix of assets for the lowest risk": ("OPT",), "is one provider down": ("HLTH",), "big quakes this week": ("HAZ",),
    "how busy is the blockchain": ("CHAIN",), "what do big speculators hold in futures": ("COT",), "what will earnings day do to the share price": ("EARN",), "money locked in lending protocols": ("DEFI",),
    "how much of the market is rising": ("BRTH",), "bring my own spreadsheet of prices": ("IMPORT",), "which things move together": ("CORR",), "worst fall from a peak": ("RISK",), "value of a call": ("OVME",),
    "rain in farming areas": ("WX",), "overnight lending rates": ("MMKT",), "sell orders waiting at an exchange": ("BOOK",), "what will the firm earn next quarter according to management": ("GUID",),
}


@experiment
async def main(t):
    load_all()
    t.embedder.install()
    docs = [Document(id=f"fn:{f.code}", title=f.code, kind="note", entity="FNHELP", text=f"{f.title}. {f.summary}. " + ", ".join(p.label or p.name for p in f.params), provider="user", licence="Apache-2.0") for f in FUNCTIONS.values()]
    for d in docs:
        t.app.delete_document(d.id)
        t.docs.add(d)
    out, misses = {}, {}
    for mode in ("keyword", "dense", "hybrid"):
        rr, top1, top5, start = [], 0, 0, time.perf_counter()
        for q, good in QUESTIONS.items():
            hits = [h["title"] for h in await asyncio.to_thread(t.docs.search, q, "FNHELP", "", 20, mode)]
            rank = next((i + 1 for i, h in enumerate(hits) if h in good), 0)
            rr.append(1 / rank if rank else 0)
            top1 += rank == 1
            top5 += 0 < rank <= 5
            if not 0 < rank <= 5:
                misses.setdefault(mode, []).append(q)
        n = len(QUESTIONS)
        out[mode] = {"mrr": round(sum(rr) / n, 3), "top1": round(top1 / n, 3), "top5": round(top5 / n, 3), "ms_per_query": round((time.perf_counter() - start) / n * 1000, 1)}
    for d in docs:
        t.app.delete_document(d.id)
    return {"documents": len(docs), "questions": len(QUESTIONS), "results": out, "missed_in_top5": misses}
