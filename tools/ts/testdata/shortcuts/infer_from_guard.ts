// inference sees a function before it counts as a type guard
declare function guard<S extends string | number>(f: (x: string | number, n: number) => x is S): S;
declare function guard(f: Function): undefined;
function isStr(x: string | number, n: number) {
  return (guard(isStr), guard(isStr), guard(isStr), typeof x === 'string');
}
const r: never = guard(isStr);
