"""Rules tried on small hand-made charts, including conditions the dev set does not contain."""

from datetime import UTC, datetime, timedelta

import pytest

from bedside.gaps import CHECKS, LIMITS, find_gaps
from bedside.model import Diagnosis, Medication, Procedure, Result, Stay
from bedside.query_check import NEUTRAL, chart_text, problems
from tests import leading

T0 = datetime(2026, 1, 5, 8, tzinfo=UTC)
NAMES = {
    "2951-2": "Sodium",
    "2823-3": "Potassium",
    "17861-6": "Calcium",
    "3016-3": "Thyroid stimulating hormone",
    "30934-4": "B-type natriuretic peptide",
    "10230-1": "Left ventricular ejection fraction",
    "718-7": "Hemoglobin",
    "2160-0": "Creatinine",
    "4548-4": "Hemoglobin A1c",
    "59408-5": "Oxygen saturation",
    "39156-5": "Body mass index",
    "29463-7": "Body weight",
    "98979-8": "eGFR (CKD-EPI 2021)",
    "1975-2": "Total bilirubin",
    "2345-7": "Glucose",
    "600-7": "Blood culture",
    "18782-3": "Radiology report",
    "2019-8": "Arterial pCO2",
    "2744-1": "Arterial pH",
}


def chart(dx=(), labs=(), meds=(), procs=(), prior=()) -> Stay:
    s = Stay("fhir")
    s.diagnoses = [Diagnosis(c, n, T0, f"Condition/{i}", i == 0, False) for i, (c, n) in enumerate(dx)]

    def result(i, code, value, hours, tag):
        text = isinstance(value, str)
        return Result(
            code,
            NAMES[code],
            value if text else float(value),
            "",
            T0 + timedelta(hours=hours),
            f"Observation/{tag}{i}",
            "imaging" if code in ("18782-3", "10230-1") else "laboratory",
            high=1.2 if code == "1975-2" else None,
        )

    s.results = [result(i, *x, "r") for i, x in enumerate(labs)]
    s.prior_results = [result(i, *x, "p") for i, x in enumerate(prior)]
    s.medications = [
        Medication("", n, T0 + timedelta(hours=h), f"MedicationRequest/{i}") for i, (n, h) in enumerate(meds)
    ]
    s.procedures = [Procedure("", n, T0 + timedelta(hours=h), f"Procedure/{i}") for i, (n, h) in enumerate(procs)]
    return s


HF, RIGHT = ("I50.9", "Heart failure, unspecified"), ("18782-3", "Displaced fracture of the right femoral neck.", 1)
HIP = "Fracture of unspecified part of neck of {} femur, initial encounter for closed fracture"
STROKE = ("I63.9", "Cerebral infarction, unspecified")
FLAGGED = [
    ("heart_failure_type", dict(dx=[HF], labs=[("10230-1", 30, 1)])),
    (
        "pneumonia_organism",
        dict(dx=[("J18.9", "Pneumonia, unspecified organism")], labs=[("600-7", "Klebsiella pneumoniae", 1)]),
    ),
    ("sepsis_organism", dict(dx=[("A41.9", "Sepsis, unspecified organism")], labs=[("600-7", "Proteus mirabilis", 1)])),
    (
        "respiratory_failure_type",
        dict(
            dx=[("J96.00", "Acute respiratory failure, unspecified whether with hypoxia or hypercapnia")],
            labs=[("2019-8", 58, 1), ("2744-1", 7.29, 1)],
        ),
    ),
    ("ckd_stage", dict(dx=[("N18.9", "Chronic kidney disease, unspecified")], prior=[("98979-8", 41, -2000)])),
    (
        "kidney_disorder",
        dict(
            dx=[("N28.9", "Disorder of kidney and ureter, unspecified")], labs=[("2160-0", 1.9, 1), ("2160-0", 1.0, 40)]
        ),
    ),
    (
        "diabetes_control",
        dict(dx=[("E11.9", "Type 2 diabetes mellitus without complications")], labs=[("4548-4", 9.8, 1)]),
    ),
    ("anemia_type", dict(dx=[("D64.9", "Anemia, unspecified")], labs=[("718-7", 11.5, 1), ("718-7", 8.9, 20)])),
    (
        "pancreatitis_cause",
        dict(
            dx=[("K85.90", "Acute pancreatitis without necrosis or infection, unspecified")],
            labs=[("18782-3", "Gallstones in the common bile duct.", 1), ("1975-2", 3.1, 1)],
        ),
    ),
    ("stroke_detail", dict(dx=[STROKE], labs=[("18782-3", "Infarct in the right cerebellum.", 1)])),
    (
        "malnutrition_severity",
        dict(
            dx=[("E46", "Unspecified protein-calorie malnutrition")],
            labs=[("39156-5", 16.1, 1), ("29463-7", 45, 1)],
            prior=[("29463-7", 56, -3000)],
        ),
    ),
    ("side_of_body", dict(dx=[("S72.009A", HIP.format("unspecified"))], labs=[RIGHT])),
    ("abnormal_lab", dict(labs=[("2951-2", 124, 50)])),
    ("abnormal_lab", dict(labs=[("17861-6", 12.9, 50)])),
    ("abnormal_lab", dict(labs=[("3016-3", 19, 50)])),
    ("weight_conflict", dict(labs=[("29463-7", 80, 1), ("29463-7", 60, 9), ("29463-7", 80, 24)])),
    (
        "diabetes_type_conflict",
        dict(
            dx=[
                ("E10.9", "Type 1 diabetes mellitus without complications"),
                ("E11.9", "Type 2 diabetes mellitus without complications"),
            ]
        ),
    ),
    (
        "ejection_fraction_conflict",
        dict(dx=[("I50.23", "Acute on chronic systolic (congestive) heart failure")], labs=[("10230-1", 61, 1)]),
    ),
    (
        "side_conflict",
        dict(dx=[("S72.002A", HIP.format("left"))], labs=[RIGHT], procs=[("Right hip hemiarthroplasty", 20)]),
    ),
]


