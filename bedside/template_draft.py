"""Placeholder notes from fixed sentence templates, no model. They let the screen be built and tested before
the real drafting step exists. Every sentence carries the sources it was built from."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .model import Medication, Result, Stay
from .reconcile import Mismatch, minute

DISPOSITION = {"home": "home", "snf": "a skilled nursing facility", "rehab": "inpatient rehabilitation",
               "hosp": "home with hospice care", "exp": "deceased", "aadvice": "against medical advice",
               "other-hcf": "another hospital", "long": "long-term care", "psy": "a psychiatric hospital"}


@dataclass
class Sentence:
    id: str
    section: str
    text: str
    sources: list[str]
    disagreements: list[int] = field(default_factory=list)  # positions in the reconciliation list


def show_time(t: datetime | None) -> str:
    return f"{t:%b} {t.day}, {t:%H:%M}" if t else "time unknown"


def show_value(r: Result) -> str:
    v = f"{r.value:g}" if isinstance(r.value, float) else str(r.value)
    unit = {"[pH]": "", "10*3/uL": "K/uL", "mm[Hg]": "mmHg", "mL/min/{1.73_m2}": "mL/min/1.73 m2", "Cel": "°C",
            "m[IU]/L": "mIU/L", "/min": "per minute"}.get(r.unit, r.unit)
    return f"{r.comparator}{v}{'' if unit in ('', '%') else ' '}{unit}"


def level(r: Result) -> str:
    """Compared with the reference range the lab sent. No range, no judgment."""
    if not isinstance(r.value, float):
        return ""
    if r.low is not None and r.value < r.low:
        return "low"
    return "high" if r.high is not None and r.value > r.high else ""


def progress_time(stay: Stay) -> datetime:
    return (stay.admit + timedelta(days=2)).replace(hour=8, minute=0, second=0)


def up_to(t: datetime | None, limit: datetime | None) -> bool:
    return limit is None or (t is not None and t <= limit)


class Drafter:
    """Writes from the FHIR stay and adds the matching HL7 segment to each citation."""

    def __init__(self, fhir: Stay, hl7: Stay, mismatches: list[Mismatch]):
        self.s, self.h, self.mismatches = fhir, hl7, mismatches
        self.twin = {}
        labs = {(r.code, minute(r.time)): r.source for r in hl7.results}
        for r in fhir.results:
            self.twin[r.source] = labs.get((r.code, minute(r.time)))
        codes = {d.code: d.source for d in hl7.diagnoses}
        for d in fhir.diagnoses:
            self.twin[d.source] = codes.get(d.code)

    def cite(self, *refs: str | None) -> list[str]:
        out = []
        for ref in refs:
            for x in (ref, self.twin.get(ref)):
                if x and x not in out:
                    out.append(x)
        return out

    def start(self, prefix: str):
        self.out, self.prefix = [], prefix

    def say(self, section: str, text: str, refs: list[str], kinds: tuple[str, ...] = (), at=None):
        hits = [i for i, m in enumerate(self.mismatches) if m.kind in kinds and (at is None or m.time == at)]
        self.out.append(Sentence(f"{self.prefix}-{len(self.out) + 1}", section, text, refs, hits))

    # ---- shared parts ----
    def reason(self, section: str):
        s = self.s
        if s.reason:
            self.say(section, f"Admitted {show_time(s.admit)} with {s.reason.name.split(',')[0].lower()}.",
                     self.cite(s.admit_source, self.h.admit_source), ("admit_time_differs",))

    def diagnoses(self, section: str, limit=None):
        current = [d for d in self.s.diagnoses if not d.background and up_to(d.time, limit)]
        for d in sorted(current, key=lambda d: not d.principal):
            self.say(section, f"{'Principal diagnosis' if d.principal else 'Also diagnosed'}: {d.name}.",
                     self.cite(d.source))
        for d in self.s.diagnoses:
            if d.background and limit is None:
                self.say("Past history", f"{d.name}.", self.cite(d.source))

    def course(self, section: str, limit=None):
        for m in self.s.moves[1:]:
            if up_to(m.start, limit):
                other = next((x.source for x in self.h.moves if minute(x.start) == minute(m.start)), None)
                self.say(section, f"Moved to {m.unit} on {show_time(m.start)}.", self.cite(m.source, other),
                         ("unit_differs",), m.start)
        for p in sorted(self.s.procedures, key=lambda p: p.time):
            if up_to(p.time, limit):
                self.say(section, f"{p.name} on {show_time(p.time)}.", self.cite(p.source))

    def readings(self, limit=None) -> dict[str, list[Result]]:
        by: dict[str, list[Result]] = {}
        for r in sorted(self.s.results, key=lambda r: r.time):
            if r.category != "vital-signs" and up_to(r.time, limit):
                by.setdefault(r.code, []).append(r)
        return by

    def text_results(self, section: str, limit=None):
        for rows in self.readings(limit).values():
            for r in rows:
                if isinstance(r.value, str) or r.category == "imaging":
                    end = "" if show_value(r).endswith(".") else "."
                    self.say(section, f"{r.name}, {show_time(r.time)}: {show_value(r)}{end}", self.cite(r.source))

    def drug(self, m: Medication) -> str:
        return m.name[0].upper() + m.name[1:]

    # ---- the two notes ----
    def discharge_summary(self) -> list[Sentence]:
        s = self.s
        self.start("d")
        self.reason("Reason for admission")
        self.diagnoses("Diagnoses")
        self.course("Hospital course")
        for rows in self.readings().values():
            odd = [r for r in rows if level(r)]
            if odd:
                a, b = odd[0], rows[-1]
                text = f"{a.name} was {show_value(a)} ({level(a)}) on {show_time(a.time)}"
                if b is not a:
                    text += f" and {show_value(b)}{f' ({level(b)})' if level(b) else ''} on {show_time(b.time)}"
                self.say("Results", text + ".", self.cite(a.source, b.source))
        self.text_results("Results")
        for m in s.medications:
            if not m.home:
                end = f"stopped {show_time(m.end)}" if m.end else "continued at discharge"
                self.say("Medicines", f"{self.drug(m)}: started {show_time(m.start)}, {end}.", self.cite(m.source))
            elif m.end:
                why = f" ({m.stop_reason.lower()})" if m.stop_reason else ""
                self.say("Medicines", f"Home medicine stopped: {m.name}{why}.", self.cite(m.source))
            else:
                self.say("Medicines", f"Home medicine continued: {m.name}.", self.cite(m.source))
        if s.discharge:
            place = DISPOSITION.get(s.disposition)
            self.say("Discharge", f"Discharged {show_time(s.discharge)}{f' to {place}' if place else ''}."
                     .replace("to home", "home").replace("to against", "against"),
                     self.cite(s.discharge_source, self.h.discharge_source),
                     ("discharge_time_differs", "disposition_differs"))
        return self.out

    def progress_note(self) -> list[Sentence]:
        s, limit = self.s, progress_time(self.s)
        self.start("p")
        self.reason("Reason for stay")
        self.diagnoses("Current diagnoses", limit)
        self.course("Since admission", limit)
        vitals: dict[str, Result] = {}
        for r in s.results:
            if r.category == "vital-signs" and up_to(r.time, limit):
                if r.code not in vitals or r.time > vitals[r.code].time:
                    vitals[r.code] = r
        for r in vitals.values():
            self.say("Latest vital signs", f"{r.name}: {show_value(r)}, {show_time(r.time)}.", self.cite(r.source))
        for rows in self.readings(limit).values():
            if level(rows[-1]):
                r = rows[-1]
                self.say("Latest abnormal results",
                         f"{r.name}: {show_value(r)} ({level(r)}), {show_time(r.time)}.", self.cite(r.source))
        self.text_results("Latest abnormal results", limit)
        for m in s.medications:
            if up_to(m.start, limit) and not (m.end and m.end <= limit):
                self.say("Current medicines", f"{self.drug(m)}.", self.cite(m.source))
            elif m.home and m.end and m.end <= limit:
                self.say("Current medicines", f"Home medicine stopped: {m.name}.", self.cite(m.source))
        return self.out
