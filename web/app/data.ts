import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Admission, Hospital, Listed } from "@/lib";

const read = (name: string) => JSON.parse(readFileSync(join(process.cwd(), "data", `${name}.json`), "utf8"));
export const list = (): Listed[] => read("index");
export const admission = (id: string): Admission => read(id);
export const hospital = (): Hospital => read("hospital");
