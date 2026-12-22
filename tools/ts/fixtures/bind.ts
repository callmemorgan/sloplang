// Scopes, symbols and control flow.
export function loops(list: number[], limit?: number) {
  outer: for (let i = 0; i < list.length; i++) {
    for (const x of list) {
      if (x === limit) continue outer;
      if (x > 9) break outer;
    }
    unused: do { i += 1; } while (i < 3 && list[i]);
  }
  while (true) { if (list.pop()) break; list.push(1); list[0] = 2; }
  for (var key in list) { [list[0], limit = 4] = [1, 2]; }
  for (const x of list) { if (x) break; key = x, assertAll(x), x; }
  return key;
  var late = 1;
  late++;
}
export default function choose(this: { n: string }, v: string | number | null) {
  switch (typeof v) {
    case "string":
    case "number": v = null;
    default: return this.n;
  }
}
async function guarded(job?: { run?(x: number): Promise<void>; more: { list: string[] } }) {
  try {
    await job?.run?.(1);
    if (!(job?.more.list[0] ?? false) || job!.more) return 1;
    throw job;
  } catch ({ message = "none", ...rest }) {
    job ||= undefined;
    return (rest, message);
  } finally {
    console.log(job instanceof Object ? job : "in" in {});
  }
}
class Shape<T> {
  static #count = 0;
  #count = 1;
  static { if (this.#count) { this.#count = 2; } }
  accessor size = 1;
  constructor(public name: string, private readonly tag?: T) { if (!name) return; this.name = name; }
  get area() { return this.#count; }
  set area(v) { this.#count = v; }
  ["quoted"]?(): this;
  [Symbol.iterator]() { return (() => { return this; })(); }
  static prototype = 1;
  [-1] = 2;
  twin = 1; twin() {} get twin() { return 1; } pair() {} pair = 1;
}
const named = function self({ a: [b = 1] = [] }: any) { return self; };
named.extra = 1;
named["other"] = 2;
named[Math.random()] = 3;
function tagged() {}
tagged.inner = () => {};
tagged.inner.deep = 1;
namespace tagged { export const one = 1; const enum Hidden { a } }
export namespace Only { const enum E { a = 1 } export { E as F }; import Q = E; }
export namespace Types { export interface I { of: this; } export type K = keyof I; }
enum Color { red, green = "g" } enum Color { blue = 3 }
type Item<T> = T extends (infer U)[] ? U : T extends { [k in keyof T]: infer V } ? V : never;
type Fns = { (a: 1): void; new (b: 2): Fns; [k: string]: unknown; get x(): 1; set x(v) };
let once = 1; let once = 2; var twice; function twice() {}
interface Color {} class Color {}
let eval = arguments;
label: function inside() { let package = 1; class Strict { of(let) { delete let; } #constructor; } }
const object = { once, 'a b': 1, async m() { yield: 1; }, get g() { return 1; }, [once]: 2 };
export { once as renamed, named as default };
export * from "x"; export * as all from "y"; import d, * as ns from "z"; import { p as q } from "w";
