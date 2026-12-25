// inference needs the variance of types that contain each other
interface S<X, D> { b: D extends number ? S<X, 0> : S<[X], 0>; d: () => S<X, X>; p: 0; q: 0; r: 0; s: 0 }
interface T<X, D> { b: D extends number ? T<X, 0> : T<[X], 0>; d: () => T<X, X>; p: 0; q: 0; r: 0; s: 0 }
declare const g: <P>(x: S<P, 0>) => S<P, 0>;
declare function h<A>(f: (x: T<A, A>) => T<A, A>): (x: A) => A;
const first = h(g);
const second = h(g);
first(1).toFixed();
second(1).toFixed();
