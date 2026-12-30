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


def line(name: str, target: str, r: dict, met: bool | None, script: str) -> str:
    mark = "" if met is None else "Yes" if met else "**No**"
    return f"| {name} | {target} | {cell(r)} | {mark} | `evals/{script}.py` |"


def integration(d: dict) -> list[str]:
    a, t, run = d["all"], d["targets_met"], "integration"
    return [
        line("Held-out HL7 messages read with every field correct", "1.00", a["messages_parsed"],
             t["messages_parsed = 1.00"], run),
        line("Broken messages handled without a crash or silent loss (written with the parser, not held-out)", "1.00",
             d["malformed_messages"], t["malformed_messages = 1.00"], run),
        line("Held-out HL7/FHIR mismatches found", "≥ 0.95", a["mismatch_recall"], t["mismatch_recall >= 0.95"], run),
        line("Reported held-out mismatches that were planted", "≥ 0.95", a["mismatch_precision"],
             t["mismatch_precision >= 0.95"], run)]


def gaps(d: dict) -> list[str]:
    a, t, run = d["all"], d["targets_met"], "gaps"
    return [
        line("Held-out documentation gaps found", "≥ 0.90", a["gap_recall"], t["gap_recall >= 0.90"], run),
        line("Held-out flags that were false", "≤ 0.10", a["false_flag_rate"], t["false_flag_rate <= 0.10"], run),
        line("Held-out queries that pass the non-leading check", "1.00", a["queries_non_leading"],
             t["queries_non_leading = 1.00"], run),
        line("Bad queries the check rejects (written with the check, not held-out)", "1.00", d["bad_queries_rejected"],
             t["bad_queries_rejected = 1.00"], run),
        line("Baseline: held-out gaps found by flagging every unspecified code and out-of-limit result", "",
             a["baseline"]["gap_recall"], None, run),
        line("Baseline: held-out flags that were false", "", a["baseline"]["false_flag_rate"], None, run)]


def setups() -> list[str]:
    """One block per hospital that was added by config. Not held-out: the messages are rewritten dev admissions."""
    out = []
    for path in sorted(Path("results").glob("setup_*.json")):
        d, run = json.loads(path.read_text()), "`evals/hospital.py`"
        n, t, met = d["admissions"], d["setup_seconds"], d["targets_met"]

        def row(name, target, value, key=None, met=met, run=run):
            mark = "" if key is None else "Yes" if met[key] else "**No**"
            return f"| {name} | {target} | {value} | {mark} | {run} |"
        out += ["", f"**Adding {d['hospital']} by config** (dev admissions rewritten in its layout, not held-out):", "",
                "| Check | Target | Result | Met | Script |", "|---|---|---|---|---|",
                row("Code files changed to add it", "0", len(d["code_files_changed"]), "code_files_changed = 0"),
                row("Code files changed afterwards", "", len(d["code_files_changed_later"])),
                row("Stays read the same as from the original messages", "all",
                    f"{d['stays_read_the_same']} of {n}", "stays_read_the_same = all"),
                row("Same HL7/FHIR disagreements found", "all", f"{d['same_disagreements']} of {n}",
                    "same_disagreements = all"),
                row("Admissions with two valid notes", "all", f"{d['valid_notes']} of {n}", "valid_notes = all"),
                row(f"Setup command, start to first valid note (median of {t['runs']} runs)", "none set",
                    f"{t['median']:.1f} s ({t['min']:.1f} to {t['max']:.1f})")]
        out += ["", f"The time is for the script only, on one laptop. Working out a hospital's layout and writing its "
                f"{d['config_lines']} lines of config is the larger job and was not timed."]
        if later := d["code_files_changed_later"]:
            out += ["", f"Changed afterwards: {', '.join(f'`{f}`' for f in later)}. See the change log in "
                    "[docs/eval-plan.md](docs/eval-plan.md)."]
    return out


def table() -> str:
    rows, commits = [], []
    for phase, fill in (("integration", integration), ("gaps", gaps)):
        path = Path(f"results/{phase}_heldout.json")
        if path.exists():
            d = json.loads(path.read_text())
            rows += fill(d)
            commits.append(f"{phase} at `{d['commit'][:7]}`")
    head = ["| Check | Target | Result | Met | Script |", "|---|---|---|---|---|"]
    return "\n".join([*head, *rows, "", "The held-out set (40 admissions) was scored once per phase: "
                      f"{', '.join(commits)}.", "",
                      "An interval of 1.00 to 1.00 or 0.00 to 0.00 only means there were no errors to resample. It "
                      "does not mean the true rate is certain.", *setups()])


def main() -> None:
    text = README.read_text()
    a, b = text.index(START) + len(START), text.index(END)
    new = f"{text[:a]}\n{table()}\n{text[b:]}"
    if "--check" in sys.argv:
        sys.exit("README results are out of date: run `make report`." if new != text else 0)
    README.write_text(new)


if __name__ == "__main__":
    main()
