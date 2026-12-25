// the same with values of type any
interface P { a: number; /** @deprecated */ b?: typeof later }
const later = g({ a: s, b: s });
declare function g<T extends P>(x: T): T["a"]; declare const s: any;
