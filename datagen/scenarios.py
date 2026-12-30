"""Twelve scripted hospital courses. Eight are used in both splits; four appear only in the held-out split,
so the held-out score also covers clinical situations never seen during development."""

from dataclasses import dataclass, field

T2 = ("E11.9",)


@dataclass(frozen=True)
class SpecGap:
    specific: str  # code the complete chart carries
    vague: str  # code the gapped chart carries instead
    evidence: tuple[str, ...]  # observation keys or procedure codes that support the specific code
    note: str


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    reason: str  # ICD-10-CM reason for admission
    dx: tuple[str, ...]  # first is principal
    core: dict  # daily lab: (first value, last value)
    special: dict  # other lab: {draw index: value}, -1 is the last draw
    key_labs: tuple[str, ...]  # labs a discharge summary should mention
    meds: tuple[tuple[str, int, int | None], ...]  # key, start minute, day stopped (None: continued)
    procs: tuple[tuple[str, int], ...]  # code, minutes after admission
    units: tuple[tuple[str, int], ...]  # unit, minutes after admission
    los: tuple[int, int]
    spec_gaps: tuple[SpecGap, ...]
    lab_gaps: tuple[str, ...]
    conflicts: tuple[str, ...]
    stop_home: dict = field(default_factory=dict)  # home med key -> reason stopped (added if absent)
    stop_classes: tuple[str, ...] = ()  # home med classes held if the patient takes one
    exclude_bg: tuple[str, ...] = ()
    micro: dict = field(default_factory=dict)
    radiology: str | None = None
    ef: int | None = None
    spo2: int = 97
    temp: float = 36.8
    weight: float = 82.0
    weight_per_day: float = -0.2
    bmi: float | None = None
    prior: dict = field(default_factory=dict)  # result from months before admission: key -> (days, value)
    disposition: str = "home"
    heldout_only: bool = False


ED, MED, TELE, ICU, STEP, ORTHO, NEURO = (
    "ED", "4 East Medicine", "5 West Telemetry", "2 North ICU", "3 South Stepdown", "6 East Orthopedics",
    "7 West Neurology")

