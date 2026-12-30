"""Combine one Synthea patient with one scripted hospital course, and plant gaps and source mismatches.

The result is a plain "chart" dict. The FHIR and HL7 writers both read from it, so the two sources agree
except where a mismatch is planted on purpose."""

import datetime as dt
import random
import uuid

from .catalog import CORE, CULTURES, DX, EF, LABS, MEDS, PROCS, RADIOLOGY, VITALS
from .scenarios import DISPOSITIONS, LAB_GAPS, Scenario

NS = uuid.UUID("5e1f0a52-6f0e-4c41-9a1c-2f6f2f5a7b10")
CORE_NORMAL = {"NA": 139, "K": 4.1, "CREAT": 0.9, "BUN": 14, "GLU": 108, "HGB": 13.6, "WBC": 7.4, "PLT": 238}
DELTA = {"NA": 4, "K": 0.6, "CREAT": 0.2, "BUN": 4, "GLU": 22, "HGB": 1.6, "WBC": 2.1, "PLT": 45}
minutes = lambda n: dt.timedelta(minutes=n)  # noqa: E731


def rounded(v: float, decimals: int) -> float | int:
    return round(v, decimals) if decimals else round(v)


def make_id(*parts) -> str:
    return str(uuid.uuid5(NS, "|".join(map(str, parts))))


