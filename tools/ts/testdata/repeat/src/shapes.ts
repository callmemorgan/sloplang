export interface Shape { readonly name: string; area(): number }
export type Size = { width: number; height: number };
export enum Corner { Sharp, Round = 4 }
export const enum Side { Left = 1, Right = 2 }
export abstract class Base<T> implements Shape {
  private readonly made: T;
  #seen: T[] = [];
  constructor(public readonly name: string, made: T) { this.made = made; }
  abstract area(): number;
  protected last() { return this.#seen.at(-1) ?? this.made; }
}
