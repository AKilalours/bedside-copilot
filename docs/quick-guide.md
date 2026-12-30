# Quick guide for clinicians

Review a draft note one sentence at a time, see where each sentence came from, and copy the result.

**Sample patients only.** Do not use this for care. The drafts are placeholders made from fixed templates, and no clinician
has reviewed the tool.

## Review a note

1. Choose a patient, then the discharge or progress note.
2. Select a sentence. The records behind it open on the right, and the matching timeline entries are marked.
3. Accept, edit or remove it. The cursor moves to the next open sentence.
4. When every sentence is reviewed, choose **Copy reviewed note**. Removed sentences are left out.

| Key (while in the note) | Does |
|---|---|
| `↑` `↓` | Move between sentences |
| `A` | Accept |
| `E` | Edit. `Enter` saves, `Shift+Enter` adds a line, `Esc` cancels |
| `X` | Remove |
| `U` | Undo your decision |

## What the marks mean

| Mark | Meaning | What to do |
|---|---|---|
| **Sources disagree** | The HL7 message and the FHIR record hold different values | Compare both on the right. The tool does not decide which is correct. |
| **Documentation gap** | A diagnosis lacks detail, an abnormal result has no follow-up on file, or two entries conflict | Read the evidence and the question. Copy the question, or dismiss it. |

A gap is a question, not a finding. Dismissing one changes nothing in the chart.

## Check these yourself

- **What is missing.** The tool reads coded data only. It does not see free-text notes, and it does not tell you what a draft left out.
- **Your own edits.** An edited sentence is not checked against the sources.
- **The gap list.** It covers three kinds of gap. An empty list does not mean the record is complete.
- **The progress note's cut-off.** It uses only data recorded by the time shown above it.

## Is my work saved?

- **Online demo:** no. Decisions are gone when you reload. The page says so.
- **Local server:** yes, with your name and the time. Wait for **All changes saved**. **History** under the note shows every change.
- **If someone else changed a sentence first,** your change is refused and theirs is shown.

Nothing is ever written to a hospital system. The copied note goes only where you paste it.
