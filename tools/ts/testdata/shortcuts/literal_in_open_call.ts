// an object literal in a call that is being resolved
type Deep<C, N extends any[]> = C extends { zz: 1 } ? 1 : N["length"] extends 1200 ? C : Deep<C, [...N, 0]>;
declare function f<T>(x: T, y: { a: number } & Deep<T, []>): T;
f({ b: 1 }, { a: 1, b: 2 }); f({ b: 1 }, { a: 1, b: 2 });
interface P { a: number; /** @deprecated */ b?: typeof later }
const later = g({ a: 1, b: undefined }); declare function g<T extends P>(x: T): T["a"];
const o: P = { a: 1, b: later }; const o2: { x: P }[] = [{ x: { a: 1, b: 1 } }, { x: { a: "", b: later } }];
class K { m = { a: this.m, b: this.n } as P; n = h({ a: this.m, b: 1 }); } declare function h<T>(x: { a: T; b?: number }): T;
function r() { return s({ a: r, b: () => r() }); } function s<T>(x: { a?: T; b: () => T }): T { return x.b(); }
