"""Compare the HL7 and FHIR versions of one stay and list every disagreement. Neither side is assumed right."""

from dataclasses import dataclass
from datetime import datetime

from .codes import to_ucum
from .model import Stay


@dataclass
class Mismatch:
    kind: str
    field: str
    hl7: object
    fhir: object
    hl7_source: str | None = None
    fhir_source: str | None = None
    code: str | None = None
    time: datetime | None = None


def minute(t: datetime | None) -> float | None:
    return t.timestamp() // 60 if t else None


def reconcile(h: Stay, f: Stay) -> list[Mismatch]:
    out: list[Mismatch] = []

    def compare(kind, name, a, b, sa, sb, same=None):
        if not (same if same is not None else a == b):
            out.append(Mismatch(kind, name, a, b, sa, sb))

    hp, fp = h.patient, f.patient
    for name in ("mrn", "family", "given", "sex", "birth_date"):
        a, b = getattr(hp, name) or "", getattr(fp, name) or ""
        compare(f"{name}_differs", f"patient.{name}", a, b, hp.source, fp.source, a.casefold() == b.casefold())
    compare("visit_differs", "visit", h.visit, f.visit, h.admit_source, f.admit_source)
    compare("admit_time_differs", "admit", h.admit, f.admit, h.admit_source, f.admit_source,
            minute(h.admit) == minute(f.admit))
    if h.discharge or f.discharge:
        compare("discharge_time_differs", "discharge", h.discharge, f.discharge, h.discharge_source,
                f.discharge_source, minute(h.discharge) == minute(f.discharge))
        compare("disposition_differs", "disposition", h.disposition, f.disposition, h.discharge_source,
                f.discharge_source)

    hm, fm = {minute(m.start): m for m in h.moves}, {minute(m.start): m for m in f.moves}
    for t in sorted(hm.keys() | fm.keys(), key=lambda x: x or 0):
        a, b = hm.get(t), fm.get(t)
        if a and b and (a.unit.casefold(), a.bed) == (b.unit.casefold(), b.bed):
            continue
        kind = "unit_differs" if a and b else "unit_missing_in_fhir" if a else "unit_missing_in_hl7"
        out.append(Mismatch(kind, "location", a and f"{a.unit}, bed {a.bed}", b and f"{b.unit}, bed {b.bed}",
                            a and a.source, b and b.source, time=(a or b).start))

    if h.discharge:  # final diagnoses arrive with the discharge message
        hd = {d.code: d for d in h.diagnoses}
        fd = {d.code: d for d in f.diagnoses}
        for code in sorted(hd.keys() ^ fd.keys()):
            a, b = hd.get(code), fd.get(code)
            out.append(Mismatch("diagnosis_missing_in_fhir" if a else "diagnosis_missing_in_hl7", "diagnosis",
                                a and a.name, b and b.name, a and a.source, b and b.source, code))

    hr = {(r.code, minute(r.time)): r for r in h.results}
    fr = {(r.code, minute(r.time)): r for r in f.results if r.category == "laboratory"}
    for key in sorted(hr.keys() | fr.keys(), key=lambda k: (k[1] or 0, k[0])):
        a, b = hr.get(key), fr.get(key)
        if a and b:
            if (a.value, a.comparator, a.unit) == (b.value, b.comparator, to_ucum(b.unit, b.code)):
                continue
            kind = "lab_value_differs" if (a.value, a.comparator) != (b.value, b.comparator) else "lab_unit_differs"
        else:
            kind = "lab_missing_in_fhir" if a else "lab_missing_in_hl7"
        x = a or b
        show = [r and f"{r.comparator}{r.value} {r.unit}".strip() for r in (a, b)]
        out.append(Mismatch(kind, x.name, *show, a and a.source, b and b.source, x.code, x.time))
    return out
