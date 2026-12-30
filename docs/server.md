# Local server and audit log

Saves review decisions in a SQLite file on this computer and records who made each one, when, and the text before and
after. It is for one computer and sample patients. It is not a hospital deployment.

    make server-build
    uv run python -m server add-user USERNAME "Full Name"   # asks for a password
    make server                                             # http://127.0.0.1:8000
    uv run python -m server audit --csv log.csv             # print or export the log
    uv run python -m server verify                          # check the log for tampering

**The public demo is different.** It is the same screen built as static files, with no server, no sign-in and saving turned
off. Decisions there stay in memory and are gone on reload. The screen says so.

## What is recorded

| Event | Recorded |
|---|---|
| Sentence accepted, edited, removed or undone; gap dismissed or restored | Person, time (UTC), patient, item, status and text before and after |
| Record opened (at most once a minute per person and patient), note copied | Person, time, patient |
| Sign-in, failed sign-in, sign-out | Time and person. An unknown username is not stored, because people sometimes type a password there. |

The log is the only place decisions are stored. What the screen shows is the latest entry for each sentence, so the two
cannot disagree.

## How the log is protected

- **Append-only.** The database refuses to change or delete an entry.
- **Chained.** Each entry holds a hash of the one before, so `verify` finds an entry that was changed or removed directly
  in the file.
- **The server decides what "before" was.** The browser sends the draft text it showed only so that the server can refuse
  a page that is out of date.
- **Tied to the draft.** If a sentence or its sources change, earlier decisions stay in the log but no longer count.
- **No silent overwrite.** If two people work on one patient, the second save is refused and the first is shown.

**What this does not stop.** Someone with write access to the file could cut entries off the end, or rebuild the whole chain.
`verify` prints the last entry's number and hash. Noting it somewhere else and passing it back with `--head` catches both. Nothing does
this automatically.

## Access

- Passwords are stored as salted scrypt hashes. Five wrong ones lock the name for five minutes.
- A session ends after 30 idle minutes or 8 hours. Its cookie is hidden from scripts, and only a hash is stored.
- The server listens on this computer only and refuses requests that come from other websites.
- The database file can be read only by the computer account that created it.
- Nothing is kept in browser storage, and patient pages are marked not to be cached.

## Not implemented

- Encryption of the database file, HTTPS, hospital single sign-on, or roles. Everyone who can sign in sees every sample patient.
- Password reset, backups, retention rules, or sending the log to a monitoring system.
- An independent security review.
