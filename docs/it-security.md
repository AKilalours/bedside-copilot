# IT and security answers

Short answers to what a hospital IT or security team would ask first. They describe the code as it is today: a portfolio project
with sample patients. **It is not ready for real patient data.** The last section lists what is missing.

## Data

**What data does it read?**
HL7 v2 messages (ADT A01, A02, A03 and ORU R01) and FHIR R4 resources (Patient, Encounter, Condition, Observation,
MedicationRequest, Procedure). The screen reads them from files. It has no live feed.

**Does any data leave the computer?**
Not from the local server: it makes no outside requests, and the page may only contact the server it came from. Fonts are bundled. Three
things do use the internet: installing the software, the optional `make sandbox` command, which reads one sample patient from a public
test server, and two developer commands that rebuild or check the sample data. The online demo is an ordinary public website, so its sample patients are public.

**Is an AI model used?**
No. The notes are fixed templates and the gap checks are fixed rules. A drafting step with a model on the same computer is planned and not built.

**Does it write to the EHR?**
No. It has no write access and asks for read-only scopes. A clinician copies the reviewed note by hand.

**What is stored, and where?**
One SQLite file on the computer that runs the server. It holds usernames, full names, password hashes, sessions and the audit log. **The audit
log contains note text**, so with real patients the file would be patient data. The files the screen is built from also hold the
patient records, unencrypted.

## Access

**How do people sign in?**
A username and a password of at least 12 characters, stored as a salted scrypt hash. Five wrong passwords lock the name for five minutes. A session ends
after 30 idle minutes or 8 hours.

**Who can see what?**
Everyone who can sign in sees every patient. There are no roles.

**Can other computers reach the server?**
No. It listens on `127.0.0.1` only. It also refuses requests that carry another address or come from another website.

**How is it connected to an EHR?**
It is not. The SMART on FHIR sign-in (authorization code with PKCE, public client) has been run only against the SMART Health IT public
test sandbox. Launching from inside an EHR is not built. See [integration.md](integration.md).

## Audit

**What is logged?**
Sign-ins, failed sign-ins and sign-outs, records opened, notes copied, and every decision with the text before and after. Each entry has the person and
time in UTC. The username typed in a failed sign-in is stored only if it belongs to a real user.

**Can the log be changed?**
Not through the database, which refuses changes and deletions. Entries are chained by hash, so `python -m server verify` finds an entry
changed directly in the file. Someone with write access to the file could still cut off the end or rebuild the chain. Catching that needs the last entry's
number and hash kept somewhere else, by hand. See [server.md](server.md).

**Can it be exported?**
Yes, to CSV: `python -m server audit --csv log.csv`. It does not send logs to a monitoring system.

## Software

**What does it depend on?**
To run: Python 3.12 or later with FastAPI, Uvicorn and PyYAML. To build the screen: Node 22 with Next.js and React. Versions are locked in
`uv.lock` and `web/package-lock.json`.

**How is it tested?**
Every pull request runs the unit tests, browser tests on both versions of the screen, and an automated accessibility check. There has been no penetration test
and no independent security review.

## Missing before real patient data

| Area | Missing today |
|---|---|
| Protection | Encryption of stored files, HTTPS |
| Identity | Hospital single sign-on, multi-factor sign-in, roles, limiting people to their own patients, password reset |
| Operations | Backups, retention and deletion rules, log forwarding, monitoring, more than one computer |
| Integration | Live HL7 feed, launch from inside the EHR, a connection to any vendor or hospital system |
| Assurance | Security review, privacy and legal review (including HIPAA in the US), clinical review of notes, gaps and queries |

This list is mine and has not been checked by a hospital security team.
