import { names, type Head, type Name } from "./names.ts";
export interface Tail { head: Head; more: Tail[] }
export function walk(t: Tail): Name { return t.more.length ? walk(t.more[0]!) : t.head.name; }
export const first = names[0];
