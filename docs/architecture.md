# Architecture

Patient records are turned into files once, before anyone opens the screen. The same screen is then built two ways: a demo that saves
nothing and a local server that does.

```mermaid
flowchart TB
  subgraph IN["Input, one folder per admission"]
    HL7["HL7 v2 messages"]
    FHIR["FHIR R4 bundle"]
  end
  CFG["hospitals/NAME.yaml<br>layout, codes, sections,<br>wording, checks"]
  subgraph BUILD["Build step: bedside/ui_export.py"]
    PH["hl7.py"]
    PF["fhir.py"]
    REC["reconcile.py<br>disagreements"]
    DR["template_draft.py<br>placeholder notes"]
    GAP["gaps.py + query_check.py<br>gaps and neutral questions"]
  end
  JSON["web/data<br>one JSON file per admission,<br>with every source"]
  subgraph DEMO["Static demo, nothing saved"]
    OUT["web/out"]
    B1["Browser<br>decisions in memory"]
  end
  subgraph LOCAL["Local server, 127.0.0.1 only"]
    SRV["server/app.py<br>sign-in and API"]
    B2["Browser"]
    DB[("SQLite<br>people, sessions,<br>audit log")]
  end
  HL7 --> PH
  FHIR --> PF
  CFG --> BUILD
  PH -- "Stay" --> REC
  PF -- "Stay" --> REC
  REC --> DR
  PH & PF -- "Stay" --> GAP
  DR --> JSON
  GAP --> JSON
  JSON -- "next build" --> OUT
  OUT -- "pages" --> B1
  JSON -- "next build, saving on" --> SRV
  SRV -- "pages" --> B2
  B2 -- "decisions" --> SRV
  SRV -- "appends" --> DB
```

`Stay` is one shared shape for an admission (`bedside/model.py`). Every value in it keeps a pointer to the HL7 segment or FHIR resource it came from.

## Choices and what they cost

| Choice | Why | Cost |
|---|---|---|
| HL7 and FHIR become the same `Stay` | Drafting, gaps and the screen do not care where a value came from | Anything `Stay` has no field for is dropped |
| Work is done before the screen opens | The demo needs no server, and a page cannot trigger new processing | New data needs a rebuild. There is no live feed |
| Fixed rules for gaps, no model | Same input, same flags, and each one can be explained | Finds only the kinds of gap written into the rules |
| One config file per hospital | Differences it covers need no code | Differences it does not cover do. See [hospitals.md](hospitals.md) |
| The audit log is the only record of decisions | What is shown and what is logged cannot disagree | The file grows and nothing trims it |
| SQLite on one computer | No database to run | One computer only |

## Not in the picture

- **The SMART on FHIR sandbox reader** (`bedside/smart.py`, `bedside/sandbox.py`) uses the same `fhir.py` against a public test server. It
  is a separate command and does not feed the screen.
- **The drafting step with a model** is not built. It would replace `template_draft.py`.
- **Scoring** (`evals/`) runs the same readers and rules. Product code never opens the answer keys.

More: [integration.md](integration.md), [gaps.md](gaps.md), [server.md](server.md), [workflow.md](workflow.md).
