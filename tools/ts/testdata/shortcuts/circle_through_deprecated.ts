// the same, and b is deprecated
interface P { a: number; /** @deprecated */ b?: typeof later }
const later = g({ a: 1, b: undefined });
declare function g<T extends P>(x: T): T["a"];
