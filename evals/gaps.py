"""PR D scoring: documentation gaps found, false flags, and whether every query is non-leading.

  python -m evals.gaps dev        any time
  python -m evals.gaps heldout    once"""

import json
import sys

from bedside.fhir import Bundle, read_stay
from bedside.gaps import LIMITS, Chart, find_gaps, past_limit
from bedside.hl7 import build_stay, parse
from bedside.query_check import chart_text, problems
from tests import leading

from .common import load, rate, result_path, save

TYPES = ["missing_specificity", "unaddressed_abnormal_lab", "conflicting_values"]


def naive(c: Chart) -> list[tuple[str, set[str]]]:
    """Baseline: every unspecified code and every result past a limit."""
    out = [("missing_specificity", set(c.refs(d.source))) for d in c.current if "unspecified" in d.name.lower()]
    return out + [("unaddressed_abnormal_lab", set(c.refs(r.source)))
                  for limit in LIMITS for r in c.numbers(limit.code) if past_limit(limit, r)]


def match(flags: list[tuple[str, set[str]]], planted: list[dict]) -> list[int | None]:
    left, out = list(range(len(planted))), []
    for kind, refs in flags:
        hit = next((i for i in left if planted[i]["type"] == kind
                    and refs & {r for side in planted[i]["evidence"].values() for r in side}), None)
        if hit is not None:
            left.remove(hit)
        out.append(hit)
    return out


def score(split: str) -> dict:
    shared = {json.loads(f["truth.json"])["scenario"] for f in load("dev").values()}
    rows, errors = [], []
    for adm, files in load(split).items():
        bundle = json.loads(files["fhir.json"])
        enc = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Encounter")
        f = read_stay(Bundle(bundle), enc["subject"]["reference"].split("/")[1], enc["id"])
        h = build_stay([parse(files[n]) for n in sorted(files) if n.startswith("hl7/")])
        found, chart = find_gaps(f, h), chart_text(f, h)
        key = json.loads(files["truth.json"])
        planted, flags = key["gaps"], [(g.type, set(g.sources)) for g in found]
        hits, base_flags = match(flags, planted), naive(Chart(f, h))
        base = match(base_flags, planted)
        decoys = [d for d in key["decoys"] if d["type"] != "corrected_lab_result"]
        kind = {"addressed_abnormal_lab": "unaddressed_abnormal_lab", "gradual_weight_change": "conflicting_values"}
        flagged = [any(hit is None and t == kind[d["type"]] and refs & {r for s in d["evidence"].values() for r in s}
                       for (t, refs), hit in zip(flags, hits, strict=True)) for d in decoys]
        bad = [(g.check, p) for g in found if (p := problems(g, chart))]
        rows.append({
            "unseen": key["scenario"] not in shared,
            "recall": (sum(x is not None for x in hits), len(planted)),
            "by_type": {t: (sum(x is not None and planted[x]["type"] == t for x in hits),
                            sum(p["type"] == t for p in planted)) for t in TYPES},
            "false": (hits.count(None), len(found)), "decoys": (sum(flagged), len(decoys)),
            "clean": (int(not found), 1) if not planted else (0, 0),
            "queries": (len(found) - len(bad), len(found)),
            "base_recall": (sum(x is not None for x in base), len(planted)),
            "base_false": (base.count(None), len(base_flags))})
        errors += [[adm, "missed", p["type"], p["subtype"]] for i, p in enumerate(planted) if i not in hits]
        errors += [[adm, "false flag", g.check] for g, x in zip(found, hits, strict=True) if x is None]
        errors += [[adm, "query", *b] for b in bad]

    def block(rs):
        def r(k):
            return rate([x[k] for x in rs])
        return {"admissions": len(rs), "gap_recall": r("recall"),
                "recall_by_type": {t: rate([x["by_type"][t] for x in rs]) for t in TYPES},
                "false_flag_rate": r("false"), "decoys_flagged": r("decoys"), "clean_admissions_unflagged": r("clean"),
                "queries_non_leading": r("queries"),
                "baseline": {"gap_recall": r("base_recall"), "false_flag_rate": r("base_false")}}
    out = {"split": split, "method": "fixed rules, no model", "all": block(rows)}
    if split == "heldout":
        out["shared_scenarios"] = block([r for r in rows if not r["unseen"]])
        out["unseen_scenarios"] = block([r for r in rows if r["unseen"]])
    caught = [n for n in leading.NAMES if leading.caught(n)]
    out["bad_queries_rejected"] = {"value": round(len(caught) / len(leading.NAMES), 4), "hits": len(caught),
                                   "of": len(leading.NAMES)}
    a = out["all"]
    out["targets_met"] = {
        "gap_recall >= 0.90": a["gap_recall"]["value"] >= 0.9,
        "false_flag_rate <= 0.10": a["false_flag_rate"]["value"] <= 0.1,
        "queries_non_leading = 1.00": a["queries_non_leading"]["value"] == 1,
        "bad_queries_rejected = 1.00": len(caught) == len(leading.NAMES)}
    out["errors"] = errors
    return out


def main() -> None:
    split = sys.argv[1] if len(sys.argv) > 1 else "dev"
    if split not in ("dev", "heldout"):
        sys.exit(__doc__)
    path = result_path("gaps", split)
    result = score(split)
    save(path, result)
    if split == "dev" and not all(result["targets_met"].values()):
        sys.exit("a dev target is not met")


if __name__ == "__main__":
    main()
