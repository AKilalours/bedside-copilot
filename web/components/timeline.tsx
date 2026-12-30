import type { TimelineEvent } from "@/lib";

const KIND = { stay: "Stay", diagnosis: "Diagnosis", result: "Result", medicine: "Medicine", procedure: "Procedure" };

export function Timeline({ events, shown, picked, onPick }: {
  events: TimelineEvent[]; shown: Set<string>; picked?: string; onPick: (e: TimelineEvent) => void;
}) {
  const days: [string, TimelineEvent[]][] = [];
  for (const e of events) {
    const last = days.at(-1);
    if (last && last[0] === e.day) last[1].push(e);
    else days.push([e.day, [e]]);
  }
  return (
    <section className="timeline" aria-labelledby="timeline-title">
      <h2 id="timeline-title">Timeline</h2>
      {days.map(([day, rows]) => (
        <div key={day}>
          <h3>{day}<span>{rows[0]?.date}</span></h3>
          <ol>
            {rows.map((e) => (
              <li key={e.id}>
                <button className={e.kind} aria-pressed={picked === e.id} onClick={() => onPick(e)}
                  data-linked={picked !== e.id && e.sources.some((r) => shown.has(r)) || undefined}>
                  <time>{e.time}</time>
                  <span>
                    <span className="hidden">{KIND[e.kind]}: </span>{e.text}
                    {e.level && <b className="level">{e.level}</b>}
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </section>
  );
}
