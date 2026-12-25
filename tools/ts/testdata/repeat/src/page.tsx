import { View, Label } from "./view.tsx";
import { walk } from "~/deep/cycle.ts";
import { roomy } from "./global.ts";
import { tagged } from "./augment.ts";
import { make } from "./square.ts";
const loose: Loose = { a: 1 };
const name = walk({ head: { name: "first" }, more: [] });
export const Page = () => <><View corner={loose.a}>{roomy()}</View><Label text={name + tagged(make(1))} /></>;
