"""Placeholder notes from the sentence templates in the hospital's config, no model. They let the screen be built and
tested before the real drafting step exists. Every sentence carries the sources it was built from."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .display import level, show_time, show_value
from .hospital import Hospital
from .model import Result, Stay
from .reconcile import Mismatch, minute


@dataclass
class Sentence:
    id: str
    section: str
    text: str
    sources: list[str]
    disagreements: list[int] = field(default_factory=list)  # positions in the reconciliation list
    gaps: list[int] = field(default_factory=list)  # positions in the list of documentation gaps


def progress_time(stay: Stay) -> datetime:
    return (stay.admit + timedelta(days=2)).replace(hour=8, minute=0, second=0)


def up_to(t: datetime | None, limit: datetime | None) -> bool:
    return limit is None or (t is not None and t <= limit)


class Drafter:
    """Writes from the FHIR stay and adds the matching HL7 segment to each citation."""

    def __init__(self, fhir: Stay, hl7: Stay, mismatches: list[Mismatch], hospital: Hospital):
        self.s, self.h, self.mismatches, self.hospital = fhir, hl7, mismatches, hospital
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

    def note(self, kind: str) -> list[Sentence]:
        self.out, self.prefix = [], kind[0]
        self.limit = progress_time(self.s) if kind == "progress" else None
        for section in self.hospital.notes[kind].sections:
            self.section = section.title
            for part in section.parts:
                getattr(self, part)()
        return self.out

    def say(self, template: str, refs: list[str], kinds: tuple[str, ...] = (), at=None, **facts: str):
        pattern = self.hospital.sentences[template]
        if "medicine" in template and pattern.startswith("{name}"):
            facts["name"] = facts["name"][0].upper() + facts["name"][1:]
        hits = [i for i, m in enumerate(self.mismatches) if m.kind in kinds and (at is None or m.time == at)]
        n = len(self.out) + 1
        self.out.append(Sentence(f"{self.prefix}-{n}", self.section, pattern.format(**facts), refs, hits))

    def now(self, t: datetime | None) -> bool:
        return up_to(t, self.limit)

    # ---- one method per part a config can place in a section: see PARTS in hospital.py ----
    def reason(self):
        s = self.s
        if s.reason:
            self.say("reason", self.cite(s.admit_source, self.h.admit_source), ("admit_time_differs",),
                     time=show_time(s.admit), reason=s.reason.name.split(",")[0].lower())

    def diagnoses(self):
        current = [d for d in self.s.diagnoses if not d.background and self.now(d.time)]
        for d in sorted(current, key=lambda d: not d.principal):
            self.say("principal_diagnosis" if d.principal else "other_diagnosis", self.cite(d.source), name=d.name)

    def history(self):
        for d in self.s.diagnoses:
            if d.background and self.now(d.time):
                self.say("history", self.cite(d.source), name=d.name)

    def moves(self):
        for m in self.s.moves[1:]:
            if self.now(m.start):
                other = next((x.source for x in self.h.moves if minute(x.start) == minute(m.start)), None)
                self.say("move", self.cite(m.source, other), ("unit_differs",), m.start, unit=m.unit,
                         time=show_time(m.start))

    def procedures(self):
        for p in sorted(self.s.procedures, key=lambda p: p.time):
            if self.now(p.time):
                self.say("procedure", self.cite(p.source), name=p.name, time=show_time(p.time))

    def readings(self) -> list[list[Result]]:
        by: dict[str, list[Result]] = {}
        for r in sorted(self.s.results, key=lambda r: r.time):
            if r.category != "vital-signs" and self.now(r.time):
                by.setdefault(r.code, []).append(r)
        return list(by.values())

    def text_results(self):
        for r in (r for rows in self.readings() for r in rows):
            if isinstance(r.value, str) or r.category == "imaging":
                self.say("text_result", self.cite(r.source), name=r.name, value=show_value(r).removesuffix("."),
                         time=show_time(r.time))

    def abnormal_results(self):
        for rows in self.readings():
            odd = [r for r in rows if level(r)]
            if not odd:
                continue
            a, b = odd[0], rows[-1]
            if a is b:
                self.say("result_once", self.cite(a.source), name=a.name, value=show_value(a), flag=level(a),
                         time=show_time(a.time))
            else:
                self.say("result_twice", self.cite(a.source, b.source), name=a.name, first=show_value(a),
                         first_flag=level(a), first_time=show_time(a.time),
                         last=show_value(b) + (f" ({level(b)})" if level(b) else ""), last_time=show_time(b.time))

    def latest_abnormal_results(self):
        for r in (rows[-1] for rows in self.readings()):
            if level(r):
                self.say("latest_result", self.cite(r.source), name=r.name, value=show_value(r), flag=level(r),
                         time=show_time(r.time))

    def vitals(self):
        latest: dict[str, Result] = {}
        for r in self.s.results:
            if r.category == "vital-signs" and self.now(r.time):
                if r.code not in latest or r.time > latest[r.code].time:
                    latest[r.code] = r
        for r in latest.values():
            self.say("vital", self.cite(r.source), name=r.name, value=show_value(r), time=show_time(r.time))

    def medicines(self):
        for m in self.s.medications:
            refs = self.cite(m.source)
            if not m.home and m.end:
                self.say("new_medicine_stopped", refs, name=m.name, start=show_time(m.start), stop=show_time(m.end))
            elif not m.home:
                self.say("new_medicine_continued", refs, name=m.name, start=show_time(m.start))
            elif m.end and m.stop_reason:
                self.say("home_medicine_stopped_why", refs, name=m.name, why=m.stop_reason.lower())
            elif m.end:
                self.say("home_medicine_stopped", refs, name=m.name)
            else:
                self.say("home_medicine_continued", refs, name=m.name)

    def current_medicines(self):
        for m in self.s.medications:
            if self.now(m.start) and not (m.end and m.end <= self.limit):
                self.say("current_medicine", self.cite(m.source), name=m.name)
            elif m.home and m.end and m.end <= self.limit:
                self.say("home_medicine_stopped", self.cite(m.source), name=m.name)

    def discharge(self):
        s = self.s
        if not s.discharge:
            return
        refs = self.cite(s.discharge_source, self.h.discharge_source)
        kinds = ("discharge_time_differs", "disposition_differs")
        if s.disposition in self.hospital.places:
            self.say("discharge_to", refs, kinds, time=show_time(s.discharge),
                     place=self.hospital.places[s.disposition])
        else:
            self.say("discharge", refs, kinds, time=show_time(s.discharge))
