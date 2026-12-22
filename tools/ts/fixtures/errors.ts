// Each line holds a mistake that the parser reports and recovers from.
let = 1;
const x: = 2
let y = 08 + 0777 + 1__0 + 0x + 3in [] + 1.5n;
functoin f() {}
interface { a: 1 }
class { constructor() } ; class C { foo bar; @dec }
if (x { y }
let s = "open
let t = `bad \u{110000} ${1 `;
for (let i of ) {}
a ? b;
enum E { a b, 1, }
export { x as }
var v = [1, 2 3], w = { a: 1 b: 2 };
type T = | ;
-1 ** 2;
let await; await x;
super;
x = <T>;
/// <reference bad="1" />
/unterminated
import.meta;
