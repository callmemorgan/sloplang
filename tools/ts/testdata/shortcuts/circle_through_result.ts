// the type wanted for make leads back to its own variable
interface Opt { name?: string; make?: () => typeof all }
declare function def<T extends Opt>(x: T): T;
declare const n: string;
const one = def({ name: n });
const all = def({ name: n, make: undefined });
