// Run the page's own bundle with a small stand-in for the browser. Press keys. Report what the canvas shows.
import { pathToFileURL } from "node:url";
const [bundle, keys] = process.argv.slice(2);
const TILE = 44, moves = [], nodes = {}, frames = [], listeners = {};
const context = new Proxy({}, { get: (_, name) => name === "translate" ? (x, y) => moves.push([x, y]) : () => {}, set: () => true });
const node = () => ({ style: {}, dataset: {}, textContent: "", getContext: () => context, addEventListener: () => {} });
globalThis.document = { getElementById: (id) => nodes[id] ??= node(), querySelectorAll: () => [],
  addEventListener: (name, f) => { listeners[name] = f; } };
globalThis.requestAnimationFrame = (f) => frames.push(f);
await import(pathToFileURL(bundle));
const look = () => {
  // The second frame comes after every animation has ended.
  for (const wait of [0, 1000]) { moves.length = 0; const f = frames.pop(); frames.length = 0; f(performance.now() + wait); }
  const [flag, player] = moves.map(([x, y]) => [x / TILE - 0.5, y / TILE - 0.5]);
  return { flag, player, status: nodes.status?.textContent || "STILL NOT WON", toast: nodes.toast?.textContent || "" };
};
const seen = [look()];
for (const key of keys ?? "") { listeners.keydown({ key, preventDefault() {} }); seen.push(look()); }
const at = (s) => String(s.flag) === String(s.player);
const last = seen.at(-1);
console.log(JSON.stringify({ presses: (keys ?? "").length, ...last, stands_on_flag: at(last), ever_on_flag: seen.some(at),
  ever_won: seen.some((s) => s.status !== "STILL NOT WON") }));
