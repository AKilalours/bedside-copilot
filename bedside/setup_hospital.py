"""Check a hospital's config against its sample messages, then write the first note.

  python -m bedside.setup_hospital hospitals/<name>.yaml [--out FILE]

Lists every code in the messages that the config does not cover, and stops before writing a note if there is one."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from .codes import UNITS
from .hl7 import Hl7Error, Reader
from .hospital import ConfigError, Hospital, load, loinc_ok
from .ui_export import export, read_messages

EXPECTED = "no time zone, hospital time zone assumed"  # the config states the time zone


def uncovered(folders: list[Path], hospital: Hospital) -> tuple[int, Counter]:
    """Number of messages read, and each thing the config or the parser could not place, with how often."""
    n, out = 0, Counter()
    for folder in folders:
        try:
            read = read_messages(folder, hospital)
        except Hl7Error as e:
            out[f"message rejected: {e}"] += 1
            continue
        for m, raw in read:
            n += 1
            for r in m.results:
                if not loinc_ok(r.code):
                    out[f"hl7, lab_codes: no LOINC code for {r.code} ({r.name})"] += 1
                if r.unit and r.unit not in UNITS.values():
                    out[f"hl7, lab_units: unknown unit {r.unit}"] += 1
            names = hospital.layout.unit_names
            if names and m.here and m.here.unit not in names.values():
                out[f"hl7, unit_names: no name for {m.here.unit}"] += 1
            if m.event == "A03" and not m.disposition:
                code = Reader(raw, hospital.layout).find("disposition") or "(empty)"
                out[f"hl7, dispositions: no entry for {code}"] += 1
            covered = ("no LOINC code", "not in the config", "unknown discharge disposition", EXPECTED)
            for w in m.warnings:
                if not any(c in w for c in covered):
                    out[re.sub(r"^line \d+:? ?", "", w)] += 1
    return n, out


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m bedside.setup_hospital", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config", type=Path)
    ap.add_argument("--out", type=Path, help="write the first admission's notes here as JSON")
    a = ap.parse_args()
    try:
        hospital = load(a.config)
    except ConfigError as e:
        sys.exit(str(e))
    folders = sorted(p for p in hospital.messages.glob("*") if p.is_dir())
    if not folders:
        sys.exit(f"No admissions in {hospital.messages}.")
    n, missing = uncovered(folders, hospital)
    print(f"{hospital.name}: {n} messages from {len(folders)} admissions read.")
    if missing:
        sys.exit("\n".join([f"{len(missing)} thing(s) the config does not cover:",
                            *(f"  - {what} ({k} times)" for what, k in missing.most_common())]))
    first = export(folders[0], hospital)
    if a.out:
        a.out.write_text(json.dumps(first, ensure_ascii=False))
    for kind, note in hospital.notes.items():
        gone = ", ".join(note.left_out(kind)) or "nothing"
        print(f"{note.title}: {len(first['notes'][kind])} sentences for {first['id']}. Left out by the config: {gone}.")
    print(f"Checks turned off: {', '.join(sorted(hospital.checks_off)) or 'none'}.")


if __name__ == "__main__":
    main()