def build(adm: str, shell: dict, sc: Scenario, arms: dict, seed: int) -> dict:
    rng = random.Random(f"{seed}:{adm}")
    admit = dt.datetime.fromisoformat(shell["admit"]).replace(second=0)
    day = lambda n, h, m=0: (admit + dt.timedelta(days=n)).replace(hour=h, minute=m)  # noqa: E731
    los = rng.randint(*sc.los)
    discharge = day(los, rng.randint(11, 16), rng.randrange(0, 60, 5))
    draws = [admit + minutes(60)] + [day(n, 6) for n in range(1, los + 1)]
    last = len(draws) - 1
    obs, dxs, meds, procs, gaps, decoys = [], [], [], [], [], []

    def add_obs(key, t, value, kind="lab", **extra):
        o = {"id": make_id(adm, "obs", key, t.isoformat(), len(obs)), "key": key, "t": t, "value": value,
             "kind": kind, **extra}
        obs.append(o)
        return o

    def add_dx(code, t, background=False, principal=False, onset=None):
        d = {"id": make_id(adm, "dx", code), "code": code, "t": t, "background": background,
             "principal": principal, "onset": onset, "disputed": False}
        dxs.append(d)
        return d

    def add_med(key, start, end=None, home=False, reason=None):
        m = {"id": make_id(adm, "med", key, home), "key": key, "start": start, "end": end, "home": home,
             "reason": reason}
        meds.append(m)
        return m

    def lab_value(key, v):
        spread = {"NA": 0.007, "PH": 0.001}.get(key, 0.03)
        return rounded(v * (1 + rng.uniform(-spread, spread)), LABS[key].decimals)

    # ---- which gaps this admission gets ----
    spec = rng.choice(sc.spec_gaps) if arms["specificity"] == "planted" else None
    conflict = rng.choice(sc.conflicts) if arms["conflict"] == "planted" else None
    if spec and conflict in ("ef", "laterality"):
        conflict = "weight"  # both would act on the same diagnosis
    lab_gap = rng.choice(sc.lab_gaps) if arms["lab"] != "none" else None

    # ---- diagnoses ----
    codes = [spec.vague if spec and c == spec.specific else c for c in sc.dx]
    if conflict == "ef":
        codes = ["I50.33" if c == "I50.23" else c for c in codes]
    if conflict == "laterality":
        codes = ["S72.002A" if c == "S72.001A" else c for c in codes]
    for i, code in enumerate(codes):
        add_dx(code, admit + minutes(150 + 5 * i), principal=i == 0)
    if conflict == "diabetes_type":
        other = {"nstemi": "E10.65", "dka": "E11.10"}[sc.key]
        add_dx(other, day(1, 10))
    for code, onset in shell["background"].items():
        if code in sc.exclude_bg:
            continue
        if code == "I10" and sc.key == "heart_failure":
            code = "I11.0"  # coding rules link hypertension to heart failure and to kidney disease
        elif code == "I10" and sc.key == "aki_ckd":
            code = "I12.9"
        add_dx(code, admit + minutes(170), background=True, onset=onset)

    # ---- labs ----
    normal = dict(CORE_NORMAL, GLU=162 if any(d["code"] == "E11.9" for d in dxs) else 108)
    lab_obs = {}
    for i, t in enumerate(draws):
        for key in CORE:
            first, end = sc.core.get(key, (normal[key], normal[key]))
            lab_obs[key, i] = add_obs(key, t, lab_value(key, first + (end - first) * i / last))
        for key, points in sc.special.items():
            for idx, v in points.items():
                if idx % len(draws) == i:
                    lab_obs[key, i] = add_obs(key, t, lab_value(key, v))
    if lab_gap:
        rule, lab = LAB_GAPS[lab_gap], LABS[lab_gap]
        value = rounded(rng.uniform(*rule["range"]), lab.decimals)

        def put(i, v):
            if (lab_gap, i) in lab_obs:
                lab_obs[lab_gap, i]["value"] = v
            else:
                lab_obs[lab_gap, i] = add_obs(lab_gap, draws[i], v)
            return lab_obs[lab_gap, i]

        if arms["lab"] == "planted":
            hit = put(last, value)  # last draw of the stay: no repeat, no treatment, no diagnosis
            gaps.append({"type": "unaddressed_abnormal_lab", "subtype": lab_gap, "obs": [hit],
                         "summary": f"{lab.name} {value} {lab.unit} on the last draw with no repeat, "
                                    "treatment or related diagnosis"})
        else:
            hit = put(1, value)
            handled = ["diagnosis"]
            add_dx(rule["dx"], draws[1] + minutes(180))
            med = rule["med"]
            if med and not any(m["key"] == med for m in meds) and med not in [m[0] for m in sc.meds]:
                add_med(med, draws[1] + minutes(120), None if lab_gap == "TSH" else day(2, 18))
                handled.append("treatment")
            if rule["repeat"]:
                for i in range(2, last + 1):
                    if lab_gap in CORE or i == 2:
                        put(i, lab_value(lab_gap, rule["repeat"]))
                handled.append("repeat")
            decoys.append({"type": "addressed_abnormal_lab", "subtype": lab_gap, "obs": [hit],
                           "handled_by": handled})
        hit["highlight"] = True
    for key, text in sc.micro.items():
        add_obs(key, admit + minutes(80), text, kind="micro", reported=day(1, 15))

    # ---- bedside and imaging (FHIR only) ----
    weight0 = sc.weight + rng.uniform(-3, 3)
    per_day = sc.weight_per_day
    if arms["conflict"] == "decoy":
        per_day = -weight0 * 0.07 / los  # real change over days, not a conflict
    if sc.bmi:
        weight0 = sc.weight + rng.uniform(-0.6, 0.6)
    weights = []
    for n in range(los):
        t = admit + minutes(30) if n == 0 else day(n, 7)
        weights.append(add_obs("WEIGHT", t, round(weight0 + per_day * n, 1), "vital"))
        better = min(n / 2, 1)
        add_obs("SPO2", t, round(sc.spo2 + (97 - sc.spo2) * better), "vital")
        add_obs("TEMP", t, round(sc.temp + (36.8 - sc.temp) * better, 1), "vital")
        add_obs("HR", t, round(rng.uniform(96, 112) - 24 * better), "vital")
        add_obs("SBP", t, round(rng.uniform(112, 142)), "vital")
        add_obs("DBP", t, round(rng.uniform(62, 84)), "vital")
    if arms["conflict"] == "decoy":
        decoys.append({"type": "gradual_weight_change", "subtype": "weight", "obs": [weights[0], weights[-1]]})
    if sc.bmi:
        add_obs("BMI", admit + minutes(35), round(sc.bmi * weight0 / sc.weight, 1), "vital")
    for key, (days, v) in sc.prior.items():
        add_obs(key, (admit - dt.timedelta(days=days)).replace(hour=9, minute=0), v,
                "lab" if key in LABS else "vital", prior=True)
    for code, m in sc.procs:
        procs.append({"id": make_id(adm, "proc", code), "code": code, "t": admit + minutes(m)})
    if sc.ef:
        echo = next(p for p in procs if p["code"] == "B246ZZZ")
        add_obs("EF", echo["t"] + minutes(40), sc.ef + rng.randint(-3, 3), "imaging")
    if sc.radiology:
        add_obs("RADIOLOGY", admit + minutes(200), sc.radiology, "imaging")

    # ---- conflicts ----
    if conflict == "weight":
        shift = rng.choice([-1, 1]) * rng.uniform(0.24, 0.36)
        a = weights[1]
        b = add_obs("WEIGHT", day(1, 15), round(a["value"] * (1 + shift), 1), "vital")
        gaps.append({"type": "conflicting_values", "subtype": "weight", "obs": [a, b],
                     "summary": f"Weight recorded as {a['value']} kg and {b['value']} kg on the same day"})
    elif conflict:
        by = {d["code"]: d for d in dxs}
        if conflict == "diabetes_type":
            pair = [d for d in dxs if d["code"][:3] in ("E10", "E11")]
            item = {"dx": pair, "summary": "Type 1 and type 2 diabetes are both listed"}
        elif conflict == "ef":
            pair = [by["I50.33"]]
            ef = next(o for o in obs if o["key"] == "EF")
            item = {"dx": pair, "obs": [ef],
                    "summary": f"Diastolic heart failure listed, but ejection fraction is {ef['value']}%"}
        else:
            pair = [by["S72.002A"]]
            item = {"dx": pair, "obs": [o for o in obs if o["key"] == "RADIOLOGY"],
                    "procs": [p for p in procs if p["code"] == "0SRR0JZ"],
                    "summary": "Left hip fracture listed, but imaging and surgery are on the right"}
        for d in pair:
            d["disputed"] = True
        gaps.append({"type": "conflicting_values", "subtype": conflict, **item})
    if spec:
        ev = []
        for name in spec.evidence:
            if name.startswith("PRIOR_"):
                ev += [o for o in obs if o["key"] == name[6:] and o.get("prior")]
            elif name not in PROCS:
                ev += [o for o in obs if o["key"] == name and not o.get("prior")][:1]
        gaps.append({"type": "missing_specificity", "subtype": spec.vague, "obs": ev,
                     "dx": [d for d in dxs if d["code"] == spec.vague],
                     "procs": [p for p in procs if p["code"] in spec.evidence],
                     "supported_code": spec.specific, "summary": f"Chart does not state the {spec.note}"})

    # ---- medicines ----
    started = [k for k, _, _ in sc.meds]
    for key, m, stop in sc.meds:
        add_med(key, admit + minutes(m), day(stop, 18) if stop else None)
    started_classes = {MEDS[k][3]: MEDS[k][2] for k in started}
    home = dict(shell["home_meds"])
    statins = [k for k in home if MEDS[k][3] == "statin"]
    for extra in statins[1:]:
        home.pop(extra)
    for key in sc.stop_home:
        home.setdefault(key, (admit - dt.timedelta(days=400)).date().isoformat())
    for key, since in sorted(home.items()):
        if key in started:
            continue  # already taking it: the inpatient order would only repeat it
        cls, reason = MEDS[key][3], sc.stop_home.get(key)
        if not reason and cls in sc.stop_classes:
            reason = {"gi_bleed": "Bleeding ulcer", "aki_ckd": "Acute kidney injury",
                      "stroke": "Replaced by anticoagulant", "hip_fracture": "Held for surgery"}[sc.key]
        if not reason and cls in started_classes:
            reason = f"Replaced by {started_classes[cls]}"
        start = dt.datetime.fromisoformat(since).replace(hour=9, tzinfo=admit.tzinfo)
        add_med(key, start, admit + minutes(180) if reason else None, home=True, reason=reason)

    units = [{"unit": u, "t": admit + minutes(m), "bed": f"{rng.randint(1, 40):02d}"} for u, m in sc.units]
    chart = {
        "id": adm, "scenario": sc.key, "title": sc.title, "reason": sc.reason,
        "patient_id": make_id(adm, "patient"), "encounter_id": make_id(adm, "encounter"),
        "mrn": str(rng.randint(10**7, 10**8 - 1)), "visit": f"V{rng.randint(10**6, 10**7 - 1)}",
        "shell": shell, "admit": admit, "discharge": discharge, "draws": draws, "units": units,
        "disposition": DISPOSITIONS[sc.disposition], "progress_as_of": day(2, 8), "key_labs": sc.key_labs,
        "obs": obs, "dx": dxs, "meds": meds, "procs": procs, "gaps": gaps, "decoys": decoys,
    }
    mark_key_labs(chart)
    plant_mismatches(chart, arms["mismatches"], arms["corrected"], rng)
    return chart


