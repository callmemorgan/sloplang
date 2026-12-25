// inference sees a parameter before its pattern has a type
interface Box<T> { v: T; set(v: T): void }
declare function call<T>(v: T, f: (a: { x?: any }, b: Box<T>) => void): void;
declare function probe<U>(f: (a: any, b: Box<U>) => void): U;
call(1, function F({ x = [probe(F), probe(F), probe(F)] }, b) {
  const y: never = probe(F);
});
