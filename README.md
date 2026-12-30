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
| Saved decisions and audit log | Done, local server only: [docs/server.md](docs/server.md) |
| Per-hospital config, second hospital added | Done with placeholder notes: [docs/hospitals.md](docs/hospitals.md) |
| Quick guide for clinicians | Done: [docs/quick-guide.md](docs/quick-guide.md) |
| IT and security answers | Done: [docs/it-security.md](docs/it-security.md) |
| Workflow map and architecture diagram | Done: [docs/workflow.md](docs/workflow.md), [docs/architecture.md](docs/architecture.md) |
| Online demo | Deploy workflow written, not published yet |
| Note drafts | Planned |

![The review screen: timeline, draft note and the source behind the selected sentence](docs/screen.png)

*The local server version, with a sample reviewer signed in. The note shown is a placeholder made from fixed templates.*

## Two ways to run the screen

| | Static demo | Local server |
|---|---|---|
| Sign-in | None | Required |
| Review decisions | **Not saved.** Kept in memory, gone on reload | Saved in a local database |
| Audit log | None | Who changed which sentence, when, and the text before and after |

Any public demo is the static version, with saving turned off. No public demo is online yet.

## One config file per hospital

Note sections and wording, HL7 field positions, local codes and active checks come from `hospitals/<name>.yaml`. Two made-up
hospitals are included. To see the second: `HOSPITAL=hospital-b make ui`.

1. **Don't quote the 0.3 seconds as onboarding time.** It covers only the script. Working out a hospital's layout and
   writing its 126 lines of config is the real work, and I didn't time that.
2. **"Zero code changes" applies to this hospital only.** I designed the options knowing what hospital B needed. A
   hospital with non-standard FHIR or other message types would still need code.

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

**Adding Hospital B by config** (dev admissions rewritten in its layout, not held-out):

| Check | Target | Result | Met | Script |
|---|---|---|---|---|
| Code files changed to add it | 0 | 0 | Yes | `evals/hospital.py` |
| Code files changed afterwards |  | 3 |  | `evals/hospital.py` |
| Stays read the same as from the original messages | all | 40 of 40 | Yes | `evals/hospital.py` |
| Same HL7/FHIR disagreements found | all | 40 of 40 | Yes | `evals/hospital.py` |
| Admissions with two valid notes | all | 40 of 40 | Yes | `evals/hospital.py` |
| Setup command, start to first valid note (median of 10 runs) | none set | 0.3 s (0.2 to 0.5) |  | `evals/hospital.py` |

The time is for the script only, on one laptop. Working out a hospital's layout and writing its 126 lines of config is the larger job and was not timed.

Changed afterwards: `evals/hospital.py`, `evals/report.py`, `web/e2e/review.spec.ts`. See the change log in [docs/eval-plan.md](docs/eval-plan.md).
<!-- results:end -->

**Read these as an upper bound.** The scenarios and the planted gaps were written by me and have not been reviewed
by a clinician. The same person wrote the data and the tool being tested,
so high scores show that the code does what it was built to do, not how it would cope with a real hospital. For the
documentation gaps this matters most: I planted the gaps and wrote the rules that find them, using the same lab limits.

## Limits

- Sample data only. No real patient data and no real hospital use.
- Live FHIR access is only to the SMART Health IT public test sandbox.
- Both hospitals are made up, and the second one's messages are rewritten from the first's. I designed the config knowing
  both. See [docs/hospitals.md](docs/hospitals.md).
- The local server is for one computer. It has no encryption at rest, HTTPS, single sign-on or roles. See
  [docs/server.md](docs/server.md).
- The hospital stays are scripted and have no free-text notes. See [docs/data.md](docs/data.md).

## Run it

Needs [uv](https://docs.astral.sh/uv/).

    make setup
    make data      # build 80 sample admissions
    make test      # lint and test
    make eval      # score the dev set
    make ui        # build and open the clinician screen at http://127.0.0.1:4173 (needs Node 22), nothing saved
    make server-build && uv run python -m server add-user USERNAME "Full Name"
    make server    # the same screen with sign-in, saved decisions and the audit log, at http://127.0.0.1:8000
    make sandbox   # sign in to the public test sandbox and read one sample patient (needs internet)

---

Independent portfolio project by Akila Lourdes Miriyala Francis. Sample data only. Not affiliated with any company.
