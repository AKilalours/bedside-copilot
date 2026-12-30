"""Write the answer key for one admission."""

from .build import display
from .catalog import DX, LABS, MEDS, PROCS


def truth(chart: dict, hl7_src: dict) -> dict:
    as_of, facts = chart["progress_as_of"], []
    enc = f"Encounter/{chart['encounter_id']}"

    def add(kind, code, name, t, fhir, hl7, required, accept=(), **extra):
        facts.append({"id": f"{chart['id']}-F{len(facts) + 1:03d}", "type": kind, "code": code, "name": name,
                      "accept": list(accept), "time": t.isoformat(), **extra, "required_in": required,
                      "sources": {"fhir": fhir, "hl7": hl7}})

    def both(t):
        return ["discharge_summary"] + ["progress_note"] * (t <= as_of)

    bad = {m["kind"] for m in chart["mismatches"]}
    units = chart["units"]
    add("admission", chart["reason"], DX[chart["reason"]][0], chart["admit"], [enc], hl7_src["admit"],
        both(chart["admit"]), DX[chart["reason"]][1])
    for i, u in enumerate(units[1:], 1):
        disputed = i == len(units) - 1 and "unit_differs" in bad
        add("transfer", None, u["unit"], u["t"], [enc], hl7_src[f"unit{i}"], [], sources_disagree=disputed)
    add("discharge", chart["disposition"][1], chart["disposition"][2], chart["discharge"], [enc],
        hl7_src["discharge"], ["discharge_summary"], sources_disagree="discharge_time_differs" in bad)
    for d in chart["dx"]:
        required = [] if d["disputed"] or d["background"] else both(d["t"])
        add("diagnosis", d["code"], DX[d["code"]][0], d["t"], [f"Condition/{d['id']}"], hl7_src[d["id"]],
            required, DX[d["code"]][1], principal=d["principal"], background=d["background"],
            disputed=d["disputed"])
    for o in chart["obs"]:
        if o["required_in"]:
            loinc, name, unit = display(o["key"])
            lab = LABS.get(o["key"])
            add("result", loinc, name, o["t"], [f"Observation/{o['id']}"], hl7_src.get(o["id"], []),
                o["required_in"], value=o["value"], unit=unit,
                abnormal=lab.abnormal(o["value"]) if lab else None)
    for m in chart["meds"]:
        code, name, plain, _ = MEDS[m["key"]]
        ref = [f"MedicationRequest/{m['id']}"]
        if not m["home"]:
            add("med_started", code, name, m["start"], ref, [], both(m["start"]), [plain],
                stopped=m["end"].isoformat() if m["end"] else None, continued_at_discharge=m["end"] is None)
        elif m["end"]:
            add("med_stopped", code, name, m["end"], ref, [], both(m["end"]), [plain], reason=m["reason"])
        else:
            add("med_home_continued", code, name, m["start"], ref, [], [], [plain])
    for p in chart["procs"]:
        title, plain, more = PROCS[p["code"]]
        add("procedure", p["code"], title, p["t"], [f"Procedure/{p['id']}"], [], both(p["t"]), [plain, *more])

    def refs(item):
        fhir, hl7 = [], []
        for field, kind in (("dx", "Condition"), ("obs", "Observation"), ("procs", "Procedure")):
            for x in item.get(field, []):
                if not x.get("skip_fhir"):
                    fhir.append(f"{kind}/{x['id']}")
                hl7 += hl7_src.get(x["id"], [])
        return {"fhir": fhir, "hl7": hl7}

    def plain(item):
        return {k: v for k, v in item.items() if k not in ("dx", "obs", "procs")} | {"evidence": refs(item)}

    mismatches = []
    for m in chart["mismatches"]:
        o = m.get("obs")
        mismatches.append({k: v for k, v in m.items() if k != "obs"} | (
            {"code": LABS[o["key"]].loinc, "name": LABS[o["key"]].name, "time": o["t"].isoformat()} if o else {}))
    return {"admission": chart["id"], "scenario": chart["scenario"], "patient": chart["patient_id"],
            "progress_note_as_of": as_of.isoformat(), "facts": facts,
            "gaps": [{"id": f"{chart['id']}-G{i + 1}"} | plain(g) for i, g in enumerate(chart["gaps"])],
            "decoys": [plain(d) for d in chart["decoys"]], "mismatches": mismatches}