def mark_key_labs(chart: dict) -> None:
    """Decide which lab results each note type is expected to mention."""
    as_of = chart["progress_as_of"]
    for o in chart["obs"]:
        o["required_in"] = []
    for key in {o["key"] for o in chart["obs"] if o["kind"] == "lab"}:
        lab = LABS[key]
        rows = sorted((o for o in chart["obs"] if o["key"] == key and not o.get("prior")), key=lambda o: o["t"])
        if not rows:
            continue
        if key in chart["key_labs"] and any(lab.abnormal(o["value"]) for o in (rows[0], rows[-1])):
            for o in {rows[0]["id"]: rows[0], rows[-1]["id"]: rows[-1]}.values():
                o["required_in"].append("discharge_summary")
        for o in rows:
            if o.get("highlight") and "discharge_summary" not in o["required_in"]:
                o["required_in"].append("discharge_summary")
        recent = [o for o in rows if as_of - dt.timedelta(hours=36) <= o["t"] <= as_of]
        if recent and lab.abnormal(recent[-1]["value"]) and (
                key in chart["key_labs"] or lab.needs_action(recent[-1]["value"])):
            recent[-1]["required_in"].append("progress_note")
    for o in chart["obs"]:
        if o["kind"] == "micro":
            o["required_in"] = ["discharge_summary", "progress_note"]
        elif o["key"] == "EF":
            o["required_in"] = ["discharge_summary"] + ["progress_note"] * (o["t"] <= as_of)


