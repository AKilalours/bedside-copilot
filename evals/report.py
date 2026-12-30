"""Fill the results table in README.md from results/*.json. `--check` fails if the table is out of date."""

import json
import sys
from pathlib import Path

README = Path("README.md")
START, END = "<!-- results:start -->", "<!-- results:end -->"


def cell(r: dict) -> str:
    if r["value"] is None:
        return "none planted"
    ci = f", 95% CI {r['ci95'][0]:.2f} to {r['ci95'][1]:.2f}" if "ci95" in r else ""
    return f"{r['value']:.3f} ({r['hits']}/{r['of']}{ci})"


def table() -> str:
    rows = ["| Check | Target | Result | Met | Script |", "|---|---|---|---|---|"]
    path = Path("results/integration_heldout.json")
    if not path.exists():
        return "Not scored yet."
    d = json.loads(path.read_text())
    a, run = d["all"], "`evals/integration.py`"
    for name, target, r, key in (
            ("Held-out HL7 messages read with every field correct", "1.00", a["messages_parsed"],
             "messages_parsed = 1.00"),
            ("Broken messages handled without a crash or silent loss (written with the parser, not held-out)",
             "1.00", d["malformed_messages"], "malformed_messages = 1.00"),
            ("Held-out HL7/FHIR mismatches found", "≥ 0.95", a["mismatch_recall"], "mismatch_recall >= 0.95"),
            ("Reported held-out mismatches that were planted", "≥ 0.95", a["mismatch_precision"],
             "mismatch_precision >= 0.95")):
        rows.append(f"| {name} | {target} | {cell(r)} | {'Yes' if d['targets_met'][key] else '**No**'} | {run} |")
    return "\n".join([*rows, "", f"The held-out set (40 admissions) was scored once, at commit `{d['commit'][:7]}`."])


def main() -> None:
    text = README.read_text()
    a, b = text.index(START) + len(START), text.index(END)
    new = f"{text[:a]}\n{table()}\n{text[b:]}"
    if "--check" in sys.argv:
        sys.exit("README results are out of date: run `make report`." if new != text else 0)
    README.write_text(new)


if __name__ == "__main__":
    main()
