import { Page } from "./page";
import { wide, pool } from "./pool.ts";
import type { Shape } from "./shapes.ts";
export const all: Shape[] = [];
export const pages = [Page(), <Page />, wide === pool];
export const size: Room["size"] = { width: 1, height: 2 };
