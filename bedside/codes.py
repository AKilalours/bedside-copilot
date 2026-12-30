"""Spelling differences between systems that mean the same thing."""

UNITS = {  # local spelling (lower case) -> UCUM
    "meq/l": "mmol/L",  # equal for sodium, potassium and chloride only: see to_ucum
    "k/ul": "10*3/uL", "10^3/ul": "10*3/uL", "x10e3/ul": "10*3/uL", "10*3/ul": "10*3/uL",
    "miu/l": "m[IU]/L", "uiu/ml": "u[IU]/mL", "mmhg": "mm[Hg]", "ph": "[pH]",
    "ml/min/1.73m2": "mL/min/{1.73_m2}", "ml/min/{1.73_m2}": "mL/min/{1.73_m2}",
    "mg/dl": "mg/dL", "g/dl": "g/dL", "mmol/l": "mmol/L", "pg/ml": "pg/mL", "ng/l": "ng/L", "u/l": "U/L",
    "umol/l": "umol/L", "%": "%",
}
SINGLE_CHARGE = {"2951-2", "2823-3", "2075-0"}  # sodium, potassium, chloride: 1 mEq = 1 mmol


def to_ucum(unit: str, loinc: str) -> str:
    key = unit.strip().lower()
    if key == "meq/l" and loinc not in SINGLE_CHARGE:
        return unit  # calcium or magnesium in mEq/L is a different number: never relabel it
    return UNITS.get(key, unit)


SEX = {"M": "male", "F": "female", "O": "other", "A": "other", "U": "unknown", "": "unknown"}
# HL7 v2 table 0112 -> FHIR discharge disposition
DISPOSITION = {"01": "home", "1": "home", "02": "other-hcf", "03": "snf", "3": "snf", "06": "home", "6": "home",
               "07": "aadvice", "7": "aadvice", "20": "exp", "50": "hosp", "51": "hosp", "62": "rehab",
               "63": "long", "65": "psy"}
