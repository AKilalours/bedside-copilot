"""Check every code in catalog.py against its official source. Sends only the codes themselves.

ICD-10-CM and ICD-10-PCS: CMS fiscal year 2027 files. LOINC and RxNorm: National Library of Medicine."""

import io
import json
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .catalog import CULTURES, DX, EF, LABS, MEDS, PROCS, RADIOLOGY, VITALS
from .hl7 import PANELS

CMS = "https://www.cms.gov/files/zip/"
OUT = Path("results/code_check.json")


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def cms(name: str, member: str) -> dict:
    z = zipfile.ZipFile(io.BytesIO(get(CMS + name)))
    path = next(n for n in z.namelist() if n.endswith(member))
    return dict(line.split(None, 1) for line in z.read(path).decode("utf-8-sig").splitlines() if line.strip())


def loinc(code: str) -> str | None:
    q = urllib.parse.urlencode({"terms": code, "df": "LOINC_NUM,LONG_COMMON_NAME"})
    rows = json.loads(get(f"https://clinicaltables.nlm.nih.gov/api/loinc_items/v3/search?{q}"))[3]
    return next((name for c, name in rows if c == code), None)


def rxnorm(code: str) -> str | None:
    data = json.loads(get(f"https://rxnav.nlm.nih.gov/REST/rxcui/{code}/properties.json"))
    return (data or {}).get("properties", {}).get("name")


def words(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def main() -> None:
    cm = cms("2027-code-descriptions-tabular-order.zip", "icd10cm_codes_2027.txt")
    pcs = cms("2027-icd-10-pcs-codes-file.zip", "icd10pcs_codes_2027.txt")
    bad = []
    for code, (title, _) in DX.items():
        if words(cm.get(code.replace(".", ""), "")) != words(title):
            bad.append(["ICD-10-CM", code, title, cm.get(code.replace(".", ""))])
    for code, (title, *_) in PROCS.items():
        if words(pcs.get(code, "")) != words(title):
            bad.append(["ICD-10-PCS", code, title, pcs.get(code)])
    lo = {v.loinc: v.name for v in LABS.values()} | {v[0]: v[1] for v in VITALS.values()}
    lo |= dict(CULTURES.values()) | {EF[0]: EF[1], RADIOLOGY[0]: RADIOLOGY[1]}
    lo |= {c: n for c, n in PANELS.values() if c[0].isdigit()}
    with ThreadPoolExecutor(6) as pool:
        names = dict(zip(lo, pool.map(loinc, lo), strict=True))
        drugs = dict(zip([m[0] for m in MEDS.values()], pool.map(rxnorm, [m[0] for m in MEDS.values()]),
                         strict=True))
    bad += [["LOINC", c, lo[c], None] for c, n in names.items() if not n]
    bad += [["RxNorm", m[0], m[1], drugs[m[0]]] for m in MEDS.values()
            if words(drugs[m[0]] or "") != words(m[1])]
    result = {"checked": {"ICD-10-CM": len(DX), "ICD-10-PCS": len(PROCS), "LOINC": len(lo), "RxNorm": len(MEDS)},
              "title_must_match": ["ICD-10-CM", "ICD-10-PCS", "RxNorm"],
              "loinc_official_names": {c: [lo[c], n] for c, n in sorted(names.items())}, "problems": bad}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({"checked": result["checked"], "problems": bad}, indent=1))
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
