"""PR B scoring: parser accuracy, malformed messages, and mismatches between HL7 and FHIR.

  python -m evals.integration dev        any time
  python -m evals.integration heldout    once"""

import json
import sys
from datetime import datetime

from bedside.fhir import Bundle, read_stay
from bedside.hl7 import build_stay, parse
from bedside.reconcile import reconcile
from datagen.build import build
from datagen.catalog import CULTURES, DX, LABS
from datagen.generate import SEED, plan
from datagen.hl7 import messages
from tests import malformed

from .common import load, rate, result_path, save


def expected(chart: dict) -> list[dict]:
    """What each message says, taken from the generator's own records rather than from the message text."""
    msgs, src = messages(chart)
    where = {ref: key for key, refs in src.items() for ref in refs}
    items = {x["id"]: x for x in chart["obs"] + chart["dx"]}
    first = [o for o in chart["obs"] if "first_sent" in o]
    sh, units, out = chart["shell"], chart["units"], []
    for m in msgs:
        mine = {ref.split("/")[1]: items[k] for ref, k in where.items() if ref.startswith(m["id"] + "/") and k in items}
        rows = {seg: ("C" if "first_sent" in o and len(mine) == 1 else "F", o) for seg, o in mine.items()
                if seg.startswith("OBX")}
        results = [(ref, o["key"], o["value"], o["t"], "corrected" if s == "C" else "final")
                   for ref, (s, o) in rows.items()]
        at = m["t"]
        if m["event"] == "R01":
            at = min(o["t"] for o in mine.values()) if mine else first[0]["t"]
            for o in first:  # the uncorrected value went out with the other results of the same draw
                if o["t"] == at and not any(s == "C" for s, _ in rows.values()):
                    used = {ref for ref, *_ in results}
                    n = next(i for i in range(1, 99) if f"OBX-{i}" not in used)
                    results.append((f"OBX-{n}", o["key"], o["first_sent"], o["t"], "final"))
        here = [u for u in units if u["t"] <= at][-1]
        i = units.index(here)
        e = {"control_id": m["id"], "event": m["event"], "time": m["t"], "mrn": chart["mrn"],
             "family": sh["family"].upper(), "given": sh["given"].upper(), "sex": sh["gender"],
             "birth_date": chart["hl7"].get("birth_date", sh["birth_date"]), "visit": chart["visit"],
             "attending": sh["attending"], "admit": chart["admit"], "unit": here["unit"], "bed": here["bed"],
             "from_unit": units[i - 1]["unit"] if m["event"] == "A02" else None,
             "discharge": chart["discharge"] if m["event"] == "A03" else None,
             "disposition": chart["disposition"][1] if m["event"] == "A03" else "",
             "results": sorted(result(*r) for r in results), "diagnoses": []}
        if m["event"] == "A01":
            e["diagnoses"] = [("DG1-1", chart["reason"], DX[chart["reason"]][0], chart["admit"], False)]
        elif m["event"] == "A03":
            e["diagnoses"] = [(seg, d["code"], DX[d["code"]][0], d["t"], d["principal"]) for seg, d in mine.items()]
        out.append(e)
    return out


def result(ref, key, value, t: datetime, status) -> tuple:
    if key in CULTURES:
        return (ref, *CULTURES[key], value, "", t, status, None, None, "A")
    lab = LABS[key]
    flag = "L" if lab.low is not None and value < lab.low else "H" if lab.high is not None and value > lab.high else ""
    return (ref, lab.loinc, lab.name, float(value), lab.unit, t, status, lab.low, lab.high, flag)


def parsed(raw: bytes) -> dict:
    m = parse(raw)
    seg = lambda x: x.source.split("/")[1]  # noqa: E731
    p = m.patient
    return {"control_id": m.control_id, "event": m.event, "time": m.time, "mrn": p.mrn, "family": p.family,
            "given": p.given, "sex": p.sex, "birth_date": p.birth_date, "visit": m.visit, "attending": m.attending,
            "admit": m.admit, "unit": m.here.unit, "bed": m.here.bed, "from_unit": m.before and m.before.unit,
            "discharge": m.discharge, "disposition": m.disposition,
            "results": sorted((seg(r), r.code, r.name, r.value, r.unit, r.time, r.status, r.low, r.high, r.flag)
                              for r in m.results),
            "diagnoses": [(seg(d), d.code, d.name, d.time, d.principal) for d in m.diagnoses]}


def minute(text: str | None) -> int | None:
    return int(datetime.fromisoformat(text).timestamp() // 60) if text else None


def score(split: str) -> dict:
    data = load(split)
    rows = {r["id"]: r for r in plan()}
    per, wrong = {}, []
    for adm, files in data.items():
        row = rows[adm]
        chart = build(adm, row["shell"], row["scenario"], row["arms"], SEED)
        names = sorted(n for n in files if n.startswith("hl7/"))
        want, good = expected(chart), 0
        for name, w in zip(names, want, strict=True):
            got = parsed(files[name])
            diff = [k for k in w if w[k] != got[k]]
            good += not diff
            if diff:
                wrong.append([adm, name, diff])
        bundle = json.loads(files["fhir.json"])
        enc = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Encounter")
        found = [(m.kind, m.code, m.time and int(m.time.timestamp() // 60) if m.code else None) for m in reconcile(
            build_stay([parse(files[n]) for n in names]),
            read_stay(Bundle(bundle), enc["subject"]["reference"].split("/")[1], enc["id"]))]
        left = [(m["kind"], m.get("code"), minute(m.get("time")))
                for m in json.loads(files["truth.json"])["mismatches"]]
        planted, hits = len(left), 0
        for f in found:
            if f in left:
                left.remove(f)
                hits += 1
        wrong += [[adm, "missed mismatch", x] for x in left]
        per[adm] = {"unseen": row["scenario"].heldout_only, "messages": (good, len(names)),
                    "recall": (hits, planted), "precision": (hits, len(found))}

    def block(rows):
        return {"admissions": len(rows), "messages_parsed": rate([r["messages"] for r in rows]),
                "mismatch_recall": rate([r["recall"] for r in rows]),
                "mismatch_precision": rate([r["precision"] for r in rows])}
    out = {"split": split, "all": block(list(per.values()))}
    if split == "heldout":
        out["shared_scenarios"] = block([r for r in per.values() if not r["unseen"]])
        out["unseen_scenarios"] = block([r for r in per.values() if r["unseen"]])
    failed = {n: e for n in malformed.NAMES if (e := malformed.check(n))}
    n = len(malformed.NAMES)
    out["malformed_messages"] = {"value": round((n - len(failed)) / n, 4), "hits": n - len(failed), "of": n}
    a = out["all"]
    out["targets_met"] = {
        "messages_parsed = 1.00": a["messages_parsed"]["value"] == 1,
        "malformed_messages = 1.00": not failed,
        "mismatch_recall >= 0.95": a["mismatch_recall"]["value"] >= 0.95,
        "mismatch_precision >= 0.95": a["mismatch_precision"]["value"] >= 0.95}
    out["errors"] = wrong + [[k, v] for k, v in failed.items()]
    return out


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if split not in ("dev", "heldout"):
        sys.exit(__doc__)
    path = result_path("integration", split)
    result = score(split)
    save(path, result)
    if split == "dev" and not all(result["targets_met"].values()):
        sys.exit("a dev target is not met")


if __name__ == "__main__":
    main()
