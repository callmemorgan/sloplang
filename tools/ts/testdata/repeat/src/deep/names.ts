import data from "../data.json";
import type { Tail } from "./cycle.ts";
export type Name = keyof typeof data | "none";
export const names: Name[] = ["first", "second"];
export const list = data.second.map((n) => n * 2);
export interface Head { tail?: Tail; name: Name }
