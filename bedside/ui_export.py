"""Turn hospital stays into the files the screen reads.

  python -m bedside.ui_export hospitals/<name>.yaml <output folder>

The config names the folder of admissions. Each admission folder holds fhir.json and hl7/*.hl7. Nothing else in it is
opened."""

import json
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

from .display import level, show_time, show_value
from .fhir import Bundle, read_stay
from .gaps import find_gaps
from .hl7 import Message, Reader, build_stay, parse
from .hospital import ConfigError, Hospital, load
from .model import Stay
from .query_check import chart_text, problems
from .reconcile import reconcile
from .template_draft import Drafter, progress_time

LABELS = {
    "lab_value_differs": "Lab value differs", "lab_unit_differs": "Lab unit differs",
    "lab_missing_in_fhir": "Lab result missing in FHIR", "lab_missing_in_hl7": "Lab result missing in HL7",
    "discharge_time_differs": "Discharge time differs", "birth_date_differs": "Birth date differs",
    "unit_differs": "Hospital unit differs", "admit_time_differs": "Admission time differs",
}
SEGMENTS = {
    "DG1": [("Diagnosis", 3), ("Recorded", 5)],
    "OBX": [("Test", 3), ("Value", 5), ("Unit", 6), ("Reference range", 7), ("Flag", 8), ("Status", 11),
            ("Collected", 14)],
    "PID": [("Record number", 3), ("Name", 5), ("Birth date", 7), ("Sex", 8)],
}


def age(born: str, on: date) -> int:
    b = date.fromisoformat(born)
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day))


def hl7_source(ref: str, raw: dict[str, str], hospital: Hospital) -> dict:
    cid, where = ref.split("/")
    name, n = where.split("-")
    lines = [x for x in raw[cid].split("\r") if x]
    line = [x for x in lines if x.startswith(name + "|")][int(n) - 1]
    f, r = line.split("|"), Reader(raw[cid], hospital.layout)

    def text(i: int) -> str:
        parts = f[i].split("^") if len(f) > i else [""]
        if name in ("DG1", "OBX") and i == 3:
            return f"{parts[1]} ({parts[0]})"
        if (name, i) in (("DG1", 5), ("OBX", 14)) and parts[0]:
            return show_time(r.time(f, i, ""))
        if name == "OBX" and i in (8, 11):
            return {"H": "High", "L": "Low", "A": "Abnormal", "F": "Final", "C": "Corrected"}.get(parts[0], parts[0])
        return " ".join(p for p in parts if p) if (name, i) != ("PID", 3) else parts[0]
    if name == "PV1":  # the place of each value depends on the hospital
        rows = [[label, f"{r.find(unit)}, bed {r.find(bed)}"] for label, unit, bed in (
            ("Unit", "unit", "bed"), ("Previous unit", "previous_unit", "previous_bed")) if r.find(unit)]
        rows += [[label, show_time(t)] for label, x in (("Admitted", "admit_time"), ("Discharged", "discharge_time"))
                 if (t := r.find_time(x))]
    else:
        rows = [[label, text(i)] for label, i in SEGMENTS[name] if text(i)]
    kind = " ".join(lines[0].split("|")[8].split("^")[:2])
    return {"ref": ref, "system": "HL7 v2", "title": f"{kind} message, {name} segment {n}",
            "fields": rows, "raw": line}


def fhir_source(ref: str, bundle: Bundle) -> dict:
    kind, rid = ref.split("/")
    r = bundle.read(kind, rid)
    rows = []

    def add(label, value):
        if value not in (None, ""):
            rows.append([label, str(value)])

    def stamp(text):
        from .fhir import when
        return show_time(when(text)) if text else None
    if kind == "Encounter":
        add("Reason", r["reasonCode"][0]["text"] if r.get("reasonCode") else None)
        add("Admitted", stamp(r["period"].get("start")))
        add("Discharged", stamp(r["period"].get("end")))
        for x in r.get("location", []):
            add("Unit", f"{x['location']['display']}, from {stamp(x['period']['start'])}")
        add("Discharged to", r.get("hospitalization", {}).get("dischargeDisposition", {}).get("text"))
    else:
        concept = r.get("code") or r.get("medicationCodeableConcept")
        add("Name", concept["text"])
        add("Code", concept["coding"][0]["code"])
        if "valueQuantity" in r:
            add("Value", f"{r['valueQuantity']['value']} {r['valueQuantity']['unit']}")
        add("Value", r.get("valueString"))
        span = (r.get("referenceRange") or [{}])[0]
        if span:
            add("Reference range", " to ".join(str(span[k]["value"]) for k in ("low", "high") if k in span))
        add("Time", stamp(r.get("effectiveDateTime") or r.get("performedDateTime") or r.get("recordedDate")))
        add("Ordered", stamp(r.get("authoredOn")))
        add("Status", r.get("status"))
        add("Reason stopped", r.get("statusReason", {}).get("text"))
    return {"ref": ref, "system": "FHIR", "title": kind, "fields": rows, "raw": json.dumps(r, indent=2)}


