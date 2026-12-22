export as namespace Whole;
declare module "*.css" { const sheet: string; export default sheet; }
declare module "*.json" with { type: "json" } { const value: any; export = value; }
declare module "a*b*" {}
declare global { interface Window { extra: number } var here: Window; }
export const visible: number;
declare namespace Outer { let hidden: 1; namespace Inner { type T = typeof hidden; } export {}; }
declare namespace Open { let shown: 1; function f(eval: string): asserts eval; }
export declare module "named" { export type T = 1; export = whole; const whole: 1; }
