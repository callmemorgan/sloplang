// the managed type of each element depends on the element's own signature
export {};
declare global { namespace JSX {
  interface Element { e: 1 }
  interface IntrinsicElements { div: { id?: string; f?: (e: number) => void }; span: { id?: string } }
  type Deep<C> = C extends new (...a: infer A) => infer R ? [Deep<(...a: [A]) => R>] : never;
  type LibraryManagedAttributes<C, P> = Deep<C> extends infer Z ? P : never;
} }
const a = <div id="1" />;
const b = <div id="1" f={e => e.x} />;
const c = <div id="1" f={e => e.x} />;
const d = <div id="1" f={e => e.x} />;
const e = <div id="1" f={e => e.x} />;
const f = <span id="1" />;
const g = <span id="1" />;
const h = <span id="1" />;
const i = <span id="1" />;
