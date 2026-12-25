import type { Shape } from "./shapes.ts";
import * as squares from "./square.ts";
export class Pool<T extends Shape> {
  private items: T[] = [];
  add(item: T) { this.items.push(item); return this; }
  total() { return this.items.reduce((sum, item) => sum + item.area(), 0); }
}
export const pool = new Pool<squares.Square>().add(squares.make(2));
export const wide: Pool<Shape> = pool;