SCENARIOS = [
    Scenario(
        "heart_failure", "Acute on chronic heart failure", "R06.02", ("I50.23",),
        core={"CREAT": (1.3, 1.1), "BUN": (28, 21)},
        special={"BNP": {0: 1840, -1: 620}, "TROP": {0: 14}},
        key_labs=("BNP", "CREAT"),
        meds=(("furosemide_iv", 90, 3), ("carvedilol", 1500, None), ("spironolactone", 1560, None)),
        procs=(("BW03ZZZ", 45), ("B246ZZZ", 1200)),
        units=((ED, 0), (TELE, 320)), los=(4, 7),
        spec_gaps=(SpecGap("I50.23", "I50.9", ("EF", "BNP"), "type and acuity of heart failure"),),
        lab_gaps=("K", "MG"), conflicts=("ef", "weight"),
        stop_home={"ibuprofen": "Fluid retention with heart failure"},
        exclude_bg=T2, ef=27, spo2=91, weight=94, weight_per_day=-1.1),
    Scenario(
        "pneumonia", "Pneumonia with respiratory failure", "R06.02", ("J13", "J96.01"),
        core={"WBC": (17.2, 8.6)}, special={"LACT": {0: 1.7}},
        key_labs=("WBC",),
        meds=(("ceftriaxone", 100, 4), ("azithromycin", 105, 3)),
        procs=(("BW03ZZZ", 40),),
        units=((ED, 0), (STEP, 280), (MED, 2300)), los=(5, 7),
        spec_gaps=(SpecGap("J13", "J18.9", ("SPUTUM_CX",), "organism causing the pneumonia"),
                   SpecGap("J96.01", "J96.00", ("SPO2",), "type of respiratory failure")),
        lab_gaps=("GLU", "PLT", "K"), conflicts=("weight",), exclude_bg=T2,
        micro={"SPUTUM_CX": "Streptococcus pneumoniae"}, spo2=84, temp=38.9,
        radiology="Right lower lobe airspace opacity."),
    Scenario(
        "sepsis_uti", "Sepsis from urinary tract infection", "R50.9", ("A41.51", "N39.0", "R65.20", "N17.9"),
        core={"WBC": (22.4, 9.2), "CREAT": (2.6, 1.1), "BUN": (44, 18)},
        special={"LACT": {0: 4.6, 1: 1.6}},
        key_labs=("WBC", "LACT", "CREAT"),
        meds=(("sodium_chloride", 30, 2), ("ceftriaxone", 55, None)),
        procs=(("BT43ZZZ", 700),),
        units=((ED, 0), (ICU, 240), (MED, 2700)), los=(5, 8),
        spec_gaps=(SpecGap("A41.51", "A41.9", ("BLOOD_CX", "URINE_CX"), "organism causing the sepsis"),),
        lab_gaps=("PLT", "MG", "K"), conflicts=("weight",),
        micro={"BLOOD_CX": "Escherichia coli", "URINE_CX": "Escherichia coli"}, temp=39.2, spo2=94,
        stop_home={"lisinopril": "Acute kidney injury"}, disposition="home_health"),
    Scenario(
        "aki_ckd", "Acute kidney injury on chronic kidney disease", "R06.02", ("N17.9", "N18.32", "E86.0"),
        core={"CREAT": (4.1, 1.9), "BUN": (68, 34), "K": (5.6, 4.6)},
        special={"EGFR": {0: 15, -1: 36}},
        key_labs=("CREAT", "K", "EGFR"),
        meds=(("sodium_chloride", 80, 3),),
        procs=(("BT43ZZZ", 600),),
        units=((ED, 0), (MED, 350)), los=(4, 7),
        spec_gaps=(SpecGap("N18.32", "N18.9", ("PRIOR_EGFR", "EGFR"), "stage of chronic kidney disease"),),
        lab_gaps=("GLU", "MG"), conflicts=("weight",), exclude_bg=T2,
        stop_home={"lisinopril": "Acute kidney injury", "ibuprofen": "Acute kidney injury"},
        stop_classes=("thiazide",), prior={"EGFR": (150, 38)}),
    Scenario(
        "nstemi", "Heart attack (NSTEMI) with diabetes", "R07.9", ("I21.4", "E11.65"),
        core={"GLU": (286, 164)},
        special={"TROP": {0: 2380, 1: 1460}, "A1C": {0: 10.1}},
        key_labs=("TROP", "A1C", "GLU"),
        meds=(("aspirin", 25, None), ("heparin", 60, 2), ("clopidogrel", 1300, None),
              ("atorvastatin", 400, None), ("insulin_glargine", 600, None)),
        procs=(("027034Z", 1260), ("B246ZZZ", 1700)),
        units=((ED, 0), (TELE, 200)), los=(3, 5),
        spec_gaps=(SpecGap("E11.65", "E11.9", ("A1C", "GLU"), "whether diabetes is complicated"),),
        lab_gaps=("K", "MG"), conflicts=("diabetes_type", "weight"), exclude_bg=T2, ef=52),
    Scenario(
        "copd", "COPD exacerbation", "R06.02", ("J44.1", "J96.22"),
        core={"WBC": (12.8, 10.1)}, special={"PCO2": {0: 71, 1: 49}, "PH": {0: 7.28, 1: 7.37}},
        key_labs=("PCO2", "PH"),
        meds=(("prednisone", 80, None), ("duoneb", 20, None), ("azithromycin", 120, 3)),
        procs=(("BW03ZZZ", 40), ("5A09457", 70)),
        units=((ED, 0), (STEP, 260), (MED, 2500)), los=(4, 6),
        spec_gaps=(SpecGap("J96.22", "J96.20", ("PCO2", "PH"), "type of respiratory failure"),),
        lab_gaps=("GLU", "K", "MG"), conflicts=("weight",), exclude_bg=T2, spo2=88, weight=68),
    Scenario(
        "gi_bleed", "Bleeding stomach ulcer", "K92.1", ("K25.4", "D62"),
        core={"HGB": (6.7, 9.4), "BUN": (39, 16)}, special={},
        key_labs=("HGB",),
        meds=(("pantoprazole_iv", 50, None),),
        procs=(("30233N1", 180), ("0DJ08ZZ", 900)),
        units=((ED, 0), (ICU, 300), (MED, 2200)), los=(3, 6),
        spec_gaps=(SpecGap("D62", "D64.9", ("HGB", "30233N1"), "type and cause of anemia"),),
        lab_gaps=("K", "PLT"), conflicts=("weight",),
        stop_home={"naproxen": "Bleeding ulcer"}, stop_classes=("aspirin", "antiplatelet")),
    Scenario(
        "dka", "Diabetic ketoacidosis", "R73.09", ("E10.10", "N17.9", "E86.0"),
        core={"GLU": (512, 158), "CREAT": (2.3, 0.9), "K": (5.3, 4.0), "BUN": (36, 13)},
        special={"A1C": {0: 11.6}, "PH": {0: 7.12, 1: 7.36}},
        key_labs=("GLU", "PH", "A1C", "CREAT"),
        meds=(("sodium_chloride", 20, 2), ("insulin_regular", 45, 2), ("insulin_glargine", 1500, None)),
        procs=(("BW03ZZZ", 90),),
        units=((ED, 0), (ICU, 180), (MED, 2400)), los=(3, 5),
        spec_gaps=(SpecGap("N17.9", "N28.9", ("CREAT",), "the kidney problem behind the creatinine change"),),
        lab_gaps=("K", "MG"), conflicts=("diabetes_type", "weight"), exclude_bg=T2, weight=71),
    # ---- held-out only ----
    Scenario(
        "pancreatitis", "Gallstone pancreatitis", "R10.13", ("K85.10",),
        core={"WBC": (14.6, 8.8)}, special={"LIPASE": {0: 1240, 2: 210}, "BILI": {0: 3.4, 2: 1.1}},
        key_labs=("LIPASE", "BILI"),
        meds=(("sodium_chloride", 40, 2), ("acetaminophen", 120, None)),
        procs=(("BF43ZZZ", 150), ("0FT44ZZ", 3000)),
        units=((ED, 0), (MED, 330)), los=(4, 6),
        spec_gaps=(SpecGap("K85.10", "K85.90", ("RADIOLOGY", "BILI"), "cause of the pancreatitis"),),
        lab_gaps=("CA", "TSH", "K"), conflicts=("weight",), heldout_only=True,
        radiology="Multiple gallstones. Common bile duct dilated to 9 mm with a distal stone."),
    Scenario(
        "stroke", "Ischemic stroke with atrial fibrillation", "R47.01", ("I63.412", "I48.0"),
        core={}, special={"A1C": {0: 5.4}, "TROP": {0: 11}},
        key_labs=("GLU",),
        meds=(("atorvastatin", 500, None), ("apixaban", 2900, None)),
        procs=(("B020ZZZ", 15), ("B030ZZZ", 640), ("B246ZZZ", 1500)),
        units=((ED, 0), (NEURO, 210)), los=(4, 7),
        spec_gaps=(SpecGap("I63.412", "I63.9", ("RADIOLOGY",), "cause and location of the stroke"),),
        lab_gaps=("TSH", "NA"), conflicts=("weight",), exclude_bg=T2, ef=58, heldout_only=True,
        stop_classes=("antiplatelet", "aspirin"), disposition="rehab",
        radiology="Acute infarct in the left middle cerebral artery territory. "
                  "Abrupt cutoff of the proximal vessel, consistent with embolus."),
    Scenario(
        "hip_fracture", "Hip fracture", "M25.551", ("S72.001A",),
        core={"HGB": (12.4, 9.1)}, special={"ALB": {0: 3.2}},
        key_labs=("HGB",),
        meds=(("enoxaparin", 1900, None), ("oxycodone", 60, None), ("acetaminophen", 65, None)),
        procs=(("0SRR0JZ", 1300),),
        units=((ED, 0), (ORTHO, 300)), los=(4, 7),
        spec_gaps=(SpecGap("S72.001A", "S72.009A", ("RADIOLOGY", "0SRR0JZ"), "side of the fracture"),),
        lab_gaps=("CA", "NA"), conflicts=("laterality", "weight"), weight=63, heldout_only=True,
        stop_classes=("antiplatelet",), disposition="snf",
        radiology="Displaced fracture of the right femoral neck."),
    Scenario(
        "cirrhosis", "Cirrhosis with confusion", "R41.82", ("K76.82", "K70.31", "E43"),
        core={"PLT": (104, 110), "HGB": (11.2, 10.9)},
        special={"AMMONIA": {0: 142, 2: 58}, "BILI": {0: 3.1}, "ALB": {0: 2.3}},
        key_labs=("AMMONIA", "BILI", "ALB"),
        meds=(("lactulose", 60, None), ("rifaximin", 200, None)),
        procs=(("0W9G3ZZ", 420),),
        units=((ED, 0), (STEP, 260), (MED, 2600)), los=(4, 7),
        spec_gaps=(SpecGap("E43", "E46", ("BMI", "PRIOR_WEIGHT"), "severity of malnutrition"),),
        lab_gaps=("NA", "TSH", "K"), conflicts=("weight",), weight=46.5, bmi=15.8, heldout_only=True,
        prior={"WEIGHT": (170, 58.2)}, disposition="home_health"),
]

