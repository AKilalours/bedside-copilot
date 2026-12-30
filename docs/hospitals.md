# Adding a hospital

Each hospital has one file in `hospitals/`. It holds everything that differs between hospitals, and no code changes are needed
for differences it covers.

| Setting | What it controls |
|---|---|
| `messages` | Folder with the hospital's admissions |
| `hl7` | Time zone, record number type, where the visit number, unit, bed and times sit, and local codes for labs, units of measure, wards and discharge |
| `checks` | Which documentation gap checks are on |
| `notes` | Note titles, sections, their order, and what goes in each |
| `sentences`, `places` | Wording of each sentence |

## Steps

1. Copy `hospitals/hospital-a.yaml` to `hospitals/<name>.yaml` and point `messages` at sample messages.
2. Run `uv run python -m bedside.setup_hospital hospitals/<name>.yaml`. It lists each code in the messages that the config does not cover,
   with how often it appears. Fill those in and repeat until it writes a note.
3. Build and look: `HOSPITAL=<name> make ui`. For the local server, use one database per hospital:
   `HOSPITAL=<name> make server-build`, then `uv run python -m server --db var/<name>.db run`. The server refuses a database that belongs
   to another hospital.

## Safeguards

- Every setting is required. A missing, misspelled or repeated one stops the load, and all problems are listed at once.
- A check must be set on or off. One that is not mentioned is an error, so none is off by accident.
- LOINC codes are tested with their check digit, which catches most typing mistakes. It cannot tell that a valid code is the wrong test.
- A sentence can be reworded but not lose a fact: a result without its value or time is refused.
- A note part can be left out on purpose. Setup prints what is left out and which checks are off.

## Hospital B

Hospital B is made up. Its messages are the dev admissions rewritten with local lab codes, ward codes instead of names, the visit number in
PID-18, the discharge time in a Z segment, and Central time with no offset. It has its own section order, wording and two checks off.

![The same screen for hospital B, with its own sections and wording](hospital-b.png)

## Limits

- I designed the config options knowing what hospital B would need. It shows that they cover this hospital, not any hospital.
- Only the HL7 side can be mapped. FHIR is read in its standard form, and local FHIR codes or extensions would need code.
- Not covered: message types other than ADT A01, A02, A03 and ORU R01, new kinds of checks or note parts, different lab limits per hospital,
  and languages other than English.
- Wording is not reviewed for clinical meaning. A person at the hospital has to approve it.
