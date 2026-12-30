# Bedside Copilot

Drafts hospital notes from HL7 v2 and FHIR data, with a source for every sentence, and flags gaps in the
documentation for a clinician to review.

**Status:** the sample data and the evaluation plan are done. Nothing has been scored yet.

| Part | State |
|---|---|
| Sample admissions with an answer key | Done: [docs/data.md](docs/data.md) |
| Metrics and targets, fixed before scoring | Done: [docs/eval-plan.md](docs/eval-plan.md) |
| HL7 and FHIR integration | Next |
| Note drafts, documentation gaps, clinician screen, hospital setup kit | Planned |

## Run it

Needs [uv](https://docs.astral.sh/uv/).

    make setup
    make data     # build 80 sample admissions
    make test     # lint and test

`make synthea` rebuilds the patient list from Synthea and `make codes` checks the medical codes. Both need
internet and neither is required.

---

Independent portfolio project by Akila Lourdes Miriyala Francis. Sample data only. Not affiliated with any company.
