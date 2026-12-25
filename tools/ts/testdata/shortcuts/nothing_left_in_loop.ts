// both kinds have returned, so s has no property kind in the loop
type Shape = { kind: "circle"; r: number } | { kind: "square"; w: number };
declare const debug: boolean; declare const verbose: boolean; declare function log(x: unknown): void;
export function area(s: Shape, all: Shape[]): number {
  if (s.kind === "circle") return s.r;
  if (s.kind === "square") return s.w;
  for (const other of all) {
    if ((debug || verbose) && s.kind !== other.kind) log(other);
  }
  return 0;
}
