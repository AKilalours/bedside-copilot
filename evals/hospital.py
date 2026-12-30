"""PR F scoring: what it took to add a hospital. Definitions in docs/eval-plan.md.

  python -m evals.hospital hospitals/<name>.yaml

Counts the code files changed in the commit that added the config and, separately, any changed
after it. Checks every note, compares each stay with the
original one, and times the setup command. Writes results/setup_<name>.json."""

import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bedside.hl7 import build_stay
from bedside.hospital import load
from bedside.setup_hospital import uncovered
from bedside.ui_export import export, read_messages

from .common import RESULTS, git

ORIGINAL = Path("hospitals/hospital-a.yaml")
RUNS = 10
NOT_CODE = ("docs/", "results/", "README.md")


def facts(folder: Path, hospital) -> dict:
    """The stay as read from HL7, without wording that is allowed to differ (local test names)."""
    s = build_stay([m for m, _ in read_messages(folder, hospital)])

    def at(t):
        return t.timestamp() if t else None
    return {"patient": vars(s.patient), "visit": s.visit, "attending": s.attending, "admit": at(s.admit),
            "discharge": at(s.discharge), "disposition": s.disposition,
            "moves": [(m.unit, m.bed, at(m.start), at(m.end), m.source) for m in s.moves],
            "diagnoses": [(d.code, d.name, at(d.time), d.principal, d.source) for d in s.diagnoses],
            "results": [(r.code, r.value, r.unit, at(r.time), r.source, r.low, r.high, r.flag, r.status, r.replaces)
                        for r in s.results]}


def valid(a: dict, hospital) -> bool:
    for kind, note in hospital.notes.items():
        rows, titles = a["notes"][kind], [s.title for s in note.sections]
        if not rows or any(not x["sources"] or not set(x["sources"]) <= a["sources"].keys() for x in rows):
            return False
        if any(x["section"] not in titles for x in rows):
            return False
        order = [titles.index(x["section"]) for x in rows]
        if order != sorted(order):
            return False
    return True


def disagreements(a: dict) -> list:
    """Kind and records involved. The test's name is left out: each lab sends its own."""
    return sorted((d["label"], tuple(d["sources"])) for d in a["differences"])


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = Path(sys.argv[1])
    if git("status", "--porcelain"):
        sys.exit("Commit everything first, so the count of changed files is complete.")
    added = git("log", "--diff-filter=A", "--format=%H", "--", str(path)).split()[-1]

    def code_between(a: str, b: str) -> list[str]:
        files = git("diff", "--name-only", a, b).split("\n")
        return [f for f in files if f and f != str(path) and not f.startswith(NOT_CODE)]
    code, later = code_between(f"{added}~1", added), code_between(added, "HEAD")

    new, old = load(path), load(ORIGINAL)
    folders = sorted(p for p in new.messages.iterdir() if p.is_dir())
    messages, missing = uncovered(folders, new)
    good = same = agree = 0
    for folder in folders:
        a, b = export(folder, new), export(old.messages / folder.name, old)
        good += valid(a, new)
        same += facts(folder, new) == facts(old.messages / folder.name, old)
        agree += disagreements(a) == disagreements(b)

    times = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(RUNS):
            out, start = Path(tmp) / f"{i}.json", time.perf_counter()
            subprocess.run([sys.executable, "-m", "bedside.setup_hospital", str(path), "--out", str(out)], check=True,
                           capture_output=True)
            times.append(time.perf_counter() - start)
            if not valid(json.loads(out.read_text()), new):
                sys.exit("the first note is not valid")
    n = len(folders)
    result = {
        "hospital": new.name, "measured_commit": git("rev-parse", "HEAD"), "config_added_in": added,
        "code_files_changed": code, "code_files_changed_later": later,
        "config_lines": sum(bool(x.strip()) and not x.strip().startswith("#")
                                                        for x in path.read_text().splitlines()),
        "messages_read": messages, "not_covered_by_config": sorted(missing),
        "admissions": n, "valid_notes": good, "stays_read_the_same": same, "same_disagreements": agree,
        "setup_seconds": {"median": round(statistics.median(times), 2), "min": round(min(times), 2),
                          "max": round(max(times), 2), "runs": RUNS, "machine": f"{platform.system()} "
                          f"{platform.machine()}, Python {platform.python_version()}"},
        "targets_met": {"code_files_changed = 0": not code, "stays_read_the_same = all": same == n,
                        "same_disagreements = all": agree == n, "valid_notes = all": good == n and not missing}}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"setup_{new.id}.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
