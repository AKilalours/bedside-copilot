# Clinician screen

One screen per admission: timeline on the left, draft note in the middle, sources and disagreements on the right.

    make ui     # http://127.0.0.1:4173

## What works

- Click a sentence, or move to it with the arrow keys, to see the FHIR resource and HL7 segment behind it,
  including the original record.
- Accept (`A`), edit (`E`), remove (`X`) or undo (`U`) each sentence. The cursor moves to the next open one. These keys
  work only while the note has focus.
- Copy the note once every sentence is reviewed. Only accepted and edited sentences are copied.
- A sentence is marked when HL7 and FHIR disagree about it. Both values are listed.
- Documentation gaps are listed with their evidence and a question for the clinician, which can be copied or dismissed.
  Sentences about the same records are marked. See [gaps.md](gaps.md).
- Light and dark mode, and a phone layout.

## What is a placeholder

- **The notes** come from fixed templates worded in the hospital's config (`bedside/template_draft.py`), not from the drafting step, which is not built yet.
  They have not been scored.

## Good to know

- The screen shows the 40 dev admissions. Held-out admissions and answer keys are never exported to it.
- In the static demo, decisions are kept in memory: they survive switching patients and are gone on reload. With the
  [local server](server.md) they are saved, with a history under the note. Nothing is written to a hospital system.
- An edited sentence is not checked again against its sources, and the editor says so.
- The static demo has no sign-in and no audit log. The local server has both.

## Tests

`make ui-test` runs the browser tests against both versions: sources for every sentence, a full review with the keyboard only, saving, conflicts between
two reviewers, and an automated
accessibility check in light and dark at two widths. An automated check finds only some accessibility problems.
Speed has not been measured yet.
