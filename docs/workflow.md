# Workflow map

Where the tool would sit between a patient's records and the signed note. This is my general picture of discharge documentation. It was
not observed at a hospital, and each hospital does it differently.

```mermaid
flowchart TB
  subgraph H["Hospital systems"]
    R["Labs, diagnoses, moves,<br>medicines, procedures"]
    E["Note in the EHR"]
  end
  subgraph T["Bedside Copilot"]
    A["1. Combine HL7 and FHIR,<br>list where they disagree"]
    B["2. Draft the note<br>(fixed templates today)"]
    C["3. Flag documentation gaps<br>with a neutral question"]
  end
  subgraph P["Clinician"]
    D["4. Accept, edit or remove<br>each sentence"]
    Q["5. Answer or dismiss<br>each question"]
    S["6. Paste, complete<br>and sign"]
  end
  R -. "sample files today,<br>live feed not built" .-> A
  A --> B
  A --> C
  B --> D
  C --> Q
  Q -. "answer goes in the chart,<br>outside the tool" .-> E
  D -- "copy, only when every<br>sentence is reviewed" --> S
  S -. "by hand" .-> E
```

Solid arrows work today. Dotted arrows happen outside the tool or are not built.

## Who does what

| Step | Who | What the tool does | What stays with the person |
|---|---|---|---|
| 1. Combine records | Tool | Lists each disagreement with both values | Deciding which value is right |
| 2. Draft | Tool | Links every sentence to its records | |
| 3. Flag gaps | Tool | Shows evidence and one open question. Fixed rules, three kinds of gap | |
| 4. Review sentences | Clinician | Shows the source. Saves each decision on the local server | Judging whether each sentence is right, and what is missing |
| 5. Handle questions | Clinician, or a documentation specialist who sends the question | Copies the question with its evidence | Answering in the chart. The tool does not send questions or track answers |
| 6. Sign | Clinician | Nothing. It has no access to the EHR | Everything after the copy |

## What a hospital would have to decide

- Who reviews gaps: the clinician writing the note, or a documentation specialist.
- Which gap checks are on, and who approves the note wording. Both are set in the [hospital's config](hospitals.md).
- What happens when HL7 and FHIR disagree, and who corrects the source system.
- Where a copied note goes, and how it is marked as drafted with a tool.

No time saving is claimed. It has not been measured.
