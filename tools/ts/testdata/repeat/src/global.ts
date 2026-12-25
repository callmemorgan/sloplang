import type { Size } from "~/shapes.ts";
declare global {
  interface Room { size: Size }
  var room: Room;
}
export const roomy = () => globalThis.room.size.width > 3;
