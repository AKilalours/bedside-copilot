# Sample data

80 hospital admissions, each available two ways: as a FHIR R4 bundle and as HL7 v2.5.1 messages. No real
patient data is used anywhere.

## Where it comes from

| Part | Source |
|---|---|
| Name, birth date, sex, city, admission time, attending, chronic conditions, home medicines | [Synthea](https://github.com/synthetichealth/synthea) v4.0.0, fixed seed, checksum verified |
| The hospital stay: diagnoses, labs, vitals, inpatient medicines, procedures, unit moves, discharge | Scripted in `datagen/scenarios.py` |

**Why the stay is scripted.** Synthea's own inpatient stays have almost no labs or medicines, and many are
for reasons such as dental caries. They cannot support a discharge summary. So Synthea supplies the person
and the script supplies the stay. The original Synthea reason is kept in `data/source/shells.json`.

Other changes to the Synthea data: digits removed from names; street address, phone and ID numbers left out;
hospital names replaced with "Hospital A"; only eight chronic conditions and nine home medicines are kept
(the lists are in `datagen/catalog.py`), and some are left out of stays where they would create a gap by accident.

## The twelve scenarios

Used in both splits: heart failure, pneumonia, sepsis from urinary infection, kidney injury, heart attack
with diabetes, COPD, bleeding ulcer, diabetic ketoacidosis.

Held-out only: gallstone pancreatitis, stroke, hip fracture, cirrhosis.

## Split

| | Admissions | Scenarios |
|---|---|---|
| Dev | 40 | 8 shared, 5 each |
| Held-out | 40 | 8 shared, 3 each, plus 4 unseen, 4 each |

Each patient appears once. `data/manifest.json` holds a hash of every admission, and a test fails if the data changes.

## The answer key (`truth.json`)

- **facts**: diagnoses, results, medicines started and stopped, procedures, transfers, discharge. Each has its
  FHIR resource and, where one exists, its HL7 segment, for example `ADM042M07/OBX-2`. `required_in` says
  which note must mention it.
- **gaps**: three kinds.
  - *Missing specificity*: a vague diagnosis when the chart supports a more specific one.
  - *Unaddressed abnormal lab*: a result past an action threshold with no later repeat, no diagnosis that
    explains it, and no treatment.
  - *Conflicting values*: two weights on one day, both types of diabetes, heart failure type against the
    ejection fraction, or the side of a fracture against the surgery.
- **decoys**: things that look like gaps but are not: an abnormal lab that was handled, a real weight change
  over several days, a lab result the lab later corrected.
- **mismatches**: places where HL7 and FHIR disagree on purpose. They never touch a fact a note needs or a gap
  depends on, so they cannot affect the drafting or gap scores.

Vitals, weight, imaging and ejection fraction are only in FHIR, and so are medicines and procedures. This
follows the message types chosen (ADT and ORU). The one lab from before admission is also FHIR only.

## Files

    data/source/shells.json                      committed: what we keep from Synthea
    data/manifest.json                           committed: split, hashes, counts
    data/generated/<split>/<admission>/          built by `make data`, not committed
        fhir.json   hl7/*.hl7   truth.json

## Checks

- `make test` works out gaps, conflicts and mismatches again from the finished files, without using the
  generator, and compares them with the answer key. It also validates every FHIR resource against R4B models
  and every HL7 message against the 2.5.1 structure using third-party libraries.
- `make codes` checks each medical code against its official source: ICD-10-CM and ICD-10-PCS (CMS, fiscal
  year 2027), LOINC and RxNorm (National Library of Medicine). Result: `results/code_check.json`.

## Limits

- One person wrote the scenarios, the gaps and the tool being tested. Scores on this data are an upper
  limit, not an estimate for real charts.
- No clinician has reviewed the scenarios. Thresholds and "handled" rules are simplified.
- There is no free-text clinical narrative, which is where much real documentation work happens.
- The held-out data and its answers are in this repository. Keeping them unseen is a matter of procedure,
  not access control.
