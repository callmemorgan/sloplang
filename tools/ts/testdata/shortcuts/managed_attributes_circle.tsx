// the managed type depends on something being computed
declare global { namespace JSX {
  interface Element { e: 1 }
  interface ElementChildrenAttribute { children: {} }
  interface IntrinsicElements { div: { id?: string; k?: number; children?: any }; a: { id: typeof first } }
  type LibraryManagedAttributes<C, P> = C extends new (p: infer Q) => infer R ? { [K in keyof Q]: Q[K] } & { zz: typeof later } : never;
} }
const first = <div id="1" zz={1}><div zz={2} /><div zz="3" /><div zz={first} /><div zz={later} /></div>;
const later = [<div zz={1} />, <div zz="" />, <a id={first} zz={1} />, <a id={1} zz={1} />].length;
export const x: never = first; export const y: never = later;
export function F(p: { a: number }) { return <div zz={p.a}>{[1, 2, 3].map(n => <div zz={n} k={n} id={n} />)}</div>; }
export const q = <F a="x" />; export const q2 = <F a={1} b />;
