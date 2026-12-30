"""Run a pinned Synthea release and keep only what we use from it: who the patient is, when they were
admitted, their chronic conditions and their home medicines. Output: data/source/shells.json (committed)."""

import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .catalog import BACKGROUND_DX, HOME_MEDS, MEDS

VERSION = "v4.0.0"
SHA256 = "ed43c20ad40ba5c3bc724503a5af032715fe3c491620b766148e7c2361e6ecc1"
URL = f"https://github.com/synthetichealth/synthea/releases/download/{VERSION}/synthea-with-dependencies.jar"
JAR = Path.home() / ".cache/bedside-copilot" / f"synthea-{VERSION}" / "synthea.jar"
ARGS = ["-s", "20261230", "-cs", "20261230", "-r", "20261201", "-e", "20261201", "-p", "300", "-a", "40-85",
        "--exporter.years_of_history", "5", "--exporter.hospital.fhir.export", "false",
        "--exporter.practitioner.fhir.export", "false"]
STATE = "Massachusetts"
OUT = Path("data/source/shells.json")
WANTED = 80
RXNORM_TO_KEY = {MEDS[k][0]: k for k in HOME_MEDS}
when = dt.datetime.fromisoformat


def clean(name: str) -> str:
    return re.sub(r"\d+", "", name)


def get_jar() -> Path:
    if not JAR.exists():
        JAR.parent.mkdir(parents=True, exist_ok=True)
        part = JAR.with_suffix(".part")
        urllib.request.urlretrieve(URL, part)
        part.rename(JAR)
    if hashlib.sha256(JAR.read_bytes()).hexdigest() != SHA256:
        sys.exit(f"Checksum mismatch for {JAR}. Delete it and run again.")
    return JAR


def read_patient(path: Path) -> dict | None:
    res = [e["resource"] for e in json.loads(path.read_text())["entry"]]
    pat = next(r for r in res if r["resourceType"] == "Patient")
    if "deceasedDateTime" in pat:
        return None
    born = dt.date.fromisoformat(pat["birthDate"])
    stays = [r for r in res if r["resourceType"] == "Encounter" and r["class"]["code"] == "IMP"
             and r["period"]["start"] >= "2021"
             and (when(r["period"]["start"]).date() - born).days >= 40 * 365.25]
    if not stays:
        return None
    stay = max(stays, key=lambda r: r["period"]["start"])
    admit = when(stay["period"]["start"])
    background, meds, dropped = {}, {}, 0
    for r in res:
        if r["resourceType"] == "Condition":
            if when(r["onsetDateTime"]) >= admit:
                continue
            if "abatementDateTime" in r and when(r["abatementDateTime"]) < admit:
                continue
            code = r["code"]["coding"][0]["code"]
            if code in BACKGROUND_DX:
                background[BACKGROUND_DX[code]] = r["onsetDateTime"][:10]
            else:
                dropped += 1
        elif r["resourceType"] == "MedicationRequest" and r["status"] == "active":
            code = r.get("medicationCodeableConcept", {}).get("coding", [{}])[0].get("code")
            if code in RXNORM_TO_KEY and when(r["authoredOn"]) < admit:
                meds[RXNORM_TO_KEY[code]] = r["authoredOn"][:10]
    name, addr = pat["name"][0], pat["address"][0]
    reason = (stay.get("reasonCode") or stay["type"])[0]["coding"][0]["display"]
    return {
        "synthea_patient": pat["id"], "synthea_encounter": stay["id"], "synthea_reason": reason,
        "given": clean(name["given"][0]), "family": clean(name["family"]), "gender": pat["gender"],
        "birth_date": pat["birthDate"], "city": addr["city"], "state": addr["state"],
        "attending": clean(stay["participant"][0]["individual"]["display"]),
        "admit": admit.replace(microsecond=0).isoformat(),
        "background": dict(sorted(background.items())), "home_meds": dict(sorted(meds.items())),
        "background_dropped": dropped,
    }


def main() -> None:
    jar = get_jar()
    tmp = Path(tempfile.mkdtemp(prefix="synthea-"))
    try:
        subprocess.run(["java", "-jar", str(jar), *ARGS, "--exporter.baseDirectory", str(tmp), STATE],
                       cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        with ProcessPoolExecutor() as pool:
            found = [s for s in pool.map(read_patient, sorted((tmp / "fhir").glob("*.json"))) if s]
    finally:
        shutil.rmtree(tmp)
    found.sort(key=lambda s: s["synthea_patient"])
    if len(found) < WANTED:
        sys.exit(f"Only {len(found)} usable patients, need {WANTED}.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = {"synthea": {"version": VERSION, "sha256": SHA256, "args": [*ARGS, STATE]},
           "usable_patients": len(found), "shells": found[:WANTED]}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"{len(found)} usable patients, kept {WANTED}: {OUT}")


if __name__ == "__main__":
    main()
