#!/usr/bin/env node
/// <reference types="node" />
import fs, { type Stats as S, join } from "node:fs" with { type: "x" };
import type * as t from './types';
import legacy = require("legacy");
export * as ns from "./ns";
export { fs as default, type S };

/** A pair. @deprecated Use `Row`. */
export interface Pair<in out K extends string, V = K[]> extends Base<K>, Other {
  readonly key: K;
  value?: V;
  [index: number]: V | undefined;
  get size(): number;
  set size(value);
  <T>(this: void, ...rest: T[]): asserts this is Pair<K, V>;
  new (key: K): Pair<K, V>;
  method?<U>(x: U): x is NonNullable<U>;
}
type Deep<T> = T extends (infer U extends string)[] ? `${U}-${Uppercase<U>}` : { -readonly [P in keyof T as `get${P & string}`]+?: T[P] };
type Fn = abstract new (a: number, b?: string) => typeof import("./x", { with: { "a": "b" } }).y<string>;
type Tup = [first: number, second?: string, ...rest: boolean[]] | unique symbol | -1 | 10n;

declare module "ambient" { const x: number; export = x; }
declare global { var g: any }
namespace A.B.C { export let v = 1 }
const enum E { A = 1 << 2, "b", ['c'] = `d`.length }

@sealed @log({ level: 3 })
export abstract class Box<T> extends (class {})<T> implements I<T>, J {
  static #count = 0;
  declare readonly x: string;
  accessor y!: T;
  static { this.#count++; }
  constructor(private readonly z = 1, @inject() public w?: T) { super(); }
  protected abstract run(): Promise<void>;
  async *items<U>(this: Box<T>, { a, b: [c = 2, , ...d], ...e }: U) { yield* d; await c; }
  get v() { return #count in this && new.target }
  "quoted"() {}
  42 = 0x2A;
}

label: for (const [k, v] of Object.entries({ a: 1, async b() {}, get c() { return 1 }, [`d`]: 2, fs, ...ns })) {
  if (k === "a") continue label; else break;
}
for await (using r of rows) { }
for (let i = 0, n = 10; i < n; i++, n--) ;
for (var p in {}) { }
await using file = open(), other = null;
const f = async <T,>(x: T): Promise<T> => await x, g = (a, b = a) => ({ a, b }), h = async x => x ** 2 ** 3;
const value = a?.b?.[c]!.d?.<T>(1, ...xs) ?? (b as unknown as string satisfies string) || <number>d;
const text = `one ${`two ${three}` + 'fo\u{75}r\x21\'\
'} five` + tag<string>`a\u${1}b`;
const re = /[/\]]+(?<name>x)/giu.test("a") / 2 / 1_000.5e-3;
const pick = a < b > (c), less = a < b, shift = a >>> b >> c << 1, inst = Map<string, number>;
x ||= y &&= z ??= 1, x >>>= 2; delete a.b, void 0, typeof a, !~+-1;
\u0061bc.if = import.meta.url; import("./lazy").then(m => m.default);
try { throw new Error } catch { debugger } finally { }
switch (x) { case 1: case 2: do { x-- } while (x) default: }
function* gen(): Generator<number> { const got = yield; yield got }
export default function () { return function named() { "use strict" } }
