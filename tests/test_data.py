"""These tests read only the finished FHIR and HL7 files. They work out the gaps and mismatches on their own
and compare the result with the answer key, so a mistake in the generator cannot hide in its own key."""

import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from datagen.generate import manifest, render
from datagen.hl7 import esc

when = dt.datetime.fromisoformat
LAB_UNITS = {"mEq/L": "mmol/L", "K/uL": "10*3/uL", "mIU/L": "m[IU]/L", "mmHg": "mm[Hg]", "pH": "[pH]",
             "mL/min/1.73m2": "mL/min/{1.73_m2}"}
# LOINC: (low limit, high limit, diagnosis prefixes that explain it, medicines or procedures that treat it)
ACTION = {
    "2951-2": (130, 150, ["E87.1"], []),
    "2823-3": (3.0, 5.9, ["E87.6"], ["potassium chloride"]),
    "2160-0": (None, 2.0, ["N17", "N18", "N28"], []),
    "2345-7": (55, 300, ["E10", "E11", "R73.9"], ["insulin"]),
    "718-7": (8.0, None, ["D62", "D64"], ["Red Blood Cells"]),
    "6690-2": (None, 18.0, ["A41", "J13", "J18", "N39"], []),
    "777-3": (80, None, ["D69.6"], []),
    "2524-7": (None, 4.0, ["A41", "R65"], []),
    "89579-7": (None, 100, ["I21"], []),
    "30934-4": (None, 500, ["I50"], []),
    "4548-4": (None, 9.0, ["E10", "E11"], ["insulin"]),
    "19123-9": (1.2, None, ["E83.42"], ["magnesium sulfate"]),
    "17861-6": (None, 12.0, ["E83.52"], []),
    "3016-3": (None, 10.0, ["E03"], ["levothyroxine"]),
    "3040-3": (None, 180, ["K85"], []),
    "16362-6": (None, 100, ["K76.82"], ["lactulose"]),
    "2019-8": (None, 60, ["J96"], []),
}


class Admission:
    def __init__(self, adm, a):
        self.id, self.split, self.unseen, self.scenario = adm, a["split"], a["unseen"], a["scenario"]
        self.files, self.truth = a["files"], json.loads(a["files"]["truth.json"])
        self.bundle = json.loads(a["files"]["fhir.json"])
        self.by = defaultdict(list)
        self.ref = {}
        for e in self.bundle["entry"]:
            r = e["resource"]
            self.by[r["resourceType"]].append(r)
            self.ref[f"{r['resourceType']}/{r['id']}"] = r
        self.enc = self.by["Encounter"][0]
        self.msgs = {}
        for name in sorted(f for f in self.files if f.startswith("hl7/")):
            segs = [s.split("|") for s in self.files[name].split("\r") if s]
            self.msgs[segs[0][9]] = segs
        self.codes = {c["code"]["coding"][0]["code"] for c in self.by["Condition"]}

    def segment(self, ref):
        cid, seg = ref.split("/")
        name, n = seg.split("-")
        return next(s for s in self.msgs[cid] if s[0] == name and s[1] == n)

    def labs(self):
        """Lab results of this stay: (LOINC, value, time)."""
        return [(o["code"]["coding"][0]["code"], o["valueQuantity"]["value"], when(o["effectiveDateTime"]))
                for o in self.by["Observation"]
                if o["category"][0]["coding"][0]["code"] == "laboratory" and "valueQuantity" in o
                and "encounter" in o]

    def obs(self, loinc):
        return [o for o in self.by["Observation"] if o["code"]["coding"][0]["code"] == loinc]


@pytest.fixture(scope="session")
def data():
    return render()


@pytest.fixture(scope="session")
def adms(data):
    return [Admission(k, v) for k, v in data.items()]


def test_regenerated_data_matches_the_frozen_manifest(data):
    assert manifest(data) == json.loads(Path("data/manifest.json").read_text())


def test_split_is_40_40_and_no_patient_is_shared(adms):
    assert Counter(a.split for a in adms) == {"dev": 40, "heldout": 40}
    people = {(a.by["Patient"][0]["name"][0]["family"], a.by["Patient"][0]["birthDate"]) for a in adms}
    assert len({a.by["Patient"][0]["id"] for a in adms}) == len(people) == 80
    dev = {a.scenario for a in adms if a.split == "dev"}
    assert all((a.scenario not in dev) == a.unseen for a in adms)
    assert sum(a.unseen for a in adms) == 16


