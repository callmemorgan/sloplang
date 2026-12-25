// only the search for deprecated properties asks for the managed type of these elements
export {};
declare global { namespace JSX {
  interface Element { e: 1 }
  interface IntrinsicElements { div: { id?: string; f?: (e: number) => void }; span: { id?: string } }
  type Deep<C, N extends any[]> = C extends { zz: 1 } ? 1 : N["length"] extends 1200 ? C : Deep<C, [...N, 0]>;
  type LibraryManagedAttributes<C, P> = C extends (new (p: any) => any) ? Deep<P, []> : never;
} }
declare const s: string;
const f = <span id={s} />;
const g = <span id={s} />;
const h = <span />;
