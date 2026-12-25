// the only thing that leads round the circle is the type wanted for b
interface P { a: number; b?: typeof later }
const later = g({ a: 1, b: undefined });
declare function g<T extends P>(x: T): T["a"];
