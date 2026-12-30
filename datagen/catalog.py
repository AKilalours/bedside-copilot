"""Medical codes used by the generator. `make codes` checks each one against its official source."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lab:
    loinc: str
    name: str
    unit: str
    low: float | None  # reference range
    high: float | None
    act_low: float | None = None  # action thresholds: beyond these, a result needs a response
    act_high: float | None = None
    decimals: int = 1
    panel: str = "CHEM"
    hl7_unit: str | None = None  # how the lab system spells the unit, when it differs from FHIR

    def abnormal(self, v: float) -> bool:
        return (self.low is not None and v < self.low) or (self.high is not None and v > self.high)

    def needs_action(self, v: float) -> bool:
        return (self.act_low is not None and v < self.act_low) or (
            self.act_high is not None and v > self.act_high
        )


LABS = {
    "NA": Lab("2951-2", "Sodium", "mmol/L", 136, 145, 130, 150, 0, "BMP", "mEq/L"),
    "K": Lab("2823-3", "Potassium", "mmol/L", 3.5, 5.1, 3.0, 5.9, 1, "BMP", "mEq/L"),
    "CREAT": Lab("2160-0", "Creatinine", "mg/dL", 0.6, 1.2, None, 2.0, 1, "BMP"),
    "BUN": Lab("3094-0", "Urea nitrogen", "mg/dL", 7, 20, None, None, 0, "BMP"),
    "GLU": Lab("2345-7", "Glucose", "mg/dL", 70, 140, 55, 300, 0, "BMP"),
    "HGB": Lab("718-7", "Hemoglobin", "g/dL", 12.0, 17.0, 8.0, None, 1, "CBC"),
    "WBC": Lab("6690-2", "White blood cell count", "10*3/uL", 4.0, 11.0, None, 18.0, 1, "CBC", "K/uL"),
    "PLT": Lab("777-3", "Platelet count", "10*3/uL", 150, 400, 80, None, 0, "CBC", "K/uL"),
    "LACT": Lab("2524-7", "Lactate", "mmol/L", 0.5, 2.0, None, 4.0, 1),
    "TROP": Lab("89579-7", "Troponin I, high sensitivity", "ng/L", 0, 20, None, 100, 0),
    "BNP": Lab("30934-4", "B-type natriuretic peptide", "pg/mL", 0, 100, None, 500, 0),
    "A1C": Lab("4548-4", "Hemoglobin A1c", "%", 4.0, 5.6, None, 9.0, 1),
    "MG": Lab("19123-9", "Magnesium", "mg/dL", 1.7, 2.4, 1.2, None, 1),
    "CA": Lab("17861-6", "Calcium", "mg/dL", 8.6, 10.2, None, 12.0, 1),
    "TSH": Lab("3016-3", "Thyroid stimulating hormone", "m[IU]/L", 0.4, 4.0, None, 10.0, 1, "CHEM", "mIU/L"),
    "LIPASE": Lab("3040-3", "Lipase", "U/L", 0, 60, None, 180, 0),
    "ALB": Lab("1751-7", "Albumin", "g/dL", 3.5, 5.0, None, None, 1),
    "BILI": Lab("1975-2", "Total bilirubin", "mg/dL", 0.1, 1.2, None, None, 1),
    "AMMONIA": Lab("16362-6", "Ammonia", "umol/L", 11, 51, None, 100, 0),
    "PCO2": Lab("2019-8", "Arterial pCO2", "mm[Hg]", 35, 45, None, 60, 0, "ABG", "mmHg"),
    "PH": Lab("2744-1", "Arterial pH", "[pH]", 7.35, 7.45, None, None, 2, "ABG", "pH"),
    "EGFR": Lab("98979-8", "eGFR (CKD-EPI 2021)", "mL/min/{1.73_m2}", 60, None, None, None, 0, "CHEM",
                "mL/min/1.73m2"),
}
CORE = ["NA", "K", "CREAT", "BUN", "GLU", "HGB", "WBC", "PLT"]  # drawn every day

# FHIR only: bedside and imaging systems do not send these over the lab interface.
VITALS = {
    "WEIGHT": ("29463-7", "Body weight", "kg", 1),
    "BMI": ("39156-5", "Body mass index", "kg/m2", 1),
    "SPO2": ("59408-5", "Oxygen saturation", "%", 0),
    "HR": ("8867-4", "Heart rate", "/min", 0),
    "SBP": ("8480-6", "Systolic blood pressure", "mm[Hg]", 0),
    "DBP": ("8462-4", "Diastolic blood pressure", "mm[Hg]", 0),
    "TEMP": ("8310-5", "Body temperature", "Cel", 1),
}
EF = ("10230-1", "Left ventricular ejection fraction", "%", 0)
CULTURES = {
    "BLOOD_CX": ("600-7", "Blood culture"),
    "SPUTUM_CX": ("6463-4", "Sputum culture"),
    "URINE_CX": ("630-4", "Urine culture"),
}
RADIOLOGY = ("18782-3", "Radiology report")

# ICD-10-CM code -> (official title, extra wordings a note may use)
DX = {
    "I50.23": ("Acute on chronic systolic (congestive) heart failure",
               ["acute on chronic systolic heart failure", "acute on chronic HFrEF"]),
    "I50.33": ("Acute on chronic diastolic (congestive) heart failure",
               ["acute on chronic diastolic heart failure", "acute on chronic HFpEF"]),
    "I50.9": ("Heart failure, unspecified", ["heart failure"]),
    "J13": ("Pneumonia due to Streptococcus pneumoniae", ["pneumococcal pneumonia"]),
    "J18.9": ("Pneumonia, unspecified organism", ["pneumonia"]),
    "J96.01": ("Acute respiratory failure with hypoxia", ["acute hypoxic respiratory failure"]),
    "J96.00": ("Acute respiratory failure, unspecified whether with hypoxia or hypercapnia",
               ["acute respiratory failure"]),
    "J44.1": ("Chronic obstructive pulmonary disease with (acute) exacerbation",
              ["COPD exacerbation", "COPD with acute exacerbation"]),
    "J96.22": ("Acute and chronic respiratory failure with hypercapnia",
               ["acute on chronic hypercapnic respiratory failure"]),
    "J96.20": ("Acute and chronic respiratory failure, unspecified whether with hypoxia or hypercapnia",
               ["acute on chronic respiratory failure", "acute and chronic respiratory failure"]),
    "A41.51": ("Sepsis due to Escherichia coli [E. coli]", ["E. coli sepsis", "sepsis due to E. coli"]),
    "A41.9": ("Sepsis, unspecified organism", ["sepsis"]),
    "N39.0": ("Urinary tract infection, site not specified", ["urinary tract infection", "UTI"]),
    "R65.20": ("Severe sepsis without septic shock", ["severe sepsis"]),
    "N17.9": ("Acute kidney failure, unspecified", ["acute kidney injury", "AKI", "acute kidney failure"]),
    "N18.32": ("Chronic kidney disease, stage 3b", ["CKD stage 3b", "stage 3b chronic kidney disease"]),
    "N18.9": ("Chronic kidney disease, unspecified", ["chronic kidney disease", "CKD"]),
    "N28.9": ("Disorder of kidney and ureter, unspecified", ["renal insufficiency", "kidney disorder"]),
    "E86.0": ("Dehydration", []),
    "I21.4": ("Non-ST elevation (NSTEMI) myocardial infarction", ["NSTEMI"]),
    "E11.65": ("Type 2 diabetes mellitus with hyperglycemia", ["type 2 diabetes with hyperglycemia"]),
    "E11.9": ("Type 2 diabetes mellitus without complications", ["type 2 diabetes"]),
    "E10.65": ("Type 1 diabetes mellitus with hyperglycemia", ["type 1 diabetes with hyperglycemia"]),
    "E10.10": ("Type 1 diabetes mellitus with ketoacidosis without coma",
               ["diabetic ketoacidosis", "DKA", "type 1 diabetes with ketoacidosis"]),
    "E11.10": ("Type 2 diabetes mellitus with ketoacidosis without coma",
               ["type 2 diabetes with ketoacidosis"]),
    "K25.4": ("Chronic or unspecified gastric ulcer with hemorrhage",
              ["bleeding gastric ulcer", "gastric ulcer with hemorrhage"]),
    "D62": ("Acute posthemorrhagic anemia", ["acute blood loss anemia"]),
    "D64.9": ("Anemia, unspecified", ["anemia"]),
    "K85.10": ("Biliary acute pancreatitis without necrosis or infection",
               ["gallstone pancreatitis", "biliary pancreatitis", "biliary acute pancreatitis"]),
    "K85.90": ("Acute pancreatitis without necrosis or infection, unspecified", ["acute pancreatitis"]),
    "I63.412": ("Cerebral infarction due to embolism of left middle cerebral artery",
                ["embolic left MCA stroke", "left middle cerebral artery embolic stroke"]),
    "I63.9": ("Cerebral infarction, unspecified", ["stroke", "cerebral infarction", "ischemic stroke"]),
    "I48.0": ("Paroxysmal atrial fibrillation", []),
    "S72.001A": ("Fracture of unspecified part of neck of right femur, initial encounter for closed fracture",
                 ["right femoral neck fracture", "fracture of neck of right femur"]),
    "S72.002A": ("Fracture of unspecified part of neck of left femur, initial encounter for closed fracture",
                 ["left femoral neck fracture", "fracture of neck of left femur"]),
    "S72.009A": ("Fracture of unspecified part of neck of unspecified femur, initial encounter for closed "
                 "fracture", ["femoral neck fracture", "fracture of neck of femur"]),
    "K70.31": ("Alcoholic cirrhosis of liver with ascites", ["alcoholic cirrhosis with ascites"]),
    "K76.82": ("Hepatic encephalopathy", []),
    "E43": ("Unspecified severe protein-calorie malnutrition", ["severe protein-calorie malnutrition",
                                                               "severe malnutrition"]),
    "E46": ("Unspecified protein-calorie malnutrition", ["protein-calorie malnutrition", "malnutrition"]),
    # added when an abnormal lab was recognised and documented
    "E87.6": ("Hypokalemia", []),
    "E83.42": ("Hypomagnesemia", []),
    "E87.1": ("Hypo-osmolality and hyponatremia", ["hyponatremia"]),
    "E03.9": ("Hypothyroidism, unspecified", ["hypothyroidism"]),
    "E83.52": ("Hypercalcemia", []),
    "D69.6": ("Thrombocytopenia, unspecified", ["thrombocytopenia"]),
    "R73.9": ("Hyperglycemia, unspecified", ["hyperglycemia"]),
    # reasons for admission
    "R06.02": ("Shortness of breath", []),
    "R50.9": ("Fever, unspecified", ["fever"]),
    "R07.9": ("Chest pain, unspecified", ["chest pain"]),
    "K92.1": ("Melena", []),
    "R73.09": ("Other abnormal glucose", ["abnormal glucose"]),
    "R10.13": ("Epigastric pain", []),
    "R47.01": ("Aphasia", []),
    "M25.551": ("Pain in right hip", ["right hip pain"]),
    "R41.82": ("Altered mental status, unspecified", ["altered mental status"]),
    # background conditions
    "I10": ("Essential (primary) hypertension", ["hypertension", "essential hypertension"]),
    "I11.0": ("Hypertensive heart disease with heart failure", ["hypertensive heart disease"]),
    "I12.9": ("Hypertensive chronic kidney disease with stage 1 through stage 4 chronic kidney disease, or "
              "unspecified chronic kidney disease", ["hypertensive chronic kidney disease"]),
    "E78.5": ("Hyperlipidemia, unspecified", ["hyperlipidemia"]),
    "E78.1": ("Pure hyperglyceridemia", ["hypertriglyceridemia"]),
    "I25.9": ("Chronic ischemic heart disease, unspecified", ["chronic ischemic heart disease"]),
    "M81.0": ("Age-related osteoporosis without current pathological fracture", ["osteoporosis"]),
    "G40.909": ("Epilepsy, unspecified, not intractable, without status epilepticus", ["epilepsy"]),
    "G47.9": ("Sleep disorder, unspecified", ["sleep disorder"]),
}

# Synthea SNOMED condition -> ICD-10-CM. Anything not listed is dropped (see docs/data.md).
BACKGROUND_DX = {
    "59621000": "I10", "55822004": "E78.5", "302870006": "E78.1", "414545008": "I25.9",
    "64859006": "M81.0", "128613002": "G40.909", "39898005": "G47.9", "44054006": "E11.9",
}

# RxNorm code, official name, plain name, class
MEDS = {
    "furosemide_iv": ("1719290", "2 ML furosemide 10 MG/ML Injection", "furosemide", "loop"),
    "carvedilol": ("200031", "carvedilol 6.25 MG Oral Tablet", "carvedilol", "beta_blocker"),
    "spironolactone": ("313096", "spironolactone 25 MG Oral Tablet", "spironolactone", "mra"),
    "ceftriaxone": ("1665021", "ceftriaxone 1000 MG Injection", "ceftriaxone", "antibiotic"),
    "azithromycin": ("1668238", "azithromycin 500 MG Injection", "azithromycin", "antibiotic"),
    "prednisone": ("312615", "prednisone 20 MG Oral Tablet", "prednisone", "steroid"),
    "duoneb": ("1437702", "albuterol 0.833 MG/ML / ipratropium bromide 0.167 MG/ML Inhalation Solution",
               "albuterol", "bronchodilator"),
    "atorvastatin": ("259255", "atorvastatin 80 MG Oral Tablet", "atorvastatin", "statin"),
    "aspirin": ("243670", "aspirin 81 MG Oral Tablet", "aspirin", "aspirin"),
    "clopidogrel": ("309362", "clopidogrel 75 MG Oral Tablet", "clopidogrel", "antiplatelet"),
    "heparin": ("1658717", "250 ML heparin sodium, porcine 100 UNT/ML Injection", "heparin", "heparin"),
    "pantoprazole_iv": ("283669", "pantoprazole 40 MG Injection", "pantoprazole", "ppi"),
    "insulin_regular": ("311034", "insulin, regular, human 100 UNT/ML Injectable Solution",
                        "insulin, regular", "insulin"),
    "insulin_glargine": ("311041", "insulin glargine 100 UNT/ML Injectable Solution", "insulin glargine",
                         "basal_insulin"),
    "potassium_chloride": ("198116", "potassium chloride 20 MEQ Extended Release Oral Tablet",
                           "potassium chloride", "potassium"),
    "sodium_chloride": ("313002", "sodium chloride 9 MG/ML Injectable Solution", "sodium chloride", "fluid"),
    "magnesium_sulfate": ("1658221", "2 ML magnesium sulfate 500 MG/ML Injection", "magnesium sulfate",
                          "magnesium"),
    "levothyroxine": ("966221", "levothyroxine sodium 0.05 MG Oral Tablet", "levothyroxine", "thyroid"),
    "lactulose": ("391937", "lactulose 667 MG/ML Oral Solution", "lactulose", "laxative"),
    "rifaximin": ("856664", "rifaximin 550 MG Oral Tablet", "rifaximin", "antibiotic"),
    "apixaban": ("1364445", "apixaban 5 MG Oral Tablet", "apixaban", "anticoagulant"),
    "enoxaparin": ("854235", "0.4 ML enoxaparin sodium 100 MG/ML Prefilled Syringe", "enoxaparin",
                   "heparin"),
    "acetaminophen": ("313782", "acetaminophen 325 MG Oral Tablet", "acetaminophen", "analgesic"),
    "oxycodone": ("1049621", "oxycodone hydrochloride 5 MG Oral Tablet", "oxycodone", "opioid"),
    # home meds
    "ibuprofen": ("197805", "ibuprofen 400 MG Oral Tablet", "ibuprofen", "nsaid"),
    "naproxen": ("198014", "naproxen 500 MG Oral Tablet", "naproxen", "nsaid"),
    "lisinopril": ("314076", "lisinopril 10 MG Oral Tablet", "lisinopril", "ace_inhibitor"),
    "hctz": ("310798", "hydrochlorothiazide 25 MG Oral Tablet", "hydrochlorothiazide", "thiazide"),
    "metoprolol": ("866412", "24 HR metoprolol succinate 100 MG Extended Release Oral Tablet", "metoprolol",
                   "beta_blocker"),
    "simvastatin": ("312961", "simvastatin 20 MG Oral Tablet", "simvastatin", "statin"),
    "atorvastatin_40": ("617311", "atorvastatin 40 MG Oral Tablet", "atorvastatin", "statin"),
    "atorvastatin_20": ("617310", "atorvastatin 20 MG Oral Tablet", "atorvastatin", "statin"),
    "amlodipine": ("308136", "amlodipine 2.5 MG Oral Tablet", "amlodipine", "ccb"),
}
# Home meds taken from Synthea when present
HOME_MEDS = ["metoprolol", "clopidogrel", "simvastatin", "aspirin", "atorvastatin_40", "atorvastatin_20",
             "amlodipine", "lisinopril", "hctz"]

# ICD-10-PCS code -> (official title, plain name, extra wordings)
PROCS = {
    "B246ZZZ": ("Ultrasonography of Right and Left Heart", "Echocardiogram", ["echo", "echocardiography"]),
    "5A09457": ("Assistance with Respiratory Ventilation, 24-96 Consecutive Hours, Continuous Positive "
                "Airway Pressure", "Noninvasive ventilation (CPAP)", ["CPAP", "noninvasive ventilation"]),
    "BW03ZZZ": ("Plain Radiography of Chest", "Chest X-ray", ["chest radiograph", "chest radiography"]),
    "BT43ZZZ": ("Ultrasonography of Bilateral Kidneys", "Kidney ultrasound", ["renal ultrasound"]),
    "027034Z": ("Dilation of Coronary Artery, One Artery with Drug-eluting Intraluminal Device, "
                "Percutaneous Approach", "Coronary angioplasty with drug-eluting stent",
                ["PCI", "drug-eluting stent", "percutaneous coronary intervention"]),
    "0DJ08ZZ": ("Inspection of Upper Intestinal Tract, Via Natural or Artificial Opening Endoscopic",
                "Upper endoscopy", ["EGD", "esophagogastroduodenoscopy"]),
    "30233N1": ("Transfusion of Nonautologous Red Blood Cells into Peripheral Vein, Percutaneous Approach",
                "Red blood cell transfusion", ["RBC transfusion", "transfusion of red blood cells"]),
    "0FT44ZZ": ("Resection of Gallbladder, Percutaneous Endoscopic Approach",
                "Laparoscopic cholecystectomy", ["cholecystectomy"]),
    "BF43ZZZ": ("Ultrasonography of Gallbladder and Bile Ducts", "Gallbladder ultrasound",
                ["right upper quadrant ultrasound"]),
    "B020ZZZ": ("Computerized Tomography (CT Scan) of Brain", "CT head", ["CT brain", "head CT"]),
    "B030ZZZ": ("Magnetic Resonance Imaging (MRI) of Brain", "MRI brain", ["brain MRI"]),
    "0SRR0JZ": ("Replacement of Right Hip Joint, Femoral Surface with Synthetic Substitute, Open Approach",
                "Right hip hemiarthroplasty", ["right hemiarthroplasty"]),
    "0W9G3ZZ": ("Drainage of Peritoneal Cavity, Percutaneous Approach", "Paracentesis", []),
}
