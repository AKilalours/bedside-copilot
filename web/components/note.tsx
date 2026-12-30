"use client";
import { useRef, useState } from "react";
import { type Decision, finalText, type Sentence } from "@/lib";
import type { Picked } from "./review";

const STATUS = { accepted: "Accepted", edited: "Edited", removed: "Removed", dismissed: "Dismissed" };
const label = (d: Decision, me: string) =>
  STATUS[d.status] + (d.by && d.by !== me ? ` by ${d.by}` : d.status === "edited" ? " by you" : "");

export function Note({ sentences, decisions, picked, me, decide, onPick }: {
  sentences: Sentence[]; decisions: Record<string, Decision>; picked: Picked | null;
  me: string;
  decide: (id: string, draft: string, d: Decision | null) => void; onPick: (s: Sentence) => void;
}) {
  const [active, setActive] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  const rows = useRef<(HTMLButtonElement | null)[]>([]);

  function go(i: number) {
    const to = Math.max(0, Math.min(sentences.length - 1, i));
    setActive(to);
    rows.current[to]?.focus();
    const s = sentences[to];
    if (s) onPick(s);
  }

  /** Record a decision and move to the next sentence that still needs one. */
  function settle(i: number, d: Decision) {
    const s = sentences[i];
    if (!s) return;
    decide(s.id, s.text, d);
    const open = (x: Sentence) => x.id !== s.id && !decisions[x.id];
    let next = sentences.findIndex((x, j) => j > i && open(x));
    if (next < 0) next = sentences.findIndex(open);
    const to = next < 0 ? i : next;
    go(to);
    if (to === i) requestAnimationFrame(() => rows.current[i]?.focus()); // the row may be replacing its editor
  }

  function key(e: React.KeyboardEvent, i: number) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const s = sentences[i];
    if (!s) return;
    const act: Record<string, () => void> = {
      ArrowDown: () => go(i + 1), ArrowUp: () => go(i - 1), Home: () => go(0), End: () => go(sentences.length - 1),
      a: () => settle(i, { status: "accepted" }), x: () => settle(i, { status: "removed" }),
      e: () => setEditing(s.id), u: () => decide(s.id, s.text, null),
    };
    const run = act[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (run) {
      e.preventDefault();
      run();
    }
  }

  return (
    <>
      <p className="keys" id="keys">
        In the note: <kbd>↑</kbd> <kbd>↓</kbd> move, <kbd>A</kbd> accept, <kbd>E</kbd> edit, <kbd>X</kbd> remove,{" "}
        <kbd>U</kbd> undo
      </p>
      <ol className="sentences" aria-describedby="keys">
        {sentences.map((s, i) => {
          const d = decisions[s.id];
          const heading = s.section !== sentences[i - 1]?.section;
          return (
            <li key={s.id} data-status={d?.status ?? "open"} data-picked={picked?.id === s.id || undefined}>
              {heading && <h3>{s.section}</h3>}
              {editing === s.id ? (
                <Editor text={finalText(s, d)}
                  onSave={(text) => {
                    setEditing(null);
                    settle(i, text === s.text ? { status: "accepted" } : { status: "edited", text });
                  }}
                  onCancel={() => {
                    setEditing(null);
                    requestAnimationFrame(() => rows.current[i]?.focus());
                  }} />
              ) : (
                <div className="row">
                  <button className="sentence" ref={(el) => { rows.current[i] = el; }} tabIndex={i === active ? 0 : -1}
                    aria-pressed={picked?.id === s.id} onKeyDown={(e) => key(e, i)}
                    onClick={() => { setActive(i); onPick(s); }}>
                    <span className="text">{finalText(s, d)}</span>
                    {s.disagreements.length > 0 && <span className="tag differs">Sources disagree</span>}
                    {s.gaps.length > 0 && <span className="tag differs">Documentation gap</span>}
                    {d && <span className={`tag ${d.status}`}>{label(d, me)}</span>}
                  </button>
                  {i === active && (
                    <span className="actions">
                      {d ? (
                        <button onClick={() => { decide(s.id, s.text, null); go(i); }}>Undo</button>
                      ) : (
                        <>
                          <button onClick={() => settle(i, { status: "accepted" })}>Accept</button>
                          <button onClick={() => setEditing(s.id)}>Edit</button>
                          <button onClick={() => settle(i, { status: "removed" })}>Remove</button>
                        </>
                      )}
                    </span>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </>
  );
}

function Editor({ text, onSave, onCancel }: { text: string; onSave: (t: string) => void; onCancel: () => void }) {
  const [value, setValue] = useState(text);
  const clean = value.trim();
  return (
    <div className="editor">
      <textarea aria-label="Edit sentence" autoFocus rows={3} value={value} onChange={(e) => setValue(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") onCancel();
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            if (clean) onSave(clean);
          }
        }} />
      <p>
        <button onClick={() => onSave(clean)} disabled={!clean}>Save edit</button>
        <button onClick={onCancel}>Cancel</button>
        <span>Your wording is not checked against the sources.</span>
      </p>
    </div>
  );
}
