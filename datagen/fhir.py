"""Write a chart as a FHIR R4 bundle."""

from .build import display
from .catalog import DX, MEDS, PROCS

BASE = "https://hospital-a.example/fhir"
CAT = "http://terminology.hl7.org/CodeSystem/observation-category"


def cc(system, code, text):
    return {"coding": [{"system": system, "code": code, "display": text}], "text": text}


def category(system, code):
    return [{"coding": [{"system": f"http://terminology.hl7.org/CodeSystem/{system}", "code": code}]}]


def bundle(chart: dict) -> dict:
    sh, pid, eid = chart["shell"], chart["patient_id"], chart["encounter_id"]
    subject, encounter = {"reference": f"Patient/{pid}"}, {"reference": f"Encounter/{eid}"}
    end = chart["fhir"].get("discharge", chart["discharge"]).isoformat()
    out = [{
        "resourceType": "Patient", "id": pid,
        "identifier": [{"type": cc("http://terminology.hl7.org/CodeSystem/v2-0203", "MR", "Medical record number"),
                        "system": "https://hospital-a.example/mrn", "value": chart["mrn"]}],
        "name": [{"use": "official", "family": sh["family"], "given": [sh["given"]]}],
        "gender": sh["gender"], "birthDate": sh["birth_date"],
        "address": [{"city": sh["city"], "state": sh["state"], "country": "US"}],
    }]
    units = chart["units"]
    locations = []
    for i, u in enumerate(units):
        name = u["unit"] if i < len(units) - 1 else chart["fhir"].get("last_unit", u["unit"])
        stop = units[i + 1]["t"].isoformat() if i + 1 < len(units) else end
        locations.append({"location": {"display": f"{name}, bed {u['bed']}"}, "status": "completed",
                          "period": {"start": u["t"].isoformat(), "end": stop}})
    _, dispo, dispo_text = chart["disposition"]
    current = [d for d in chart["dx"] if not d["background"]]
    out.append({
        "resourceType": "Encounter", "id": eid,
        "identifier": [{"system": "https://hospital-a.example/visit", "value": chart["visit"]}],
        "status": "finished",
        "class": {"system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "IMP",
                  "display": "inpatient encounter"},
        "subject": subject,
        "participant": [{"individual": {"display": sh["attending"]}}],
        "period": {"start": chart["admit"].isoformat(), "end": end},
        "reasonCode": [cc("http://hl7.org/fhir/sid/icd-10-cm", chart["reason"], DX[chart["reason"]][0])],
        "diagnosis": [{"condition": {"reference": f"Condition/{d['id']}"}, "rank": i + 1}
                      for i, d in enumerate(current)],
        "hospitalization": {"dischargeDisposition": cc(
            "http://terminology.hl7.org/CodeSystem/discharge-disposition", dispo, dispo_text)},
        "location": locations, "serviceProvider": {"display": "Hospital A"},
    })
    for d in chart["dx"]:
        r = {"resourceType": "Condition", "id": d["id"],
             "clinicalStatus": category("condition-clinical", "active")[0],
             "verificationStatus": category("condition-ver-status", "confirmed")[0],
             "category": category("condition-category",
                                  "problem-list-item" if d["background"] else "encounter-diagnosis"),
             "code": cc("http://hl7.org/fhir/sid/icd-10-cm", d["code"], DX[d["code"]][0]),
             "subject": subject, "encounter": encounter, "recordedDate": d["t"].isoformat()}
        if d["onset"]:
            r["onsetDateTime"] = d["onset"]
        out.append(r)
    for o in chart["obs"]:
        if o.get("skip_fhir"):
            continue
        loinc, name, unit = display(o["key"])
        kind = {"lab": "laboratory", "micro": "laboratory", "vital": "vital-signs", "imaging": "imaging"}
        r = {"resourceType": "Observation", "id": o["id"], "status": "final",
             "category": [{"coding": [{"system": CAT, "code": kind[o["kind"]]}]}],
             "code": cc("http://loinc.org", loinc, name), "subject": subject,
             "effectiveDateTime": o["t"].isoformat()}
        if not o.get("prior"):
            r["encounter"] = encounter
        if o["kind"] in ("lab", "vital") or o["key"] == "EF":
            r["valueQuantity"] = {"value": o.get("fhir_value", o["value"]), "unit": unit,
                                  "system": "http://unitsofmeasure.org", "code": unit}
        else:
            r["valueString"] = o["value"]
        if o["kind"] == "lab":
            r |= reference_range(o)
        out.append(r)
    for m in chart["meds"]:
        code, name = MEDS[m["key"]][:2]
        bounds = {"start": m["start"].isoformat()}
        status = "active"
        if m["end"]:
            bounds["end"] = m["end"].isoformat()
            status = "stopped" if m["home"] else "completed"
        r = {"resourceType": "MedicationRequest", "id": m["id"], "status": status, "intent": "order",
             "category": category("medicationrequest-category", "community" if m["home"] else "inpatient"),
             "medicationCodeableConcept": cc("http://www.nlm.nih.gov/research/umls/rxnorm", code, name),
             "subject": subject, "authoredOn": m["start"].isoformat(),
             "dosageInstruction": [{"timing": {"repeat": {"boundsPeriod": bounds}}}]}
        if not m["home"]:
            r["encounter"] = encounter
        if m["reason"]:
            r["statusReason"] = {"text": m["reason"]}
        out.append(r)
    for p in chart["procs"]:
        out.append({"resourceType": "Procedure", "id": p["id"], "status": "completed",
                    "code": {"coding": [{"system": "http://www.cms.gov/Medicare/Coding/ICD10",
                                         "code": p["code"], "display": PROCS[p["code"]][0]}],
                             "text": PROCS[p["code"]][1]},
                    "subject": subject, "encounter": encounter, "performedDateTime": p["t"].isoformat()})
    return {"resourceType": "Bundle", "type": "collection",
            "entry": [{"fullUrl": f"{BASE}/{r['resourceType']}/{r['id']}", "resource": r} for r in out]}


def reference_range(o: dict) -> dict:
    from .catalog import LABS
    lab = LABS[o["key"]]
    rng = {}
    for side, v in (("low", lab.low), ("high", lab.high)):
        if v is not None:
            rng[side] = {"value": v, "unit": lab.unit}
    v = o.get("fhir_value", o["value"])
    flag = "L" if lab.low is not None and v < lab.low else "H" if lab.high is not None and v > lab.high else "N"
    return {"referenceRange": [rng], "interpretation": [{"coding": [{
        "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation", "code": flag}]}]}
