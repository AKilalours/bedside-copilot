"""Rewrite the dev admissions the way a second, made-up hospital might send them. Test equipment: a real hospital
would send its own messages.

  python -m datagen.dialect        writes data/generated/hospital-b

Same patients and facts, different layout: local lab codes with no LOINC, other unit spellings, ward codes instead of
names, the visit number in PID-18, the bed in another component, the record number under another type, the discharge
time in a Z segment, local disposition codes, and Central time with no offset."""

import datetime as dt
import re
import shutil
from zoneinfo import ZoneInfo

from .generate import ROOT

SOURCE, OUT = ROOT / "generated/dev", ROOT / "generated/hospital-b"
CENTRAL = ZoneInfo("America/Chicago")
WARDS = {"ED": "EMR", "4 East Medicine": "M4E", "5 West Telemetry": "T5W", "2 North ICU": "IC2",
         "3 South Stepdown": "SD3", "6 East Orthopedics": "OR6", "7 West Neurology": "NE7", "8 North Medicine": "M8N"}
LEAVING = {"01": "HOM", "06": "HHC", "03": "SNF1", "62": "RHB", "20": "EXP", "50": "HSP", "51": "HSP", "02": "TRF",
           "07": "AMA", "63": "LTC", "65": "PSY"}
UNITS = {"K/uL": "thou/cumm", "mL/min/1.73m2": "mL/min/1.73", "mEq/L": "mEq/L"}


def central(t: str) -> dt.datetime:
    return dt.datetime.strptime(t, "%Y%m%d%H%M%S%z").astimezone(CENTRAL)


def ward(value: str) -> str:
    if not value:
        return ""
    name, _, bed, _ = value.split("^")
    return f"{WARDS[name]}^{bed}^^HOSP_B"


def local_test(value: str) -> str:
    """2951-2^Sodium^LN^NA^SODIUM^L -> NA01^SODIUM, SERUM OR PLASMA^99LAB"""
    parts = value.split("^")
    short = parts[3] if len(parts) > 3 else {"600-7": "BLCX", "6463-4": "SPCX", "630-4": "URCX"}[parts[0]]
    return f"{short}01^{parts[1].upper()}^99LAB"


def message(text: str) -> str:
    visit, leaving, out = "", "", []
    for line in text.rstrip("\r").split("\r"):
        f = line.split("|")
        if f[0] == "MSH":
            f[3] = f[5] = "HOSP_B"
        elif f[0] == "PID":
            mrn = f[3].split("^")[0]
            f[3] = f"E{mrn}^^^HOSP_B^EPI~{mrn}^^^HOSP_B^PI"
        elif f[0] == "PV1":
            f += [""] * (46 - len(f))
            f[3], f[6] = ward(f[3]), ward(f[6])
            visit, f[19] = f[19], ""
            f[36] = LEAVING.get(f[36], f[36])
            leaving, f[45] = f[45], ""
        elif f[0] == "OBX":
            f[3], f[6] = local_test(f[3]), UNITS.get(f[6], f[6])
        out.append(f)
    for f in out:
        if f[0] == "PID":
            f += [""] * (19 - len(f))
            f[18] = visit
    if leaving:
        at = next(i for i, f in enumerate(out) if f[0] == "PV1")
        out.insert(at + 1, ["ZDS", "1", leaving])
    text = "\r".join("|".join(f).rstrip("|") if f[0] != "MSH" else "|".join(f) for f in out) + "\r"
    return re.sub(r"\d{14}[+-]\d{4}", lambda m: central(m[0]).strftime("%Y%m%d%H%M%S"), text)


def fhir(text: str) -> str:
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d",
                  lambda m: dt.datetime.fromisoformat(m[0]).astimezone(CENTRAL).isoformat(), text)


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    folders = sorted(p for p in SOURCE.iterdir() if p.is_dir())
    for folder in folders:
        to = OUT / folder.name
        (to / "hl7").mkdir(parents=True)
        (to / "fhir.json").write_text(fhir((folder / "fhir.json").read_text()))
        for p in sorted((folder / "hl7").glob("*.hl7")):
            (to / "hl7" / p.name).write_bytes(message(p.read_bytes().decode()).encode())
    print(f"{len(folders)} admissions written to {OUT}")


if __name__ == "__main__":
    main()