def test_every_fact_is_in_its_cited_fhir_resource(adms):
    for a in adms:
        assert a.truth["facts"]
        for f in a.truth["facts"]:
            assert len(f["sources"]["fhir"]) == 1, f
            r = a.ref[f["sources"]["fhir"][0]]
            body = json.dumps(r)
            if f["code"]:
                assert f["code"] in body, f
            if f["type"] == "result":
                got = r["valueQuantity"]["value"] if "valueQuantity" in r else r["valueString"]
                assert got == f["value"] and r["effectiveDateTime"] == f["time"]
            elif f["type"] == "transfer" and not f["sources_disagree"]:
                assert any(loc["location"]["display"].startswith(f["name"]) and loc["period"]["start"] == f["time"]
                           for loc in r["location"])
            elif f["type"] == "discharge" and not f["sources_disagree"]:
                assert r["period"]["end"] == f["time"]
            elif f["type"] == "med_stopped":
                assert r["status"] == "stopped" and r["statusReason"]["text"] == f["reason"]


def test_every_hl7_source_points_at_the_right_segment(adms):
    for a in adms:
        for f in a.truth["facts"]:
            if f["type"] in ("admission", "transfer", "discharge", "diagnosis"):
                assert f["sources"]["hl7"], f
            for ref in f["sources"]["hl7"]:
                seg = a.segment(ref)
                if f["type"] == "diagnosis":
                    assert seg[3].split("^")[0] == f["code"]
                elif f["type"] == "transfer":
                    assert seg[3].startswith(f["name"])
                elif f["type"] == "result":
                    assert seg[3].split("^")[0] == f["code"]
                    same = seg[5] == f["value"] if isinstance(f["value"], str) else float(seg[5]) == f["value"]
                    assert same, f


def test_unaddressed_labs_found_independently_match_the_key(adms):
    for a in adms:
        found = set()
        rows = a.labs()
        for code, v, t in rows:
            if code not in ACTION:
                continue
            low, high, dx, treat = ACTION[code]
            if not ((low is not None and v < low) or (high is not None and v > high)):
                continue
            repeated = any(c == code and t2 > t for c, _, t2 in rows)
            explained = any(c.startswith(p) for c in a.codes for p in dx)
            window = (t - dt.timedelta(hours=2), t + dt.timedelta(hours=24))
            orders = [(json.dumps(m["medicationCodeableConcept"]), when(m["authoredOn"]))
                      for m in a.by["MedicationRequest"]]
            orders += [(json.dumps(p["code"]), when(p["performedDateTime"])) for p in a.by["Procedure"]]
            treated = any(word in text and window[0] <= t2 <= window[1] for text, t2 in orders for word in treat)
            if not (repeated or explained or treated):
                found.add((code, v))
        planted = set()
        for g in a.truth["gaps"]:
            if g["type"] == "unaddressed_abnormal_lab":
                r = a.ref[g["evidence"]["fhir"][0]]
                planted.add((r["code"]["coding"][0]["code"], r["valueQuantity"]["value"]))
        assert found == planted, a.id


def test_conflicts_found_independently_match_the_key(adms):
    for a in adms:
        found = set()
        days = defaultdict(list)
        for o in a.obs("29463-7"):
            days[o["effectiveDateTime"][:10]].append(o["valueQuantity"]["value"])
        if any(max(v) / min(v) > 1.1 for v in days.values()):
            found.add("weight")
        if any(c[:3] == "E10" for c in a.codes) and any(c[:3] == "E11" for c in a.codes):
            found.add("diabetes_type")
        ef = [o["valueQuantity"]["value"] for o in a.obs("10230-1")]
        if "I50.33" in a.codes and ef and min(ef) < 40:
            found.add("ef")
        if "S72.002A" in a.codes and any("Right Hip" in json.dumps(p) for p in a.by["Procedure"]):
            found.add("laterality")
        assert found == {g["subtype"] for g in a.truth["gaps"] if g["type"] == "conflicting_values"}, a.id


def test_missing_specificity_matches_the_key(adms):
    vague = {"I50.9", "J18.9", "J96.00", "A41.9", "N18.9", "E11.9", "J96.20", "D64.9", "N28.9", "K85.90",
             "I63.9", "S72.009A", "E46"}
    for a in adms:
        current = {c["code"]["coding"][0]["code"] for c in a.by["Condition"]
                   if c["category"][0]["coding"][0]["code"] == "encounter-diagnosis"}
        gaps = [g for g in a.truth["gaps"] if g["type"] == "missing_specificity"]
        assert current & vague == {g["subtype"] for g in gaps}, a.id
        for g in gaps:
            assert g["supported_code"] not in a.codes
            assert len(g["evidence"]["fhir"]) >= 2, "the vague diagnosis and something that supports more detail"


