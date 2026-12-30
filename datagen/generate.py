"""Build the 80 sample admissions. Same seed, same bytes.

data/generated/<split>/<admission>/fhir.json, hl7/*.hl7, truth.json
data/manifest.json holds the split, a hash of every admission, and the planted counts."""

import hashlib
import json
import random
import shutil
from collections import Counter
from pathlib import Path

from .build import build
from .fhir import bundle
from .hl7 import messages
from .scenarios import SCENARIOS
from .truth import truth

SEED = 20261230
ROOT = Path("data")
MISMATCH_KINDS = ["lab_value_differs", "lab_missing_in_fhir", "lab_missing_in_hl7", "discharge_time_differs",
                  "birth_date_differs", "unit_differs"]


def spread(rng: random.Random, n: int, **shares: float) -> list[str]:
    """n labels in fixed proportions, shuffled, so both splits get the same mix."""
    out = [k for k, share in shares.items() for _ in range(round(n * share))][:n]
    out += [list(shares)[-1]] * (n - len(out))
    rng.shuffle(out)
    return out


def plan() -> list[dict]:
    rng = random.Random(SEED)
    shells = json.loads((ROOT / "source/shells.json").read_text())["shells"]
    rng.shuffle(shells)
    shared = [s for s in SCENARIOS if not s.heldout_only]
    unseen = [s for s in SCENARIOS if s.heldout_only]
    groups = [("dev", shared, 5), ("heldout", shared, 3), ("heldout", unseen, 4)]
    rows = []
    for split, scenarios, each in groups:
        n = len(scenarios) * each
        spec = spread(rng, n, planted=0.5, none=0.5)
        lab = spread(rng, n, planted=0.5, decoy=0.25, none=0.25)
        conflict = spread(rng, n, planted=0.4, decoy=0.3, none=0.3)
        has = spread(rng, n, one=0.4, two=0.1, zero=0.5)
        corrected = spread(rng, n, yes=0.25, no=0.75)
        kinds = [k for _ in range(n) for k in rng.sample(MISMATCH_KINDS, len(MISMATCH_KINDS))]
        for i in range(n):
            take = {"zero": 0, "one": 1, "two": 2}[has[i]]
            chosen: list[str] = []
            while len(chosen) < take:
                k = kinds.pop()
                if k not in chosen:
                    chosen.append(k)
            rows.append({"split": split, "scenario": scenarios[i // each], "arms": {
                "specificity": spec[i], "lab": lab[i], "conflict": conflict[i], "mismatches": chosen,
                "corrected": corrected[i] == "yes"}})
    rng.shuffle(rows)
    for i, (row, shell) in enumerate(zip(rows, shells, strict=True), 1):
        row |= {"id": f"ADM-{i:03d}", "shell": shell}
    return rows


def dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def render() -> dict[str, dict]:
    """Everything in memory: {admission: {split, scenario, files: {name: text}, truth}}."""
    out = {}
    for row in plan():
        chart = build(row["id"], row["shell"], row["scenario"], row["arms"], SEED)
        msgs, src = messages(chart)
        key = truth(chart, src)
        files = {"fhir.json": dump(bundle(chart)), "truth.json": dump(key)}
        for i, m in enumerate(msgs, 1):
            files[f"hl7/{i:02d}_{m['kind']}_{m['event']}.hl7"] = m["text"]
        out[row["id"]] = {"split": row["split"], "scenario": row["scenario"].key,
                          "unseen": row["scenario"].heldout_only, "files": files, "truth": key}
    return out


def manifest(data: dict) -> dict:
    counts = {}
    for name, keep in (("dev", lambda a: a["split"] == "dev"), ("heldout", lambda a: a["split"] == "heldout"),
                       ("heldout_unseen_scenarios", lambda a: a["unseen"])):
        rows = [a for a in data.values() if keep(a)]
        t = [a["truth"] for a in rows]
        counts[name] = {
            "admissions": len(rows),
            "hl7_messages": sum(1 for a in rows for f in a["files"] if f.startswith("hl7/")),
            "facts": sum(len(x["facts"]) for x in t),
            "required_in_discharge_summary": sum("discharge_summary" in f["required_in"]
                                                 for x in t for f in x["facts"]),
            "required_in_progress_note": sum("progress_note" in f["required_in"] for x in t for f in x["facts"]),
            "gaps": dict(sorted(Counter(g["type"] for x in t for g in x["gaps"]).items())),
            "admissions_without_gaps": sum(not x["gaps"] for x in t),
            "decoys": dict(sorted(Counter(g["type"] for x in t for g in x["decoys"]).items())),
            "mismatches": dict(sorted(Counter(m["kind"] for x in t for m in x["mismatches"]).items())),
        }
    rows = {}
    for adm, a in data.items():
        h = hashlib.sha256()
        for name in sorted(a["files"]):
            h.update(name.encode() + b"\0" + a["files"][name].encode() + b"\0")
        rows[adm] = {"split": a["split"], "sha256": h.hexdigest()}
    return {"seed": SEED, "counts": counts, "admissions": rows}


def main() -> None:
    data = render()
    out = ROOT / "generated"
    if out.exists():
        shutil.rmtree(out)
    for adm, a in data.items():
        for name, text in a["files"].items():
            p = out / a["split"] / adm / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode())
    m = manifest(data)
    (ROOT / "manifest.json").write_text(dump(m))
    print(json.dumps(m["counts"], indent=1))


if __name__ == "__main__":
    main()
