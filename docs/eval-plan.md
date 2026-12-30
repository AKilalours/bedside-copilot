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

## Changes

None yet.