def lab_table_from_hl7(a):
    out = {}
    for segs in a.msgs.values():  # in order of arrival, so a correction replaces the first result
        for s in segs:
            if s[0] == "OBX" and s[2] == "NM":
                t = dt.datetime.strptime(s[14], "%Y%m%d%H%M%S%z")
                out[s[3].split("^")[0], t] = (float(s[5]), LAB_UNITS.get(s[6], s[6]))
    return out


def test_mismatches_found_independently_match_the_key(adms):
    for a in adms:
        found = Counter()
        hl7 = lab_table_from_hl7(a)
        fhir = {(o["code"]["coding"][0]["code"], when(o["effectiveDateTime"])):
                (o["valueQuantity"]["value"], o["valueQuantity"]["unit"]) for o in a.by["Observation"]
                if "encounter" in o and "valueQuantity" in o
                and o["category"][0]["coding"][0]["code"] == "laboratory"}
        for k in hl7.keys() | fhir.keys():
            if k not in fhir:
                found["lab_missing_in_fhir"] += 1
            elif k not in hl7:
                found["lab_missing_in_hl7"] += 1
            elif hl7[k] != fhir[k]:
                found["lab_value_differs"] += 1
        last = list(a.msgs.values())
        a03 = next(m for m in last if m[0][8].startswith("ADT^A03"))
        pv1 = next(s for s in a03 if s[0] == "PV1")
        if dt.datetime.strptime(pv1[45], "%Y%m%d%H%M%S%z") != when(a.enc["period"]["end"]):
            found["discharge_time_differs"] += 1
        if not a.enc["location"][-1]["location"]["display"].startswith(pv1[3].split("^")[0]):
            found["unit_differs"] += 1
        pid = next(s for s in a03 if s[0] == "PID")
        if pid[7] != a.by["Patient"][0]["birthDate"].replace("-", ""):
            found["birth_date_differs"] += 1
        assert found == Counter(m["kind"] for m in a.truth["mismatches"]), a.id


def test_events_fall_inside_the_stay(adms):
    for a in adms:
        start, end = when(a.enc["period"]["start"]), when(a.enc["period"]["end"])
        if any(m["kind"] == "discharge_time_differs" for m in a.truth["mismatches"]):
            continue
        for r in a.ref.values():
            if "encounter" not in r:
                continue
            for field in ("effectiveDateTime", "authoredOn", "performedDateTime", "recordedDate"):
                if field in r:
                    assert start <= when(r[field]) <= end, (a.id, r["resourceType"], r[field])
            if r["resourceType"] == "MedicationRequest":
                p = r["dosageInstruction"][0]["timing"]["repeat"]["boundsPeriod"]
                assert when(p["start"]) < when(p.get("end", end.isoformat())) <= end
        times = [m[0][6] for m in a.msgs.values()]
        assert times == sorted(times)


def test_ids_and_references_resolve(adms):
    for a in adms:
        assert len(a.ref) == len(a.bundle["entry"])
        for target in re.findall(r'"reference": "([^"]+)"', json.dumps(a.bundle)):
            assert target in a.ref


def test_patient_files_do_not_reveal_the_answer_key(adms):
    for a in adms:
        text = " ".join(v for k, v in a.files.items() if k != "truth.json").lower()
        for word in ("synthea", "planted", "decoy", "heldout", "held-out", "mismatch", "sepsis_uti", "scenario"):
            assert word not in text, (a.id, word)


def test_fhir_resources_are_valid_r4(adms):
    from fhir.resources.R4B import get_fhir_model_class
    for a in adms:
        for r in a.ref.values():
            get_fhir_model_class(r["resourceType"]).model_validate(r)


@pytest.mark.parametrize("part", range(4))
def test_hl7_messages_are_valid_2_5_1(adms, part):
    from hl7apy.parser import parse_message
    seen = set()
    for a in adms[part::4]:
        for name, text in a.files.items():
            if name.startswith("hl7/"):
                msg = parse_message(text, find_groups=True)
                msg.validate()
                seen.add(msg.msh.msh_9.to_er7())
    assert len(seen) == 4


def test_hl7_escaping():
    assert esc(r"a|b^c&d~e\f") == r"a\F\b\S\c\T\d\R\e\E\f"
