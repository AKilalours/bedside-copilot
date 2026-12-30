import type { Admission, Difference } from "@/lib";
import type { Picked } from "./review";

export function SourcePanel({ a, picked, onPick, onClose }: {
  a: Admission; picked: Picked | null; onPick: (d: Difference, i: number) => void;
  onClose: () => void;
}) {
  return (
    <aside className="side">
      <section className="sources" data-open={picked ? true : undefined} aria-labelledby="source-title" aria-live="polite">
        {picked && <button className="close" onClick={onClose}>Close</button>}
        <h2 id="source-title">Source</h2>
        {!picked && <p className="empty">Select a sentence or a timeline entry to see the record behind it.</p>}
        {picked && <p className="quote">{picked.label}</p>}
        {picked?.sources.map((ref) => {
          const s = a.sources[ref];
          return s && (
            <article key={ref} className="source">
              <h3><span className="system">{s.system}</span>{s.title}</h3>
              <dl>{s.fields.map(([k, v], i) => <div key={i}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
              <details>
                <summary>Original record</summary>
                <pre tabIndex={0} aria-label={`Original ${s.title}`}>{s.raw}</pre>
              </details>
            </article>
          );
        })}
      </section>

      <section aria-labelledby="differences-title">
        <h2 id="differences-title">HL7 and FHIR disagree</h2>
        {a.differences.length === 0 && <p className="empty">No differences found for this stay.</p>}
        {a.differences.map((d, i) => (
          <button key={i} className="difference" aria-pressed={picked?.id === `x${i}`} onClick={() => onPick(d, i)}
            data-linked={picked?.disagreements.includes(i) || undefined}>
            <strong>{d.label}{d.item && `: ${d.item}`}</strong>
            {d.time && <span>{d.time}</span>}
            <span>HL7: {d.hl7 ?? "not sent"}</span>
            <span>FHIR: {d.fhir ?? "not present"}</span>
          </button>
        ))}
      </section>

      <section aria-labelledby="gaps-title">
        <h2 id="gaps-title">Documentation gaps</h2>
        <p className="empty">Not built yet. Nothing has been checked for this patient.</p>
      </section>
    </aside>
  );
}
