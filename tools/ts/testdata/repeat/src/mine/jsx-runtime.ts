export namespace JSX {
  export interface Element { readonly kind: string; readonly children: readonly unknown[] }
  export interface IntrinsicElements { box: { width?: number; label: string }; text: { children?: unknown } }
  export interface ElementChildrenAttribute { children: unknown }
}
export function jsx(kind: string, props: { children?: unknown }): JSX.Element { return { kind, children: [props.children] }; }
export const jsxs = jsx;
export const Fragment = "";
