"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { Decision, HistoryEntry } from "@/lib";

/** Set when building for the local server. The static demo has nothing to save to. */
export const SAVING = process.env.NEXT_PUBLIC_SAVING === "on";

type Saved = Omit<Decision, "status"> & { status: Decision["status"] | "open"; version: number };
type Shown = Record<string, Decision>;
type Info = { ready: boolean; waiting: number; problem: string; saves: number };
type Value = {
  all: Record<string, Shown>; info: Record<string, Info>; me: string;
  load: (admission: string) => void;
  decide: (admission: string, item: string, draft: string, d: Decision | null) => void;
};
const Context = createContext<Value | null>(null);
const START: Info = { ready: !SAVING, waiting: 0, problem: "", saves: 0 };
const SIGNED_OUT = "You are signed out. Your last change was not saved.";

const api = (path: string, method = "GET", body?: unknown) => fetch(`/api${path}`, {
  method, keepalive: method !== "GET", headers: body ? { "Content-Type": "application/json" } : undefined,
  body: body ? JSON.stringify(body) : undefined,
});

/** Without a server, decisions live in memory only and are gone on reload. With one, the server is the record: a change
 * shows at once and is taken back if the server does not accept it. Nothing is kept in browser storage. */
export function Decisions({ children }: { children: React.ReactNode }) {
  const [all, setAll] = useState<Record<string, Shown>>({});
  const [info, setInfo] = useState<Record<string, Info>>({});
  const [me, setMe] = useState("");
  const saved = useRef<Record<string, Record<string, Saved>>>({});
  const queues = useRef<Record<string, Promise<void>>>({}); // one per item, so its changes arrive in order

  const show = useCallback((admission: string, item: string, d: Decision | null) => setAll((old) => {
    const mine = { ...old[admission] };
    if (d) mine[item] = d;
    else delete mine[item];
    return { ...old, [admission]: mine };
  }), []);
  const note = useCallback((admission: string, change: (i: Info) => Partial<Info>) => setInfo((old) => {
    const now = old[admission] ?? START;
    return { ...old, [admission]: { ...now, ...change(now) } };
  }), []);

  useEffect(() => {
    if (SAVING) api("/me").then(async (r) => { if (r.ok) setMe((await r.json()).name); }, () => {});
  }, []);

  const load = useCallback(async (admission: string) => {
    if (!SAVING) return;
    note(admission, () => ({ ready: false, problem: "" }));
    await Promise.all(Object.entries(queues.current).filter(([k]) => k.startsWith(`${admission}/`)).map(([, p]) => p));
    try {
      const r = await api(`/admissions/${admission}/decisions`);
      if (!r.ok) throw new Error();
      const got: Record<string, Saved> = await r.json();
      saved.current[admission] = got;
      const shown = Object.entries(got).filter((x): x is [string, Saved & Decision] => x[1].status !== "open");
      setAll((old) => ({ ...old, [admission]: Object.fromEntries(shown) }));
      note(admission, () => ({ ready: true }));
    } catch {
      note(admission, () => ({ problem: "Saved decisions could not be loaded. Reload the page to try again." }));
    }
  }, [note]);

  const decide = useCallback((admission: string, item: string, draft: string, d: Decision | null) => {
    show(admission, item, d);
    if (!SAVING) return;
    note(admission, (i) => ({ waiting: i.waiting + 1, problem: "" }));
    const key = `${admission}/${item}`;

    async function save() {
      const mine = (saved.current[admission] ??= {});
      let problem = "";
      try {
        const r = await api(`/admissions/${admission}/decisions/${item}`, "PUT",
          { status: d?.status ?? "open", text: d?.text ?? null, shown: draft, version: mine[item]?.version ?? 0 });
        if (r.ok) mine[item] = await r.json();
        else if (r.status === 409) {
          const { current } = await r.json();
          if (current) mine[item] = current;
          else delete mine[item];
          problem = `${current?.by ?? "Someone"} changed this first. Their version is now shown.`;
        } else if (r.status === 412) problem = "This page is out of date. Reload it before going on.";
        else problem = r.status === 401 ? SIGNED_OUT : "Not saved. Try again.";
      } catch {
        problem = "Not saved: the server cannot be reached.";
      }
      const now = mine[item];
      if (problem || now?.status !== "open") {
        show(admission, item, now && now.status !== "open" ? { ...now, status: now.status } : null);
      }
      note(admission, (i) => ({ waiting: i.waiting - 1, problem: problem || i.problem, saves: i.saves + 1 }));
    }
    queues.current[key] = (queues.current[key] ?? Promise.resolve()).then(save);
  }, [note, show]);

  const value = useMemo(() => ({ all, info, me, load, decide }), [all, info, me, load, decide]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

function useStore() {
  const c = useContext(Context);
  if (!c) throw new Error("Decisions provider is missing");
  return c;
}

const NONE: Shown = {};
export function useDecisions(admission: string) {
  const c = useStore();
  const info = c.info[admission] ?? START;
  return {
    ...info, me: c.me, load: c.load, decisions: c.all[admission] ?? NONE,
    /** `draft` is the text as drafted, so the server can refuse a page that is out of date. */
    decide: (item: string, draft: string, d: Decision | null) => { if (info.ready) c.decide(admission, item, draft, d); },
  };
}

/** Tell the server a note is about to be copied. False if it could not be recorded. */
export async function recordCopy(admission: string, kind: string): Promise<boolean> {
  if (!SAVING) return true;
  try {
    return (await api(`/admissions/${admission}/copied`, "POST", { note: kind })).ok;
  } catch {
    return false;
  }
}

/** Says on every page whether decisions are kept, and by whom. */
export function Mode() {
  const { me } = useStore();
  const [failed, setFailed] = useState(false);
  if (!SAVING) return <p className="mode">Demo: decisions are not saved and are gone on reload.</p>;
  async function leave() {
    try {
      const r = await api("/sign-out", "POST");
      if (!r.ok && r.status !== 401) throw new Error();
      window.location.assign("/sign-in");
    } catch {
      setFailed(true);
    }
  }
  return (
    <p className="mode">
      {me && <span>Signed in as {me}</span>}
      <button onClick={leave}>Sign out</button>
      {failed && <span role="alert">Could not sign out.</span>}
    </p>
  );
}

export function SaveState({ admission }: { admission: string }) {
  const { ready, waiting, problem } = useDecisions(admission);
  if (!SAVING) return null;
  if (problem) {
    return <p role="alert" className="problem">{problem} {problem === SIGNED_OUT && <a href="/sign-in">Sign in</a>}</p>;
  }
  return <p className="saved">{!ready ? "Loading saved decisions" : waiting ? "Saving" : "All changes saved"}</p>;
}

const show = (text: string | null) => (text === null ? "(removed)" : `“${text}”`);

export function History({ admission }: { admission: string }) {
  const { saves } = useDecisions(admission);
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<HistoryEntry[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!open) return;
    let current = true;
    api(`/admissions/${admission}/history`).then((r) => (r.ok ? r.json() : Promise.reject())).then(
      (got) => { if (current) { setRows(got); setFailed(false); } }, () => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [open, saves, admission]);
  if (!SAVING) return null;
  return (
    <details className="history" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>History</summary>
      {failed && <p role="alert">The history could not be loaded.</p>}
      <ol>
        {rows?.map((r) => (
          <li key={r.seq}>
            <strong>{r.name}</strong> {r.action} <time dateTime={r.at}>{new Date(r.at).toLocaleString()}</time>
            {r.before_text !== r.after_text && <p>{show(r.before_text)} → {show(r.after_text)}</p>}
            {r.before_text === r.after_text && r.before_text && <p>{show(r.before_text)}</p>}
          </li>
        ))}
      </ol>
    </details>
  );
}