@pytest.mark.parametrize(("check", "parts"), FLAGGED, ids=lambda x: x if isinstance(x, str) else "")
def test_flagged_once_with_a_non_leading_query(check, parts):
    s = chart(**parts)
    gaps = find_gaps(s)
    assert [g.check for g in gaps] == [check]
    assert problems(gaps[0], chart_text(s)) == []
    assert find_gaps(s, off=frozenset([check])) == []


def test_every_check_is_covered():
    assert {c for c, _ in FLAGGED} == set(CHECKS)


@pytest.mark.parametrize(
    "parts",
    [
        dict(dx=[HF]),
        dict(dx=[HF, ("I50.23", "Acute on chronic systolic (congestive) heart failure")], labs=[("10230-1", 30, 1)]),
        dict(dx=[("J18.9", "Pneumonia, unspecified organism")], labs=[("600-7", "No growth at 5 days", 1)]),
        dict(dx=[("D64.9", "Anemia, unspecified")], labs=[("718-7", 10.4, 1), ("718-7", 10.1, 20)]),
        dict(dx=[("E11.9", "Type 2 diabetes mellitus without complications")], labs=[("2345-7", 180, 1)]),
        dict(labs=[("2823-3", 2.6, 1), ("2823-3", 3.8, 20)]),
        dict(labs=[("2823-3", 2.6, 1)], meds=[("potassium chloride 20 MEQ Extended Release Oral Tablet", 3)]),
        dict(labs=[("2823-3", 2.6, 1)], dx=[("E87.6", "Hypokalemia")]),
        dict(labs=[("2823-3", 3.0, 1), ("2951-2", 130, 1)]),
        dict(labs=[("29463-7", 90, 1), ("29463-7", 84, 25), ("29463-7", 78, 49)]),
        dict(dx=[("I50.33", "Acute on chronic diastolic (congestive) heart failure")], labs=[("10230-1", 58, 1)]),
        dict(dx=[("S72.001A", HIP.format("right"))], labs=[RIGHT], procs=[("Right hip hemiarthroplasty", 20)]),
    ],
    ids=[
        "no evidence",
        "specific code present",
        "culture negative",
        "stable anemia",
        "mild glucose",
        "repeated",
        "treated",
        "diagnosed",
        "at the limit",
        "slow weight loss",
        "type fits",
        "sides agree",
    ],
)
def test_not_flagged(parts):
    assert find_gaps(chart(**parts)) == []


def test_treatment_has_to_be_the_right_drug_at_the_right_time():
    for med in (
        ("losartan potassium 50 MG Oral Tablet", 2),
        ("potassium chloride 20 MEQ", 40),
        ("potassium chloride", -5),
    ):
        assert len(find_gaps(chart(labs=[("2823-3", 2.6, 1)], meds=[med]))) == 1


def test_a_result_only_one_system_holds_is_still_checked():
    fhir, hl7 = chart(), chart(labs=[("2823-3", 2.6, 1)])
    hl7.results[0].source = "M1/OBX-1"
    assert find_gaps(fhir, hl7)[0].sources == ["M1/OBX-1"]


@pytest.mark.parametrize("name", leading.NAMES)
def test_bad_queries_are_rejected_for_the_right_reason(name):
    assert leading.caught(name), leading.found(name)


def test_the_good_query_passes_and_bad_ones_cover_every_rule():
    assert problems(leading.GOOD, leading.CHART) == []
    assert {c[1] for c in leading.CASES} == {1, 2, 3, 4, 5} and len(leading.CASES) >= 20


def test_neutral_words_hold_no_clinical_answer():
    answers = "left right acute chronic systolic diastolic severe moderate mild hypoxia hypokalemia bacterial sepsis"
    assert not NEUTRAL & set(answers.split())


def test_limits_cover_each_lab_once():
    assert len({x.code for x in LIMITS}) == len(LIMITS) == 17
