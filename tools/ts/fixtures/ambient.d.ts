/// <reference path="./other.d.ts" />
/// <reference wrong="./other.d.ts" />
export declare function f(a?: number, ...b: string[]): void;
declare const enum K { A = -1 }
export as namespace Lib;
export = f;
