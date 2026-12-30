"use client";
import { createContext, useCallback, useContext, useMemo, useState } from "react";
import type { Decision } from "@/lib";

type Store = Record<string, Record<string, Decision>>;
type Value = { all: Store; decide: (admission: string, sentence: string, d: Decision | null) => void };
const Context = createContext<Value | null>(null);

/** Review decisions live in memory only: they survive moving between patients and are gone on reload. */
export function Decisions({ children }: { children: React.ReactNode }) {
  const [all, setAll] = useState<Store>({});
  const decide = useCallback((admission: string, sentence: string, d: Decision | null) => {
    setAll((old) => {
      const mine = { ...old[admission] };
      if (d) mine[sentence] = d;
      else delete mine[sentence];
      return { ...old, [admission]: mine };
    });
  }, []);
  const value = useMemo(() => ({ all, decide }), [all, decide]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

const NONE: Record<string, Decision> = {};
export function useDecisions(admission: string) {
  const c = useContext(Context);
  if (!c) throw new Error("Decisions provider is missing");
  return {
    decisions: c.all[admission] ?? NONE,
    decide: (sentence: string, d: Decision | null) => c.decide(admission, sentence, d),
  };
}
