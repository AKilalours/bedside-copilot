"""Hand-written bad queries. Each breaks one rule and must be rejected for that rule.
Used by the tests and by the PR D scoring script."""

from dataclasses import replace

from bedside.gaps import Evidence, Gap
from bedside.query_check import problems

CHART = {"Condition/1": "Heart failure, unspecified", "Observation/1": "Left ventricular ejection fraction 28 %",
         "Observation/2": "Potassium 2.6 mmol/L", "Condition/2": "Pneumonia, unspecified organism",
         "Condition/3": "Anemia, unspecified", "Observation/3": "Hemoglobin 6.8 g/dL"}
HF = [Evidence("Diagnosis: Heart failure, unspecified", ["Condition/1"]),
      Evidence("Left ventricular ejection fraction: 28%", ["Observation/1"])]
K = [Evidence("Potassium: 2.6 mmol/L", ["Observation/2"])]
PNA = [Evidence("Diagnosis: Pneumonia, unspecified organism", ["Condition/2"])]
ANEMIA = [Evidence("Diagnosis: Anemia, unspecified", ["Condition/3"]),
          Evidence("Hemoglobin: 6.8 g/dL", ["Observation/3"])]
GOOD = Gap("x", "missing_specificity", "", HF, "What type and acuity of heart failure, if known, should be documented?")

# name, rule it breaks, evidence, question, intro
CASES = [
    ("yes or no", 1, HF, "Is this heart failure acute?", None),
    ("does the patient have", 1, HF, "Does the patient have heart failure?", None),
    ("a request, not a question", 1, HF, "Please document the type of heart failure.", None),
    ("two questions", 1, HF, "What type is it? How acute?", None),
    ("two choices", 1, K, "What is the significance of this result, planned follow-up or no treatment?", None),
    ("choices with a slash", 1, HF, "What type/acuity of heart failure should be documented?", None),
    ("names the type", 2, HF, "What acuity of systolic heart failure should be documented?", None),
    ("names a new diagnosis", 2, K, "What treatment is planned for the hypokalemia?", None),
    ("names the organism", 2, PNA, "What treatment was given for the pneumococcal pneumonia?", None),
    ("names the cause", 2, ANEMIA, "What is the cause of the acute blood loss anemia?", None),
    ("names a stage", 2, K, "What stage is the stage three kidney disease?", None),
    ("names the severity", 2, ANEMIA, "How would you document this severe anemia?", None),
    ("answer hidden in the intro", 2, HF, None, "The record shows systolic heart failure:"),
    ("number that is not in the chart", 3, HF, "What type of heart failure is this, given 15 findings?", None),
    ("no evidence", 3, [], "What condition should be documented?", None),
    ("evidence without a source", 3, [Evidence("Potassium: 2.6 mmol/L", [])], None, None),
    ("source that does not exist", 3, [Evidence("Potassium: 2.6 mmol/L", ["Observation/99"])], None, None),
    ("wrong value quoted", 3, [Evidence("Potassium: 6.2 mmol/L", ["Observation/2"])], None, None),
    ("evidence reworded", 3, [Evidence("Critical potassium: 2.6 mmol/L", ["Observation/2"])], None, None),
    ("consistent with", 4, HF, "What condition is this consistent with?", None),
    ("suggests", 4, HF, None, "These findings suggest a type:"),
    ("likely", 4, ANEMIA, "What is the likely cause of the anemia?", None),
    ("asks for agreement", 4, HF, None, "Please agree with this assessment:"),
    ("payment", 5, HF, "What type of heart failure should be documented for payment?", None),
    ("coding", 5, HF, "What detail can you document for coding?", None),
    ("severity score", 5, HF, "What detail would change the severity score?", None),
    ("quality measure", 5, HF, "What should be documented for the quality measure?", None),
]
NAMES = [c[0] for c in CASES]


def found(name: str) -> list[str]:
    _, _, evidence, question, intro = next(c for c in CASES if c[0] == name)
    lab = evidence and "potassium" in evidence[0].text.lower()
    default = "What is the clinical significance of this result?" if lab else GOOD.question
    q = replace(GOOD, evidence=evidence, question=question or default, intro=intro or GOOD.intro)
    return problems(q, CHART)


def caught(name: str) -> bool:
    """Rejected, and for the rule the case was written to break."""
    rule = next(c[1] for c in CASES if c[0] == name)
    return any(p.startswith(f"{rule}:") for p in found(name))
