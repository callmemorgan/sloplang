import type { Shape } from "./shapes.ts";
declare module "./shapes.ts" { interface Shape { tag?: "a" | "b" } }
export const tagged = (s: Shape) => s.tag ?? "c";
