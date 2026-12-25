// inference reads a class whose members are still being worked out
class Signal<T> { constructor(public value: T) {} listeners: ((v: T) => void)[] = []; }
declare function read<U>(x: { count: Signal<U> }): U;
declare function signal<T>(v: T, equal?: (a: T, b: T) => boolean): Signal<T>;
function watch(s: Store<string>) { s.count.value.toFixed(); }
declare const store: Store<string>;
class Store<K> { key!: K; count = signal(0, () => read(store) === read(store)); }
const n: number = read(store).valueOf();
read(store).toFixed();
