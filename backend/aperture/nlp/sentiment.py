"""Transparent rule-based tone for financial text.

The word lists below were written for this project. They are deliberately small, inspectable and
free of third-party licence terms. Scores describe wording, not truth and not future returns.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_w = lambda s: frozenset(s.split())  # noqa: E731
POSITIVE = _w("""gain gains gained rally rallies rallied surge surges surged soar soars soared jump jumps jumped climb climbs climbed rise rises rose rising
rebound rebounds rebounded recover recovers recovered recovery beat beats beating exceed exceeds exceeded outperform outperforms outperformed upgrade upgraded upgrades
growth grow grows grew growing expand expands expanded expansion improve improves improved improvement improvements strong stronger strongest strength robust resilient
record profit profits profitable profitability upbeat optimistic optimism boost boosts boosted accelerate accelerated accelerating win wins won approve approved approval
approves breakthrough bullish success successful successfully favorable favourable efficient efficiencies tailwind tailwinds momentum upside raised raises higher advance advances advanced""")
NEGATIVE = _w("""loss losses lost lose loses fall falls fell falling drop drops dropped plunge plunges plunged tumble tumbles tumbled slump slumps slumped slide slides slid sink sinks sank
decline declines declined declining decrease decreases decreased miss misses missed underperform underperformed downgrade downgraded downgrades weak weaker weakest weakness weakened weakening
default defaults defaulted bankruptcy bankrupt insolvency insolvent fraud probe investigation investigations lawsuit lawsuits litigation penalty penalties fine fined fines sanction sanctions
recession crisis crash crashes crashed layoff layoffs cuts shortage shortages disruption disruptions impairment impairments writedown restatement restated breach breaches hack hacked warn warns
warned warning warnings adverse adversely deteriorate deteriorated deteriorating deterioration pessimistic bearish headwind headwinds concern concerns fear fears selloff delinquency
delinquencies downturn contraction contracted slowdown slowing slowed delayed delays delay recall recalls halt halted suspended lower unfavorable unfavourable negative negatively strain stress""")
UNCERTAIN = _w("""may might could possibly possible uncertain uncertainty uncertainties unpredictable volatile volatility risk risks depend depends dependent contingent contingency
approximately unclear unknown likely unlikely potential potentially fluctuate fluctuates fluctuations assume assumes assumption assumptions believe believes estimate estimates estimated
anticipate anticipates anticipated expect expects expected pending speculative speculation rumor rumors rumour rumours reportedly seems appears suggests""")
CONFIDENT = _w("""will definitely clearly confident confidence committed certain certainly undoubtedly always proven confirmed demonstrates demonstrated achieved delivered completed""")
NEGATORS = _w("not no never without neither nor cannot can't won't didn't doesn't isn't wasn't aren't don't hardly less fewer")
# In these contexts a normally negative noun is good news, and vice versa.
FLIP_NOUNS = _w("losses loss debt costs cost unemployment inflation delinquencies deficit risk risks impairments expenses")
DOWN = _w("narrow narrows narrowed reduce reduces reduced fell falls fall falling declined decline declines lower decreased eased eases cut cuts shrank")
UP = _w("rise rises rose rising higher increase increases increased widen widens widened grew grow climbs climbed jumps jumped surges surged")
TOKEN = re.compile(r"[a-z]+(?:'[a-z]+)?")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“])|\n+")


@dataclass
class Tone:
    score: float  # -1..1
    positive: int
    negative: int
    uncertainty: float  # share of tokens
    confidence: float
    words: int
    evidence: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return "POSITIVE" if self.score > 0.15 else "NEGATIVE" if self.score < -0.15 else "NEUTRAL"


def score(text: str) -> Tone:
    tokens = TOKEN.findall(text.lower().replace("’", "'"))
    pos = neg = unc = conf = 0
    evidence: list[str] = []
    for i, t in enumerate(tokens):
        unc += t in UNCERTAIN
        conf += t in CONFIDENT
        near = tokens[max(0, i - 3):i]
        polarity = 1 if t in POSITIVE else -1 if t in NEGATIVE else 0
        window = [*near, *tokens[i + 1:i + 3]]
        if t in DOWN | UP and any(n in FLIP_NOUNS for n in window):
            polarity = 1 if t in DOWN else -1
        elif t in FLIP_NOUNS and any(d in window for d in DOWN | UP):
            continue  # scored through the verb
        if not polarity:
            continue
        if any(n in NEGATORS for n in near):
            polarity = -polarity
        pos, neg = pos + (polarity > 0), neg + (polarity < 0)
        evidence.append(("+" if polarity > 0 else "−") + t)
    n = pos + neg
    # Shrink towards zero when only one or two words carry tone.
    return Tone((pos - neg) / (n + 1) if n else 0.0, pos, neg, unc / max(len(tokens), 1), conf / max(len(tokens), 1), len(tokens), evidence[:12])


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(text) if len(s.strip()) > 20]
