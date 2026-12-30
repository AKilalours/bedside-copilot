# Evaluation plan (pre-registered)

Written in PR A, before any integration, drafting or gap-finding code exists. Any later change to a metric,
rule or target goes under "Changes" at the bottom, with the date, the reason and whether results had been seen.

## Rules for the held-out set

1. Build and tune on dev only. Do not open held-out `truth.json` files. Allowed before scoring: the counts in
   `data/manifest.json` and the data tests.
2. Commit the code, then score. The scoring script writes the commit hash into the result file and refuses to
   run again if that file exists.
3. Score each phase once. A rerun is allowed only for a bug in the scoring script; both sets of numbers and
   the reason are then reported.
4. Product code must not import from `datagen/`.
5. Report results for all 40 held-out admissions, and separately for the 24 with shared scenarios and the 16
   with unseen scenarios. Targets apply to all 40.
6. Report missed targets as missed.

Rates get a 95% interval from a bootstrap over admissions (2,000 resamples, seed 1). Counts under 30 get a
Wilson interval instead.

## PR B: integration

| Metric | Definition | Target |
|---|---|---|
| Messages parsed | Held-out HL7 messages parsed with every field in the internal model correct | 100% |
| Malformed messages | Malformed test messages that give a clear error or warning, with no crash and no silent data loss | 100% |
| Mismatch recall | Planted mismatches reported with the right kind and field | ≥ 0.95 |
| Mismatch precision | Reported mismatches that were planted | ≥ 0.95 |

## PR C: note drafts

Two notes per admission: a discharge summary, and a progress note as of 08:00 on hospital day 2 that may use
only data available by then.

A fact counts as **recalled** when one shown sentence has its name (official title or a listed wording,
ignoring case), its value if it has one, and a citation to one of its sources.

A **claim** is each diagnosis, medicine or procedure name, and each number with its unit, in a shown sentence.
It is **correct** when a resource cited by that sentence contains it.

| Metric | Definition | Target |
|---|---|---|
| Fact recall | Required facts recalled, reported per note type | ≥ 0.90 each |
| Precision | Correct claims / all claims | ≥ 0.98 |
| Citation validity, shown | Shown sentences whose citations all exist and support every claim | 100% |
| Citation validity, before dropping | The same, on everything the model wrote | Reported, no target |
| Unsupported sentences dropped | Count and share of sentences written | Reported, no target |
| Future data in progress notes | Progress note sentences citing data from after the note time | 0 |

A template-only draft with no model is scored the same way as a baseline. If the model does not beat it, the
README says so.

## PR D: documentation gaps

A flag matches a planted gap when the type is the same and they share at least one evidence reference. One
flag can match one gap.

| Metric | Definition | Target |
|---|---|---|
| Gap recall | Planted gaps flagged, overall and by type | ≥ 0.90 overall |
| False-flag rate | Flags that match no planted gap / all flags | ≤ 0.10 |
| Decoys flagged | Decoys wrongly flagged | Reported, no target |
| Clean admissions | Admissions with no planted gap that get no flag | Reported, no target |
| Non-leading queries | Queries that pass every rule below | 100% |

A query is **non-leading** when it: names no diagnosis, type, stage, organism or cause that is not already in
the chart; is an open question, not yes/no; quotes the chart evidence with its source; and does not mention
payment, severity scores or quality measures. A script checks these rules. It is a rule check, not a
compliance review.

### Details fixed before the PR D rules were written (2026-12-30)

The metrics and targets above are unchanged. This section fills in what they left open. No rule existed and
nothing had been scored when it was committed.

**Method.** Fixed rules, no model.

**What counts as each gap**

- *Missing specificity*: a diagnosis of this stay is recorded with an unspecified code (or "without complications",
  for diabetes) while the chart holds a finding that bears on the missing detail. An unspecified code with no such
  finding is not a gap.
- *Unaddressed abnormal lab*: a result past the limits below with no later repeat of the same test, no recorded
  diagnosis that explains it, and no treatment ordered from 2 hours before to 24 hours after collection.
- *Conflicting values*: two weights within 24 hours that differ by more than 10%; type 1 and type 2 diabetes both
  recorded; a heart failure type that does not fit the ejection fraction (diastolic with 40% or less, systolic with 50%
  or more); a left or right diagnosis with a procedure on the other side.

