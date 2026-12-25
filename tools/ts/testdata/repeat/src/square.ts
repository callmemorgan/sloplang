import { Base, Corner, Side, type Size } from "./shapes.ts";
export class Square extends Base<Size> {
  constructor(private side: number, readonly corner = Corner.Sharp) { super("square", { width: side, height: side }); }
  area() { return this.side ** 2; }
  half() { return this.last().width / Side.Right; }
}
export const make = (side: number) => new Square(side);
