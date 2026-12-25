// inference reads a type whose index signature is still being worked out
declare let m: M;
m.a;
declare function f<T>(x: T): (n: number) => void;
type M = { a: (n: number) => void; [x: string]: typeof other };
const other = f({ a: (n) => { n.x; } } satisfies M);
const r: M = { a: (n) => { n.x; } };