| Lab | Below | Above | | Lab | Below | Above |
|---|---|---|---|---|---|---|
| Sodium, mmol/L | 130 | 150 | | BNP, pg/mL | | 500 |
| Potassium, mmol/L | 3.0 | 5.9 | | Hemoglobin A1c, % | | 9.0 |
| Creatinine, mg/dL | | 2.0 | | Magnesium, mg/dL | 1.2 | |
| Glucose, mg/dL | 55 | 300 | | Calcium, mg/dL | | 12.0 |
| Hemoglobin, g/dL | 8.0 | | | TSH, mIU/L | | 10.0 |
| White cells, K/uL | | 18.0 | | Lipase, U/L | | 180 |
| Platelets, K/uL | 80 | | | Ammonia, umol/L | | 100 |
| Lactate, mmol/L | | 4.0 | | Arterial pCO2, mmHg | | 60 |
| Troponin I, ng/L | | 100 | | | | |

**Matching.** Each flag is compared with the planted gaps of the same admission, in the order produced. It matches the
first unmatched gap of the same type that shares an evidence reference (FHIR or HL7). Extra flags for a matched gap count as false.

**Non-leading check.** Applied to every query as drafted, before anything is hidden from the screen. All rules must pass:

1. Exactly one question, starting with What, Which or How, and offering no choices ("or").
2. Every word outside the quoted evidence is either on a fixed list of neutral words or appears in the chart evidence
   the query cites. A diagnosis, type, stage, organism or cause that the chart does not contain therefore fails.
3. Every piece of evidence names its source, and every number in the query appears in a cited source.
4. No persuading words outside the quoted evidence, such as "consistent with", "suggests" or "likely".
5. No mention of payment, coding, severity scores or quality measures.

Because the queries come from templates, a perfect pass rate would say little. So the check itself is also tested on
hand-written bad queries, at least 20, covering all five rules. Target: all rejected. These are written together with the check and are not held-out.

**Baseline.** A naive version is scored in the same run for comparison: flag every diagnosis of this stay whose code
title says "unspecified", and every result past a limit. Reported, no target.

**Known before scoring.** The person who planted the gaps also writes the rules, and knows the gap types in all twelve
scenarios, including the four held-out-only ones. The limits in the table are the ones the generator uses. So the
held-out score checks that the rules work on new admissions. It does not show that they would find gaps nobody planned for.

## PR E: clinician screen

Production build, on the developer's laptop, with sample data.

| Metric | Definition | Target |
|---|---|---|
| Page load p95 | Navigation to note visible, 50 loads | ≤ 1,000 ms |
| Interaction p95 | Key press or click to screen updated, 100 or more actions | ≤ 100 ms |
| Accessibility | Serious or critical automated accessibility violations | 0 |
| Keyboard | Review and accept a full note without a mouse | Works |
| Review time | Minutes to review and accept a note, self-run walkthrough | Reported, no target |

## PR F: second hospital

| Metric | Definition | Target |
|---|---|---|
| Code changes | Source files changed to add hospital 2 | 0 |
| Setup time | Script time from config file to first valid note | Reported, no target |

### Details fixed before the PR F config code was written

- **Hospital 2 is made up.** Its sample messages are the 40 dev admissions rewritten in a different HL7 layout by a script
  in `datagen/`. That script is test equipment and is committed before hospital 2's config. Held-out data is not used, so
  nothing here is a held-out score.
- **Code changes** = every file that differs between the commit before hospital 2's config was added and the commit that
  is measured, except the config itself, `docs/`, `results/` and `README.md`. If adding hospital 2 needs a code fix, the fix
  counts.
- **Valid note** = a discharge summary and a progress note for one admission in which (1) every sentence has at least one
  source and every source opens, (2) the section titles and their order are the ones in the config, and (3) no HL7 message
  was rejected and the setup check found no unmapped code.
- **Read correctly** = the stay built from hospital 2's messages has the same patient, times, units, diagnoses and results as
  the stay built from the original messages. Target: 40 of 40. The HL7/FHIR disagreements found must also be the same.
- **Setup time** = wall time of the setup command in a new process, from start to the first valid note, median and range of
  10 runs. It does not include the time a person needs to learn a hospital's layout and write the config, which is
  the larger part of the work and is not measured.
- **Known in advance:** the same person designs the config options and hospital 2. Zero code changes will show that the
  options cover this one hospital, not that they cover any hospital.

## Changes

- 2026-12-30, before any PR F config code: added "Details fixed before the PR F config code was written", including the
  "read correctly" check. No earlier metric or target changed.

- 2026-12-30, before any PR D code or scoring: added "Details fixed before the PR D rules were written". No metric or
  target changed.
- 2026-12-30, after the first hospital B result (dev data, no held-out set involved): that run counted the same disagreements in 32 of
  40 admissions, a missed target. In all 8 others the kind and the records were the same, and only the lab's own test name
  differed ("PLATELET COUNT", "Platelet count"). The script now compares kind and records. Two browser tests that
  expected hospital A's wording were also corrected. Code files changed by the commit that added hospital B and code
  files changed after it are now reported separately, because these fixes came after. No product code changed.
