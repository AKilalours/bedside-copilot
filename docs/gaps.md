# Documentation gaps

`bedside/gaps.py` finds three kinds of gap with fixed rules and no model. Each flag shows its evidence and asks the
clinician one open question. Definitions and limits: [eval-plan.md](eval-plan.md), PR D.

| Kind | Example | What prevents a false flag |
|---|---|---|
| Missing specificity | "Heart failure, unspecified" while an ejection fraction is on file | An unspecified code alone is not flagged. The chart must hold a finding that bears on the missing detail. |
| Unaddressed abnormal lab | Potassium of 2.6 on the last draw | Not flagged if there is a later repeat, a diagnosis that explains it, or a matching treatment order. |
| Conflicting values | Two weights 24 kg apart on one day | A gradual change over days is not a conflict. |

HL7 and FHIR are read together, so a lab result that only one of them holds is still checked.

## Queries that do not lead

A query must not hint at an answer. `bedside/query_check.py` tests each one without knowing how it was made:

1. One open question starting with What, Which or How, with no choices offered.
2. Every word outside the quoted evidence is on a short neutral list or already in the cited evidence. A
   diagnosis or type the chart does not contain therefore cannot appear.
3. Every number and quoted fact is in its cited source.
4. No persuading words, such as "consistent with" or "likely".
5. No mention of payment, coding, severity scores or quality measures.

A query that fails is not shown. The flag still is. The check is also run on 27 deliberately bad queries
(`tests/leading.py`), and each must be rejected for the rule it breaks.

## Limits

- The rules and the planted gaps come from the same person, who knew every gap type in advance. The score does not show
  how many gaps the rules would find in real charts, which hold many kinds not covered here.
- The rules read coded data only. A detail written in a free-text note would be missed, so a gap could be flagged that
  the note already answers.
- Quoted evidence is shown as recorded. If an imaging report itself names a cause, the query repeats it.
- The non-leading check is a set of text rules, not a compliance review. No CDI specialist or clinician has reviewed the queries.
