# Bedside Copilot

Drafts hospital notes from HL7 v2 and FHIR data, with a source for every sentence, and flags gaps in the
documentation for a clinician to review.

| Part | State |
|---|---|
| Sample admissions with an answer key | Done: [docs/data.md](docs/data.md) |
| Metrics and targets, fixed before scoring | Done: [docs/eval-plan.md](docs/eval-plan.md) |
| HL7 v2, FHIR and SMART on FHIR integration | Done: [docs/integration.md](docs/integration.md) |
| Documentation gaps and clinician queries | Done, fixed rules: [docs/gaps.md](docs/gaps.md) |
| Clinician screen | Working shell with placeholder notes: [docs/screen.md](docs/screen.md) |
| Note drafts, hospital setup kit | Planned |

![The review screen: timeline, draft note and the source behind the selected sentence](docs/screen.png)

*The note shown is a placeholder made from fixed templates.*

## Results

<!-- results:start -->
| Check | Target | Result | Met | Script |
|---|---|---|---|---|
| Held-out HL7 messages read with every field correct | 1.00 | 1.000 (408/408, 95% CI 1.00 to 1.00) | Yes | `evals/integration.py` |
| Broken messages handled without a crash or silent loss (written with the parser, not held-out) | 1.00 | 1.000 (51/51) | Yes | `evals/integration.py` |
| Held-out HL7/FHIR mismatches found | ≥ 0.95 | 1.000 (24/24, 95% CI 0.86 to 1.00) | Yes | `evals/integration.py` |
| Reported held-out mismatches that were planted | ≥ 0.95 | 1.000 (24/24, 95% CI 0.86 to 1.00) | Yes | `evals/integration.py` |
| Held-out documentation gaps found | ≥ 0.90 | 1.000 (56/56, 95% CI 1.00 to 1.00) | Yes | `evals/gaps.py` |
| Held-out flags that were false | ≤ 0.10 | 0.000 (0/56, 95% CI 0.00 to 0.00) | Yes | `evals/gaps.py` |
| Held-out queries that pass the non-leading check | 1.00 | 1.000 (56/56, 95% CI 1.00 to 1.00) | Yes | `evals/gaps.py` |
| Bad queries the check rejects (written with the check, not held-out) | 1.00 | 1.000 (27/27) | Yes | `evals/gaps.py` |
| Baseline: held-out gaps found by flagging every unspecified code and out-of-limit result |  | 0.679 (38/56, 95% CI 0.56 to 0.79) |  | `evals/gaps.py` |
| Baseline: held-out flags that were false |  | 0.753 (116/154, 95% CI 0.67 to 0.83) |  | `evals/gaps.py` |

The held-out set (40 admissions) was scored once per phase: integration at `4624ebc`, gaps at `0d916f4`.

An interval of 1.00 to 1.00 or 0.00 to 0.00 only means there were no errors to resample. It does not mean the true rate is certain.
<!-- results:end -->

**Read these as an upper bound.** The scenarios and the planted gaps were written by me and have not been reviewed
by a clinician. The same person wrote the data and the tool being tested,
so high scores show that the code does what it was built to do, not how it would cope with a real hospital. For the
documentation gaps this matters most: I planted the gaps and wrote the rules that find them, using the same lab limits.

## Limits

- Sample data only. No real patient data and no real hospital use.
- Live FHIR access is only to the SMART Health IT public test sandbox.
- The hospital stays are scripted and have no free-text notes. See [docs/data.md](docs/data.md).

## Run it

Needs [uv](https://docs.astral.sh/uv/).

    make setup
    make data      # build 80 sample admissions
    make test      # lint and test
    make eval      # score the dev set
    make ui        # build and open the clinician screen at http://127.0.0.1:4173 (needs Node 22)
    make sandbox   # sign in to the public test sandbox and read one sample patient (needs internet)

---

Independent portfolio project by Akila Lourdes Miriyala Francis. Sample data only. Not affiliated with any company.
