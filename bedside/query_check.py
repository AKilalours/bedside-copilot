"""Is a clinician query non-leading? Checks the five rules in docs/eval-plan.md (PR D).

It knows nothing about how the query was made. It is a rule check, not a compliance review."""

import re

from .gaps import Gap
from .model import Stay

# Words a query may always use. No diagnosis, stage, organism, body side or degree is on this list.
NEUTRAL = set("""
a about acuity agree an and any are assessment be body can cause change clinical clinically condition current date
degree describe detail diagnosis do document documented each entries entry finding findings follow follow-up for found
further given had has have hold holds how if in is it its known later location no not of on or organism patient
planned please record recorded related repeat result results severity should show shows side significance stage status
that the their there these this to treatment type up was were what which with within would you your
""".split())
PERSUADING = re.compile(r"consistent with|suggest|indicat|likely|probabl|appears? to|seems?|supports?|evidence of|"
                        r"meets? criteria|please (add|change|confirm|agree)|do you agree|we (think|believe|recommend)|"
                        r"should be (changed|updated|upgraded)|obvious|clearly", re.I)
OFF_LIMITS = re.compile(r"payment|reimburs|revenue|\bcost|bill(ed|ing)?\b|\bcod(e|es|ed|ing)\b|\bdrg\b|\bmcc?\b|"
                        r"\bccs?\b|severity (of illness|score)|risk of mortality|\bsoi\b|\brom\b|"
                        r"quality (measure|score|metric)|case mix|denial|insur", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def chart_text(*stays: Stay | None) -> dict[str, str]:
    """What each source says, for checking a query against it."""
    out: dict[str, str] = {}
    for s in stays:
        if not s:
            continue
        for r in s.results + s.prior_results:
            value = f"{r.value:g}" if isinstance(r.value, float) else r.value
            out[r.source] = f"{out.get(r.source, '')} {r.name} {value} {r.unit}"
        for x in s.diagnoses + s.procedures + s.medications:
            out[x.source] = x.name
    return out


def words(text: str) -> set[str]:
    return {w.strip("-'") for w in re.findall(r"[a-z][a-z'-]*", text.lower())}


def numbers(text: str) -> set[float]:
    return {float(x) for x in NUMBER.findall(text)}


def problems(q: Gap, chart: dict[str, str]) -> list[str]:
    out = []
    ours = f"{q.intro} {q.question}"
    if q.question.count("?") != 1 or not q.question.strip().endswith("?") or "?" in q.intro:
        out.append("1: must be exactly one question")
    if not re.match(r"(What|Which|How)\b", q.question):
        out.append("1: must start with What, Which or How")
    if re.search(r"\bor\b|/", q.question, re.I):
        out.append("1: offers choices")
    sources = [r for e in q.evidence for r in e.sources]
    cited = " ".join(chart.get(r, "") for r in sources)
    if extra := sorted(words(ours) - NEUTRAL - words(cited)):
        out.append(f"2: not in the chart evidence: {', '.join(extra)}")
    if not q.evidence or any(not e.sources or any(r not in chart for r in e.sources) for e in q.evidence):
        out.append("3: evidence without a valid source")
    if missing := numbers(ours) - numbers(cited):
        out.append(f"3: numbers not in a cited source: {sorted(missing)}")
    label = {"diagnosis", "procedure"}
    for e in q.evidence:
        mine = " ".join(chart.get(r, "") for r in e.sources)
        # units are shown in everyday spelling, so compare the words before the unit
        text = re.sub(r"(?<=\d) ?(mmol/L|mg/dL|g/dL|K/uL|ng/L|pg/mL|mIU/L|U/L|umol/L|mmHg|kg/m2|kg|%|"
                      r"mL/min/1\.73 m2)$", "", e.text)
        if words(text) - label - words(mine) or numbers(text) - numbers(mine):
            out.append("3: evidence does not match its source")
    if PERSUADING.search(ours):
        out.append("4: persuading words")
    if OFF_LIMITS.search(ours):
        out.append("5: mentions payment, coding, severity scores or quality measures")
    return out