def plant_mismatches(chart: dict, kinds: list[str], corrected: bool, rng: random.Random) -> None:
    """Make HL7 and FHIR disagree. Only touches results no note or gap depends on, so scores for the
    drafting and gap phases are not affected."""
    used = {o["id"] for g in chart["gaps"] + chart["decoys"] for o in g.get("obs", [])}
    free = [o for o in chart["obs"] if o["key"] in CORE and not o.get("prior") and not o["required_in"]
            and o["id"] not in used and not LABS[o["key"]].abnormal(o["value"])]
    rng.shuffle(free)
    chart["mismatches"], chart["hl7"], chart["fhir"] = [], {}, {}
    for kind in kinds:
        item = {"kind": kind}
        if kind.startswith("lab_"):
            o = free.pop()
            item["obs"] = o
            if kind == "lab_value_differs":
                o["fhir_value"] = rounded(o["value"] + DELTA[o["key"]], LABS[o["key"]].decimals)
                item |= {"hl7": o["value"], "fhir": o["fhir_value"]}
            elif kind == "lab_missing_in_fhir":
                o["skip_fhir"] = True
                item |= {"hl7": o["value"], "fhir": None}
            else:
                o["skip_hl7"] = True
                item |= {"hl7": None, "fhir": o["value"]}
        elif kind == "discharge_time_differs":
            other = chart["discharge"] + minutes(rng.randrange(120, 420, 15))
            chart["fhir"]["discharge"] = other
            item |= {"hl7": chart["discharge"].isoformat(), "fhir": other.isoformat()}
        elif kind == "birth_date_differs":
            born = dt.date.fromisoformat(chart["shell"]["birth_date"])
            other = born.replace(year=born.year - 1, day=min(born.day, 28)).isoformat()
            chart["hl7"]["birth_date"] = other
            item |= {"hl7": other, "fhir": born.isoformat()}
        elif kind == "unit_differs":
            real = chart["units"][-1]["unit"]
            other = "8 North Medicine"
            chart["fhir"]["last_unit"] = other
            item |= {"hl7": real, "fhir": other}
        chart["mismatches"].append(item)
    if corrected:  # lab sends a wrong value, then a correction. FHIR holds the corrected value: no mismatch
        o = free.pop()
        o["first_sent"] = rounded(o["value"] + DELTA[o["key"]], LABS[o["key"]].decimals)
        chart["decoys"].append({"type": "corrected_lab_result", "subtype": o["key"], "obs": [o]})


def display(key: str) -> tuple[str, str, str]:
    """LOINC code, name, unit for any observation key."""
    if key in LABS:
        return LABS[key].loinc, LABS[key].name, LABS[key].unit
    if key in VITALS:
        return VITALS[key][:3]
    if key in CULTURES:
        return (*CULTURES[key], "")
    return EF[:3] if key == "EF" else (*RADIOLOGY, "")


__all__ = ["build", "display", "make_id", "DX"]
