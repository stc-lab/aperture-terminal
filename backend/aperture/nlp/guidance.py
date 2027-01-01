"""Find forward-looking statements with numbers in an earnings release. Extraction only: nothing is inferred."""

from __future__ import annotations

import re

from .sentiment import sentences

FORWARD = re.compile(r"\b(expects?|expected|anticipates?|outlook|guidance|forecasts?|projects?|targets?|estimates?|raises?|raising|raised|lowers?|lowering|lowered|reaffirms?|reiterates?|will be|to be (?:between|approximately|in the range))\b", re.I)
PERIOD = re.compile(r"\b((?:first|second|third|fourth|full|next|current|upcoming)[- ](?:fiscal[- ])?(?:quarter|year)|fiscal(?: year)? 20\d\d|(?:Q[1-4]|FY) ?'?(?:20)?\d\d|full[- ]year(?: 20\d\d)?|20\d\d)\b", re.I)
NUM = r"\$?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|percent|billion|million|per share|basis points|bps)?"
RANGE = re.compile(rf"({NUM})\s*(?:to|and|-|–|—)\s*({NUM})|({NUM})\s*,?\s*(?:plus or minus|\+/-|±)\s*({NUM})", re.I)
VALUE = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:billion|million|per share))?|\d[\d,]*(?:\.\d+)?\s?(?:%|percent|billion|million|basis points)", re.I)
METRICS = {"Revenue": r"revenues?|net sales|sales", "Gross margin": r"gross margins?", "Operating margin": r"operating margins?", "Operating income": r"operating (?:income|profit)", "Operating expenses": r"operating expenses|opex",
           "EPS": r"earnings per share|eps|per diluted share|diluted", "EBITDA": r"ebitda", "Free cash flow": r"free cash flow", "Capital expenditure": r"capital expenditures?|capex|capital spending", "Tax rate": r"tax rate"}
STANCE = {"raised": r"\brais(?:es?|ing|ed)\b|\bincreas(?:es|ing|ed) (?:its |the |our )?(?:full[- ]year )?(?:guidance|outlook)", "lowered": r"\blower(?:s|ing|ed)?\b|\bcut(?:s|ting)?\b|\breduc(?:es|ing|ed) (?:its |the |our )?(?:guidance|outlook)", "kept": r"\breaffirm|\breiterat|\bmaintain(?:s|ing|ed)? (?:its |the |our )?(?:guidance|outlook)"}
BOILER = re.compile(r"forward[- ]looking statements|undue reliance|risks and uncertainties|private securities", re.I)


def extract(text: str, limit: int = 25) -> list[dict]:
    out, seen = [], set()
    for s in sentences(text):
        s = re.sub(r"\s+", " ", s).strip()
        if not 25 < len(s) < 700 or s.lower() in seen or BOILER.search(s) or not FORWARD.search(s):
            continue
        rng, value = RANGE.search(s), VALUE.search(s)
        metric = [m for m, p in METRICS.items() if re.search(rf"\b(?:{p})\b", s, re.I)]
        if not metric or not (value or rng and re.search(r"[$%]|percent|illion", rng.group(0), re.I)):
            continue
        seen.add(s.lower())
        period = PERIOD.search(s)
        quoted = rng.group(0) if rng and re.search(r"[$%]|percent|illion", rng.group(0), re.I) else value.group(0)
        out.append({"metric": ", ".join(metric), "figure": quoted.strip(), "period": period.group(0) if period else "", "stance": next((k for k, p in STANCE.items() if re.search(p, s, re.I)), ""), "text": s})
        if len(out) >= limit:
            break
    return out
