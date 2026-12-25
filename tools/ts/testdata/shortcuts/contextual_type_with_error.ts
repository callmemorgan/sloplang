// the contextual type of a literal is an error each time it is asked for
type Deep<C, N extends any[]> = C extends { zz: 1 } ? 1 : N["length"] extends 1200 ? C : Deep<C, [...N, 0]>;
interface Box<T> { a: number; b: T extends string ? Deep<T, []> : T }
declare function f<T>(x: T, y: Box<T>): T;
f("x", { a: 1, b: "x" }); f("y", { a: 1, b: "y" });
declare const b1: Box<"z">; const b2: Box<"zz"> = { a: 1, b: "zz" };
let v: { x: Box<"q"> }["x"]["b"] = "q";
