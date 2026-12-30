"use client";
import { useRef, useState } from "react";
import { type Admission, type Gap, queryText } from "@/lib";
import { useDecisions } from "./decisions";
import type { Picked } from "./review";

export function Gaps({ a, checksOff, picked, onPick }: {
  a: Admission; checksOff: number; picked: Picked | null; onPick: (g: Gap, i: number) => void;
}) {
  return (
    <section aria-labelledby="gaps-title">
      <h2 id="gaps-title">Documentation gaps</h2>
      {a.gaps.length === 0 && <p className="empty">No gaps found by these checks.</p>}
      {a.gaps.map((g, i) => (
        <Card key={i} id={`gap-${i}`} a={a} g={g} linked={!!picked?.gaps.includes(i)} onPick={() => onPick(g, i)} />
      ))}
      <p className="empty">Fixed rules, not a complete check of the record.
        {checksOff > 0 && ` This hospital has turned off ${checksOff} of the checks.`}</p>
    </section>
  );
}

function Card({ id, a, g, linked, onPick }: {
  id: string; a: Admission; g: Gap; linked: boolean; onPick: () => void;
}) {
  const { decisions, decide } = useDecisions(a.id);
  const [message, setMessage] = useState("");
  const toggle = useRef<HTMLButtonElement>(null);
  const dismissed = !!decisions[id];

  async function copy() {
    try {
      await navigator.clipboard.writeText(queryText(g, a.sources));
      setMessage("Copied");
    } catch {
      setMessage("The browser blocked copying");
    }
  }

  function flip() {
    decide(id, g.title, dismissed ? null : { status: "dismissed" });
    setMessage("");
    requestAnimationFrame(() => toggle.current?.focus());
  }

  return (
    <article className="gap" data-linked={linked || undefined}>
      <h3><button onClick={onPick}>{g.title}</button></h3>
      {!dismissed && (
        <>
          <p>{g.intro}</p>
          <ul>{g.evidence.map((e, i) => <li key={i}>{e.text} <time>{e.time}</time></li>)}</ul>
          <p className="ask">{g.question ?? "No question drafted: it did not pass the non-leading check."}</p>
        </>
      )}
      <div className="actions">
        {!dismissed && g.question && <button onClick={copy}>Copy question</button>}
        <button ref={toggle} onClick={flip}>{dismissed ? "Show again" : "Dismiss"}</button>
        <span role="status">{message}</span>
      </div>
    </article>
  );
}
