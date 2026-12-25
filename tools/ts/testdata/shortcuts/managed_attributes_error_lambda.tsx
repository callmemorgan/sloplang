// each lambda needs it. only the search for deprecated properties asks for the managed type of a plain element
export {};
declare global { namespace JSX {
  interface Element { e: 1 }
  interface IntrinsicElements { div: { id?: string; f?: (e: number) => void }; span: { id?: string } }
  type Deep<C, N extends any[]> = C extends { zz: 1 } ? 1 : N["length"] extends 1200 ? C : Deep<C, [...N, 0]>;
  type LibraryManagedAttributes<C, P> = C extends (new (p: any) => any) ? Deep<P, []> : never;
} }
const b = <div id="1" f={e => e.x} />;
const c = <div id="1" f={e => e.x} />;
const d = <div id="1" f={e => e.x} />;
const e = <div id="1" f={e => e.x} />;
const f = <span id="1" />;
const g = <span id="1" />;
const h = <span id="1" />;
const i = <span id="1" />;
