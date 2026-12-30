"""Find documentation gaps with fixed rules, no model. Every flag names its evidence and carries a neutral
question for the clinician. Definitions and limits are fixed in docs/eval-plan.md (PR D)."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .display import show_value
from .model import Diagnosis, Procedure, Result, Stay
from .reconcile import minute


@dataclass
class Evidence:
    text: str
    sources: list[str]
    time: datetime | None = None


@dataclass
class Gap:
    check: str  # which rule fired; hospitals can turn checks off by this name
    type: str  # missing_specificity, unaddressed_abnormal_lab, conflicting_values
    title: str
    evidence: list[Evidence]
    question: str
    intro: str = "The record shows:"
    sources: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.sources = list(dict.fromkeys(r for e in self.evidence for r in e.sources))


class Chart:
    """Both versions of a stay, read together. A result only one system holds still counts."""

    def __init__(self, fhir: Stay, hl7: Stay | None = None):
        self.fhir, self.hl7 = fhir, hl7
        self.current = [d for d in fhir.diagnoses if not d.background]
        self.codes = [d.code for d in fhir.diagnoses]
        twins = {(r.code, minute(r.time)): r for r in hl7.results} if hl7 else {}
        dx = {d.code: d.source for d in hl7.diagnoses} if hl7 else {}
        self.twin = {d.source: dx[d.code] for d in fhir.diagnoses if d.code in dx}
        self.results = list(fhir.results)
        seen = set()
        for r in fhir.results:
            key = (r.code, minute(r.time))
            seen.add(key)
            other = twins.get(key)
            if other and other.value == r.value:
                self.twin[r.source] = other.source
            elif other:
                self.results.append(other)  # the two systems disagree: look at both values
        self.results += [r for k, r in twins.items() if k not in seen]
        self.results.sort(key=lambda r: r.time.timestamp() if r.time else 0)

    def refs(self, source: str) -> list[str]:
        return [source] + ([self.twin[source]] if source in self.twin else [])

    def of(self, *codes: str) -> list[Result]:
        return [r for r in self.results if r.code in codes]

    def numbers(self, *codes: str) -> list[Result]:
        return [r for r in self.of(*codes) if isinstance(r.value, float)]

    def dx(self, d: Diagnosis) -> Evidence:
        return Evidence(f"Diagnosis: {d.name}", self.refs(d.source), d.time)

    def result(self, r: Result) -> Evidence:
        return Evidence(f"{r.name}: {show_value(r)}", self.refs(r.source), r.time)

    def procedure(self, p: Procedure) -> Evidence:
        return Evidence(f"Procedure: {p.name}", [p.source], p.time)

    def imaging(self, pattern: str) -> list[Result]:
        return [r for r in self.results if r.category == "imaging" and isinstance(r.value, str)
                and re.search(pattern, r.value, re.I)]

    def cultures(self) -> list[Result]:
        return [r for r in self.results if isinstance(r.value, str) and "culture" in r.name.lower()
                and not re.search(r"no growth|negative|contamina|pending", r.value, re.I)]


# ---- missing specificity -----------------------------------------------------------------------------------
EF, BNP, NT_BNP, A1C, GLUCOSE, HGB, CREAT, EGFR = ("10230-1", "30934-4", "33762-6", "4548-4", "2345-7", "718-7",
                                                   "2160-0", "98979-8")
SPO2, PCO2, PH, BILI, TRIG, BMI, WEIGHT = "59408-5", "2019-8", "2744-1", "1975-2", "2571-8", "39156-5", "29463-7"


def heart(c: Chart):
    return [c.result(r) for r in c.numbers(EF)[:1] + [r for r in c.numbers(BNP, NT_BNP) if r.value > 100][:1]]


def organism(c: Chart):
    return [c.result(r) for r in c.cultures()]


def breathing(c: Chart):
    rows = [r for r in c.numbers(SPO2) if r.value < 90][:1] + [r for r in c.numbers(PCO2) if r.value > 45][:1]
    if rows and rows[-1].code == PCO2:
        rows += c.numbers(PH)[:1]
    return [c.result(r) for r in rows]


def kidney_stage(c: Chart):
    before = [r for r in c.fhir.prior_results if r.code == EGFR and isinstance(r.value, float)]
    rows = before[-1:] + c.numbers(EGFR)[-1:]
    return [c.result(r) for r in rows if r.value < 60]


def kidney_change(c: Chart):
    rows = c.numbers(CREAT)
    if not rows:
        return []
    top, low = max(rows, key=lambda r: r.value), min(rows, key=lambda r: r.value)
    return [c.result(top), c.result(low)] if low.value and top.value / low.value >= 1.5 else []


def sugar(c: Chart):
    rows = [r for r in c.numbers(A1C) if r.value > 9][:1] + [r for r in c.numbers(GLUCOSE) if r.value > 300][:1]
    return [c.result(r) for r in rows]


def blood_loss(c: Chart):
    rows = c.numbers(HGB)
    low = min(rows, key=lambda r: r.value, default=None)
    fell = low and max(r.value for r in rows if r.time <= low.time) - low.value >= 2
    out = [c.result(low)] if low and (low.value < 8 or fell) else []
    return out + [c.procedure(p) for p in c.fhir.procedures if re.search(r"red blood cell", p.name, re.I)]


def bile(c: Chart):
    return [c.result(r) for r in c.imaging(r"stone|cholelith|bile duct")[:1]
            + [r for r in c.numbers(BILI) if r.high and r.value > r.high][:1]
            + [r for r in c.numbers(TRIG) if r.value >= 1000][:1]]


def brain_imaging(c: Chart):
    return [c.result(r) for r in c.imaging(r"infarct|occlusion|cutoff|territory")]


def side(c: Chart):
    word = r"\b(left|right)\b"
    return [c.result(r) for r in c.imaging(word)] + [c.procedure(p) for p in c.fhir.procedures
                                                     if re.search(word, p.name, re.I)]


def nutrition(c: Chart):
    out = [c.result(r) for r in c.numbers(BMI) if r.value < 18.5][:1]
    now, before = c.numbers(WEIGHT)[:1], [r for r in c.fhir.prior_results if r.code == WEIGHT]
    if now and before and isinstance(before[-1].value, float) and now[0].value <= before[-1].value * 0.9:
        out += [c.result(before[-1]), c.result(now[0])]
    return out


@dataclass(frozen=True)
class Specificity:
    check: str
    code: str  # pattern for the vague code
    title: str
    find: Callable[[Chart], list[Evidence]]
    question: str
    unless: str = r"(?!)"  # a more specific code already recorded


SPECIFICITY = [
    Specificity("heart_failure_type", r"I50\.9|I50\.[234]0", "Heart failure type and acuity not stated", heart,
                "What type and acuity of heart failure, if known, should be documented?", r"I50\.[234][123]"),
    Specificity("pneumonia_organism", r"J18\.9", "Cause of pneumonia not stated", organism,
                "What is the cause of the pneumonia, if known?", r"J1[345]"),
    Specificity("sepsis_organism", r"A41\.9", "Organism causing sepsis not stated", organism,
                "What organism, if known, is the cause of the sepsis?", r"A4[01]\.[0-8]"),
    Specificity("respiratory_failure_type", r"J96\.[0129]0", "Type of respiratory failure not stated", breathing,
                "What type of respiratory failure, if known, should be documented?", r"J96\.[0129][12]"),
    Specificity("ckd_stage", r"N18\.9", "Stage of chronic kidney disease not stated", kidney_stage,
                "What stage of chronic kidney disease, if known, should be documented?", r"N18\.[1-6]"),
    Specificity("kidney_disorder", r"N28\.9", "Kidney disorder not described", kidney_change,
                "What is your clinical assessment of the kidney disorder and the change in creatinine?", r"N17"),
    Specificity("diabetes_control", r"E(08|09|10|11|13)\.9", "Diabetes recorded without complications", sugar,
                "How would you describe the current status of the diabetes, given these results?"),
    Specificity("anemia_type", r"D64\.9", "Type and cause of anemia not stated", blood_loss,
                "What type and cause of anemia, if known, should be documented?", r"D(5|6[0-3])"),
    Specificity("pancreatitis_cause", r"K85\.9", "Cause of pancreatitis not stated", bile,
                "What is the cause of the pancreatitis, if known?", r"K85\.[0-3]"),
    Specificity("stroke_detail", r"I63\.9", "Cause and location of stroke not stated", brain_imaging,
                "What cause and location of the cerebral infarction, if known, should be documented?", r"I63\.[0-8]"),
    Specificity("malnutrition_severity", r"E46", "Severity of malnutrition not stated", nutrition,
                "What degree of malnutrition, if known, should be documented?", r"E4[0-4]"),
]
NO_SIDE = re.compile(r"unspecified (femur|hip|humerus|radius|ulna|tibia|fibula|knee|shoulder|ankle|foot|hand|wrist|"
                     r"lung|kidney|eye|ear|breast|leg|arm|lower limb|upper limb|lower leg|forearm)", re.I)


def missing_specificity(c: Chart) -> list[Gap]:
    out = []
    for d in c.current:
        for rule in SPECIFICITY:
            if re.match(rule.code, d.code) and not any(re.match(rule.unless, x) for x in c.codes):
                if found := rule.find(c):
                    out.append(Gap(rule.check, "missing_specificity", rule.title, [c.dx(d), *found], rule.question))
        if NO_SIDE.search(d.name) and (found := side(c)):
            out.append(Gap("side_of_body", "missing_specificity", "Side of the body not stated", [c.dx(d), *found],
                           "What side of the body, if known, should be documented for this diagnosis?"))
    return out


# ---- unaddressed abnormal lab ------------------------------------------------------------------------------
@dataclass(frozen=True)
class Limit:
    code: str
    low: float | None = None
    high: float | None = None
    low_dx: str = r"(?!)"  # diagnoses that explain a low result
    high_dx: str = r"(?!)"
    treat: str = r"(?!)"  # medicines or procedures that treat it


LIMITS = [
    Limit("2951-2", 130, 150, r"E87\.1|E22\.2", r"E87\.0", r"tolvaptan|sodium chloride 3"),
    Limit("2823-3", 3.0, 5.9, r"E87\.6", r"E87\.5", r"^potassium (chloride|phosphate|gluconate)|patiromer|zirconium"),
    Limit("2160-0", None, 2.0, high_dx=r"N1[789]|N28\.9|I1[23]"),
    Limit("2345-7", 55, 300, r"E16\.[012]|E\d\d\.64", r"E(08|09|10|11|13)|R73", r"insulin|dextrose|glucagon"),
    Limit("718-7", 8.0, low_dx=r"D[56]\d", treat=r"red blood cell"),
    Limit("6690-2", None, 18.0, high_dx=r"A4[01]|J1[2-8]|N39\.0|N1[02]|D72|C9[1-5]|K65|L03"),
    Limit("777-3", 80, low_dx=r"D69|D61|D65", treat=r"platelet"),
    Limit("2524-7", None, 4.0, high_dx=r"E87\.2|A4[01]|R65"),
    Limit("89579-7", None, 100, high_dx=r"I2[12]|I5A"),
    Limit("30934-4", None, 500, high_dx=r"I50|I11\.0|I13"),
    Limit("4548-4", None, 9.0, high_dx=r"E(08|09|10|11|13)", treat=r"insulin|metformin"),
    Limit("19123-9", 1.2, None, r"E83\.42", treat=r"magnesium (sulfate|oxide)"),
    Limit("17861-6", None, 12.0, high_dx=r"E83\.52|E21", treat=r"calcitonin|zoledron|pamidron"),
    Limit("3016-3", None, 10.0, high_dx=r"E0[23]", treat=r"levothyroxine"),
    Limit("3040-3", None, 180, high_dx=r"K8[56]"),
    Limit("16362-6", None, 100, high_dx=r"K76\.82|K72", treat=r"lactulose|rifaximin"),
    Limit("2019-8", None, 60, high_dx=r"J96|E66\.2"),
]


def past_limit(limit: Limit, r: Result) -> str:
    if not isinstance(r.value, float):
        return ""
    if limit.low is not None and r.value < limit.low:
        return "low"
    return "high" if limit.high is not None and r.value > limit.high else ""


def unaddressed_labs(c: Chart) -> list[Gap]:
    out = []
    orders = [(m.name, m.start) for m in c.fhir.medications] + [(p.name, p.time) for p in c.fhir.procedures]
    for limit in LIMITS:
        rows = c.numbers(limit.code)
        for r in rows:
            way = past_limit(limit, r)
            if not way or not r.time:
                continue
            explains = limit.low_dx if way == "low" else limit.high_dx
            window = r.time - timedelta(hours=2), r.time + timedelta(hours=24)
            if any(x.time and minute(x.time) > minute(r.time) for x in rows) \
                    or any(re.match(explains, code) for code in c.codes) \
                    or any(t and window[0] <= t <= window[1] and re.search(limit.treat, n, re.I) for n, t in orders):
                continue
            out.append(Gap("abnormal_lab", "unaddressed_abnormal_lab", f"{r.name} {way}, no response recorded",
                           [c.result(r)], "What is the clinical significance of this result, and what follow-up, if "
                           "any, is planned?", "The record shows this result. No later "
                           "repeat, related diagnosis, or treatment was found:"))
    return out


# ---- conflicting values ------------------------------------------------------------------------------------
REGIONS = {r"femur|hip": r"hip|femur|femoral", r"knee|tibia": r"knee|tibia", r"humerus|shoulder": r"humer|shoulder",
           r"lung": r"lung|thora", r"kidney": r"kidney|nephr", r"breast": r"breast|mast"}


def conflicts(c: Chart) -> list[Gap]:
    out = []

    def add(check, title, evidence, question):
        out.append(Gap(check, "conflicting_values", title, evidence, question,
                       "The record holds entries that do not agree:"))
    weights = [r for r in c.numbers(WEIGHT) if r.time]
    for a, b in zip(weights, weights[1:], strict=False):
        if b.time - a.time <= timedelta(hours=24) and max(a.value, b.value) > 1.1 * min(a.value, b.value):
            add("weight_conflict", "Two weights within a day do not agree", [c.result(a), c.result(b)],
                "What weight should the record show for this date?")
            break  # one wrong entry sits next to two right ones: ask once
    one = [d for d in c.fhir.diagnoses if d.code.startswith("E10")]
    two = [d for d in c.fhir.diagnoses if d.code.startswith("E11")]
    if one and two:
        add("diabetes_type_conflict", "Two types of diabetes recorded", [c.dx(d) for d in one + two],
            "What type of diabetes should be documented for this patient?")
    for d in c.current:
        for pattern, fits in ((r"I50\.3", lambda v: v > 40), (r"I50\.2", lambda v: v < 50)):
            bad = [r for r in c.numbers(EF) if re.match(pattern, d.code) and not fits(r.value)]
            if bad:
                add("ejection_fraction_conflict", "Heart failure type and ejection fraction do not agree",
                    [c.dx(d), *map(c.result, bad[:1])], "What type of heart failure should be documented, given "
                    "these entries?")
        m = re.search(r"\b(left|right)\b", d.name, re.I)
        region = next((v for k, v in REGIONS.items() if re.search(k, d.name, re.I)), None)
        if m and region:
            other = "right" if m[1].lower() == "left" else "left"
            wrong = rf"\b{other}\b.*({region})"
            done = [p for p in c.fhir.procedures if re.search(wrong, p.name, re.I)]
            if done:
                add("side_conflict", "Diagnosis and procedure are on different sides",
                    [c.dx(d), *map(c.result, c.imaging(wrong)), *map(c.procedure, done)],
                    "What side of the body should be documented for this diagnosis?")
    return out


CHECKS = [r.check for r in SPECIFICITY] + ["side_of_body", "abnormal_lab", "weight_conflict", "diabetes_type_conflict",
                                           "ejection_fraction_conflict", "side_conflict"]


def find_gaps(fhir: Stay, hl7: Stay | None = None, off: frozenset[str] = frozenset()) -> list[Gap]:
    c = Chart(fhir, hl7)
    return [g for g in missing_specificity(c) + unaddressed_labs(c) + conflicts(c) if g.check not in off]
