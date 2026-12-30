export type Sentence = { id: string; section: string; text: string; sources: string[]; disagreements: number[]; gaps: number[] };
export type Source = { ref: string; system: "FHIR" | "HL7 v2"; title: string; fields: [string, string][]; raw: string };
export type TimelineEvent = {
  id: string; day: string; date: string; time: string; text: string; sources: string[]; level: "" | "high" | "low";
  kind: "stay" | "diagnosis" | "result" | "medicine" | "procedure";
};
export type Difference = {
  label: string; item: string; hl7: string | null; fhir: string | null; time: string | null; sources: string[];
};
export type Gap = {
  title: string; intro: string | null; question: string | null; sources: string[];
  evidence: { text: string; time: string; sources: string[] }[];
};
export type NoteKind = "discharge" | "progress";
export type Hospital = { id: string; name: string; notes: Record<NoteKind, string>; checksOff: number };
export type Admission = {
  id: string; name: string; age: number; sex: string; birthDate: string; mrn: string; attending: string; reason: string;
  unit: string; admitted: string; discharged: string | null; progressAsOf: string; timeline: TimelineEvent[];
  differences: Difference[]; gaps: Gap[]; notes: Record<NoteKind, Sentence[]>; sources: Record<string, Source>;
};
export type Listed = Pick<Admission, "id" | "name" | "age" | "sex" | "reason" | "admitted">;
export type Decision = { status: "accepted" | "edited" | "removed" | "dismissed"; text?: string | null; by?: string };
export type HistoryEntry = {
  seq: number; at: string; name: string; action: string; item: string | null; before_text: string | null;
  after_text: string | null;
};

export const finalText = (s: Sentence, d?: Decision) => (d?.status === "edited" ? (d.text ?? s.text) : s.text);

/** Text of the note with only what the clinician accepted or edited. */
export function reviewedNote(sentences: Sentence[], decisions: Record<string, Decision>): string {
  const lines: string[] = [];
  let section = "";
  for (const s of sentences) {
    const d = decisions[s.id];
    if (!d || d.status === "removed") continue;
    if (s.section !== section) {
      lines.push(section ? `\n${s.section}` : s.section);
      section = s.section;
    }
    lines.push(finalText(s, d));
  }
  return lines.join("\n");
}

/** The question to the clinician as plain text, with the evidence and where each piece is recorded. */
export function queryText(g: Gap, sources: Record<string, Source>): string {
  const lines = g.evidence.map((e) => {
    const where = e.sources.map((r) => (sources[r] ? `${sources[r].system} ${sources[r].title}` : r)).join("; ");
    return `- ${e.text} (${e.time}; ${where})`;
  });
  return [g.intro, ...lines, "", g.question].join("\n");
}
