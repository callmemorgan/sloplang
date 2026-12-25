import { shared, Corner, names } from "./index.ts";
import icon from "./icon.svg";
import { outside } from "outside";
export function View(props: { corner: Corner; children?: unknown }) {
  const width: number = shared.total();
  return <box width={width} label={`${icon} ${names.list.length} ${outside(props.corner)}`} />;
}
export const Label = ({ text }: { text: string }) => <text>{text}</text>;
