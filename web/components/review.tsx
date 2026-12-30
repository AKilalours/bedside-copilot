"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { type Admission, type Hospital, type Listed, type NoteKind, reviewedNote } from "@/lib";
import { History, Mode, recordCopy, SaveState, useDecisions } from "./decisions";
import { Note } from "./note";
import { SourcePanel } from "./source-panel";
import { Timeline } from "./timeline";

const NOTES: NoteKind[] = ["discharge", "progress"];

export type Picked = { id: string; label: string; sources: string[]; disagreements: number[]; gaps: number[] };

export function Review({ a, patients, hospital }: { a: Admission; patients: Listed[]; hospital: Hospital }) {
  const router = useRouter();
  const [kind, setKind] = useState<NoteKind>("discharge");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [message, setMessage] = useState("");
  const { decisions, decide, load, me, ready, waiting, problem } = useDecisions(a.id);
  useEffect(() => { load(a.id); }, [load, a.id]);
  const note = a.notes[kind];
  const done = note.filter((s) => decisions[s.id]).length;
  // One Encounter record covers the whole stay, so it does not single out a timeline entry.
  const shown = useMemo(() => new Set(picked?.sources.filter((r) => !r.startsWith("Encounter/"))), [picked]);

  async function copy() {
    if (!(await recordCopy(a.id, kind))) return setMessage("Not copied: it could not be recorded.");
    try {
      await navigator.clipboard.writeText(reviewedNote(note, decisions));
      setMessage("Reviewed note copied.");
    } catch {
      setMessage("The browser blocked copying.");
    }
  }

  function tabKey(e: React.KeyboardEvent) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const next = kind === "discharge" ? "progress" : "discharge";
    openNote(next);
    document.getElementById(`tab-${next}`)?.focus();
  }

  function openNote(next: NoteKind) {
    setKind(next);
    setPicked(null);
    setMessage("");
  }

  return (
    <div className="screen">
      <a className="skip" href="#note">Skip to the note</a>
      <header>
        <Link href="/" className="brand" prefetch={false}>Bedside Copilot</Link>
        <span className="hospital">{hospital.name}</span>
        <label>
          <span>Sample patient</span>
          <select value={a.id} onChange={(e) => router.push(`/${e.target.value}/`)}>
            {patients.map((p) => <option key={p.id} value={p.id}>{p.name}, {p.age}: {p.reason}</option>)}
          </select>
        </label>
        <Mode />
      </header>

      <main>
        <section className="who" aria-label="Patient">
          <h1>{a.name}</h1>
          <dl>
            <div><dt>Age and sex</dt><dd>{a.age}, {a.sex}</dd></div>
            <div><dt>Born</dt><dd>{a.birthDate}</dd></div>
            <div><dt>Record</dt><dd>{a.mrn}</dd></div>
            <div><dt>Admitted</dt><dd>{a.admitted}</dd></div>
            <div><dt>Discharged</dt><dd>{a.discharged ?? "Still admitted"}</dd></div>
            <div><dt>Attending</dt><dd>{a.attending}</dd></div>
          </dl>
        </section>

        <div className="columns">
          <Timeline events={a.timeline} shown={shown} picked={picked?.id}
            onPick={(e) => setPicked({ id: e.id, label: e.text, sources: e.sources, disagreements: [], gaps: [] })} />

          <section className="paper" id="note" tabIndex={-1} aria-labelledby="note-title">
            <h2 id="note-title" className="hidden">Draft note</h2>
            <div className="bar">
              <div role="tablist" aria-label="Note type" onKeyDown={tabKey}>
                {NOTES.map((k) => (
                  <button key={k} id={`tab-${k}`} role="tab" aria-selected={kind === k} aria-controls="note-body"
                    tabIndex={kind === k ? 0 : -1} onClick={() => openNote(k)}>{hospital.notes[k]}</button>
                ))}
              </div>
              <p className="progress">{done} of {note.length} reviewed</p>
              <button className="copy" onClick={copy} disabled={done < note.length || !ready || waiting > 0 || !!problem}>Copy reviewed note</button>
            </div>
            <SaveState admission={a.id} />
            <p className="notice">
              Placeholder draft made from fixed templates.
              {kind === "progress" && ` Uses only data recorded by ${a.progressAsOf}.`}
            </p>
            <div id="note-body" role="tabpanel" aria-labelledby={`tab-${kind}`}>
              <Note key={kind} sentences={note} decisions={decisions} picked={picked} me={me} decide={decide}
                onPick={(s) => setPicked({ id: s.id, label: s.text, sources: s.sources, disagreements: s.disagreements,
                  gaps: s.gaps })} />
            </div>
            <p role="status" className="status">{message}</p>
            <History admission={a.id} />
          </section>

          <SourcePanel a={a} checksOff={hospital.checksOff} picked={picked} onClose={() => setPicked(null)}
            onPick={(d, i) => setPicked({ id: `x${i}`, label: d.label, sources: d.sources, disagreements: [i], gaps: [] })}
            onPickGap={(g, i) => setPicked({ id: `g${i}`, label: g.title, sources: g.sources, disagreements: [], gaps: [i] })} />
        </div>
      </main>
    </div>
  );
}
