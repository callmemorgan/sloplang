// the same, and the parameter gets another type later
interface Box<T> { v: T; set(v: T): void }
declare function probe<U>(f: (a: { x?: Box<U> }) => void): U;
declare function make<T>(v: T): Box<T>;
declare function call<T>(f: (a: T) => void): T;
call(function F({ x = (probe(F), probe(F), probe(F), make(1)) }) {
  const y: never = probe(F);
});