def timeline(s: Stay, d: Drafter) -> list[dict]:
    rows = [(s.admit, "stay", f"Admitted to {s.moves[0].unit}" if s.moves else "Admitted",
             d.cite(s.admit_source, d.h.admit_source), "")]
    for m in s.moves[1:]:
        other = next((x.source for x in d.h.moves if x.start == m.start), None)
        rows.append((m.start, "stay", f"Moved to {m.unit}", d.cite(m.source, other), ""))
    if s.discharge:
        rows.append((s.discharge, "stay", "Discharged", d.cite(s.discharge_source, d.h.discharge_source), ""))
    for x in s.diagnoses:
        if not x.background:
            rows.append((x.time, "diagnosis", x.name, d.cite(x.source), ""))
    for r in s.results:
        if r.category == "vital-signs":
            continue
        if level(r):
            rows.append((r.time, "result", f"{r.name} {show_value(r)}", d.cite(r.source), level(r)))
        elif isinstance(r.value, str) or r.category == "imaging":
            rows.append((r.time, "result", f"{r.name}: {show_value(r)}", d.cite(r.source), ""))
    for m in s.medications:
        if not m.home:
            rows.append((m.start, "medicine", f"Started {m.name}", d.cite(m.source), ""))
        if m.end:
            rows.append((m.end, "medicine", f"Stopped {m.name}", d.cite(m.source), ""))
    for p in s.procedures:
        rows.append((p.time, "procedure", p.name, d.cite(p.source), ""))
    rows.sort(key=lambda r: r[0])
    return [{"id": f"t{i}", "day": f"Day {(t.date() - s.admit.date()).days}", "date": f"{t:%b} {t.day}",
             "time": f"{t:%H:%M}", "kind": k, "text": text, "sources": refs, "level": lv}
            for i, (t, k, text, refs, lv) in enumerate(rows)]


def with_year(t: datetime | None) -> str | None:
    return f"{t:%b} {t.day}, {t:%Y, %H:%M}" if t else None


def show(value) -> str | None:
    return show_time(value) if hasattr(value, "strftime") else value


def read_messages(folder: Path, hospital: Hospital) -> list[tuple[Message, str]]:
    return [(parse(raw, hospital.layout), raw.decode()) for p in sorted((folder / "hl7").glob("*.hl7"))
            for raw in [p.read_bytes()]]


def export(folder: Path, hospital: Hospital) -> dict:
    read = read_messages(folder, hospital)
    raw = {m.control_id: text for m, text in read}
    bundle = Bundle(json.loads((folder / "fhir.json").read_text()))
    enc = next(r for r in bundle.items if r["resourceType"] == "Encounter")
    s = read_stay(bundle, enc["subject"]["reference"].split("/")[1], enc["id"])
    h = build_stay([m for m, _ in read])
    found = reconcile(h, s)
    d = Drafter(s, h, found, hospital)
    notes = {"discharge": d.note("discharge"), "progress": d.note("progress")}
    events = timeline(s, d)
    differences = [{"label": LABELS.get(m.kind, m.kind.replace("_", " ").capitalize()), "item": m.field if m.code
                    else "", "hl7": show(m.hl7), "fhir": show(m.fhir), "time": show(m.time),
                    "sources": [x for x in (m.hl7_source, m.fhir_source) if x]} for m in found]
    chart, gaps, about = chart_text(s, h), [], []
    for g in find_gaps(s, h, hospital.checks_off):
        # for a vague diagnosis the other evidence is context: only the diagnosis itself is marked in the note
        about.append(set(g.evidence[0].sources if g.type == "missing_specificity" else g.sources))
        ok = not problems(g, chart)  # a query that could lead the clinician is never shown
        gaps.append({"title": g.title, "sources": g.sources, "intro": g.intro if ok else None,
                     "question": g.question if ok else None, "evidence": [
                         {"text": e.text, "time": show_time(e.time), "sources": e.sources} for e in g.evidence]})
    for x in notes["discharge"] + notes["progress"]:
        own = {r for r in x.sources if not r.startswith("Encounter/")}
        x.gaps = [i for i, refs in enumerate(about) if own & refs]
    used = {x for n in notes.values() for y in n for x in y.sources}
    used |= {x for y in events + differences + gaps for x in y["sources"] if not x.startswith("Patient/")}
    sources = {}
    for ref in sorted(used):
        sources[ref] = hl7_source(ref, raw, hospital) if ref.split("/")[0] in raw else fhir_source(ref, bundle)
    for y in differences:
        y["sources"] = [x for x in y["sources"] if x in sources]
    p = s.patient
    return {
        "id": folder.name, "name": f"{p.given} {p.family}", "age": age(p.birth_date, s.admit.date()), "sex": p.sex,
        "birthDate": p.birth_date, "mrn": p.mrn, "attending": s.attending,
        "reason": s.reason.name.split(",")[0] if s.reason else "", "unit": s.moves[-1].unit if s.moves else "",
        "admitted": with_year(s.admit), "discharged": with_year(s.discharge),
        "progressAsOf": show_time(progress_time(s)), "timeline": events, "differences": differences, "gaps": gaps,
        "notes": {k: [vars(x) for x in v] for k, v in notes.items()}, "sources": sources}


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        hospital = load(Path(sys.argv[1]))
    except ConfigError as e:
        sys.exit(str(e))
    out = Path(sys.argv[2])
    folders = sorted(p for p in hospital.messages.glob("*") if p.is_dir())
    if not folders:
        sys.exit(f"No admissions in {hospital.messages}. Run `make data` for the sample hospitals.")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    index = []
    for folder in folders:
        a = export(folder, hospital)
        (out / f"{a['id']}.json").write_text(json.dumps(a, ensure_ascii=False))
        index.append({k: a[k] for k in ("id", "name", "age", "sex", "reason", "admitted")})
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False))
    (out / "hospital.json").write_text(json.dumps({
        "id": hospital.id, "name": hospital.name, "notes": {k: n.title for k, n in hospital.notes.items()},
        "checksOff": len(hospital.checks_off)}, ensure_ascii=False))
    print(f"{hospital.name}: {len(index)} admissions written to {out}")


if __name__ == "__main__":
    main()
