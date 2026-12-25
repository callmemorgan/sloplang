// values that are no fresh literals in places that can change
enum E { A, B } enum F { A = "a".length, B = 2 } enum G { X = "x".length } declare const u: unique symbol; const s = Symbol();
declare function id<T>(x: T): T; declare function lit<T extends string>(x: T): T; declare function arr<T extends string>(x: T[]): T;
const k = "k"; const k2 = "k" as const; declare const kk: "k"; const e = E.A; const f = F.A; const g = G.X; const ue = Math.random() ? E.A : E.B; let le = E.A;
const o = { k, k2, kk, e, f, g, ue, le, u, s, a: E.A, b: F.A, c: G.X, d: E.B as E.B, n: null, v: undefined, x: 1n, y: -1, z: `a${1}`, w: `a${1}` as const, t: true, h: !0 };
export const c1: never = o; const o2 = { ...o } as const; export const c2: never = o2;
const l = [k, k2, kk, e, u, s]; export const c3: never = l; const l2 = [f, g]; export const c4: never = l2; const l3 = [F.A, G.X, F.B]; export const c5: never = l3;
const o3 = { k: id(k), a: lit(k), b: lit("b"), c: arr([k, "x"]), d: arr([kk, k2]) }; export const c6: never = o3;
class C { a = k; b = k2; c = kk; readonly d = k; e = E.A; f = F.A; g = G.X; static h = u; static readonly i = u; j = s; l = [k, 1] } export const c7: never = new C()[Math.random() ? "a" : "l"]; export const c8: C = { }; 
export const c9: never = [C.h, C.i, new C().e, new C().f, new C().g, new C().j, new C().d] as const;
const typed: { a: "k" | "j"; b: E; c: typeof u; d: F.A; e: ("k" | "j")[] } = { a: k, b: e, c: u, d: f, e: [k, kk, "z"] };