# Abnormal labs planted beyond the action threshold: value range, the way a chart shows it was handled.
LAB_GAPS = {
    "K": {"range": (2.5, 2.9), "dx": "E87.6", "med": "potassium_chloride", "repeat": 3.9},
    "MG": {"range": (0.8, 1.1), "dx": "E83.42", "med": "magnesium_sulfate", "repeat": 1.9},
    "NA": {"range": (122, 128), "dx": "E87.1", "med": None, "repeat": 137},
    "GLU": {"range": (322, 410), "dx": "R73.9", "med": "insulin_regular", "repeat": 138},
    "PLT": {"range": (48, 74), "dx": "D69.6", "med": None, "repeat": 96},
    "CA": {"range": (12.4, 13.6), "dx": "E83.52", "med": "sodium_chloride", "repeat": 9.9},
    "TSH": {"range": (14.0, 28.0), "dx": "E03.9", "med": "levothyroxine", "repeat": None},
}

DISPOSITIONS = {  # HL7 table 0112 code, FHIR code, display
    "home": ("01", "home", "Discharged home"),
    "home_health": ("06", "home", "Discharged home with home health care"),
    "snf": ("03", "snf", "Discharged to skilled nursing facility"),
    "rehab": ("62", "rehab", "Discharged to inpatient rehabilitation"),
}
