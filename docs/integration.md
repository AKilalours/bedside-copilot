# Integration

HL7 v2 messages and FHIR resources both become the same `Stay` object (`bedside/model.py`). Every value in it
keeps its source, such as `ADM042M07/OBX-2` or `Observation/<id>`, so a drafted sentence can point back to it.

    HL7 v2 files ── hl7.py ───┐
                              ├── Stay ── reconcile.py ── list of disagreements
    FHIR server or bundle ── fhir.py ─┘

## HL7 v2 (`bedside/hl7.py`)

Reads ADT^A01, A02, A03 and ORU^R01, in any order of arrival.

- **Unusable message:** raises `Hl7Error` with the reason, for example no medical record number or no visit number.
- **Unreadable field:** the rest is kept and a warning names the place, never the content, so warnings are safe to log.
- **Corrected results** replace the earlier value and keep a link to it.
- **Units** are renamed only when the number stays the same. Potassium in mEq/L becomes mmol/L; magnesium does not.

Not covered: network transport (MLLP) and acknowledgements, merges and cancellations (A40, A11 to A13), updates
(A08), and medicine or procedure messages.

## FHIR R4 (`bedside/fhir.py`)

Reads Patient, Encounter, Condition, Observation, MedicationRequest and Procedure, from a server or a saved
bundle through the same code. It retries temporary failures, follows pages only on the same host, does not follow
redirects, and stops with an error rather than return part of a long list. Entries marked entered-in-error are skipped
with a warning.

## SMART on FHIR (`bedside/smart.py`, `bedside/sandbox.py`)

A standalone launch against the **SMART Health IT public test sandbox**: authorization code with PKCE, public client,
read-only scopes, no account. Its patients are sample patients.

    uv run python -m bedside.sandbox     # opens the browser
    make sandbox                         # no browser; writes results/sandbox_launch.json

The access token stays in memory. The launch rejects an answer whose `state` does not match.

What this shows and does not show:

- The sandbox rejected a wrong PKCE verifier and a bad token when tried. It does serve its open sample data with no
  token at all, so this run shows that the sign-in flow works, not that access is protected.
- In `make sandbox` the sandbox is told in advance to approve one sample patient. The browser version
  uses the sandbox's own sign-in screens.
- No hospital system or vendor production system has been connected. Launch from inside an EHR is not built.
- The sandbox is public and its contents can change, so these numbers are not part of any score.

## Reconciliation (`bedside/reconcile.py`)

Compares patient details, visit number, admit and discharge times, disposition, units, final diagnoses and lab results.
Labs are matched by LOINC code and collection minute. It reports both values with both sources and does not guess which is right.
