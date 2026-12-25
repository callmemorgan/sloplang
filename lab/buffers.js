// Call the functions of a library in a real engine and compare them with plain
// JavaScript. The script knows first_line from byte_search.slop and all of
// buffers.slop. After each call it compares the whole memory, not just the
// slices, so a write anywhere else shows up.
//
//     node lab/buffers.js library.wasm [seed]
"use strict"
const fs = require("node:fs")
const PAGE = 65536
const {memory, ...lib} = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[2])), {}).exports
let seed = Number(process.argv[3] ?? 1), calls = 0, traps = 0
const next = n => (seed = Math.imul(seed, 1103515245) + 12345 >>> 0, Math.floor(seed / 2 ** 32 * n))
const pick = list => list[next(list.length)]

// Each model gets copies of its slices, changes the writable ones and returns the result.
// `keeps` says whether the caller kept the requires clause.
const cut = src => { const n = src.findIndex(c => c === 13 || c === 10); return n < 0 ? src.length : n }
const models = {
  first_line: {slices: ["in", "mut"], run([src, dst]) { const n = cut(src); dst.set(src.subarray(0, Math.min(n, dst.length))); return n }},
  copy: {slices: ["in", "mut"], keeps: ([src, dst]) => src.length <= dst.length, run([src, dst]) { dst.set(src) }},
  fill: {slices: ["mut"], words: 1, run([dst], [byte]) { dst.fill(byte) }},
  to_upper: {slices: ["mut"], run([text]) { text.forEach((c, i) => { if (c > 96 && c < 123) text[i] = c - 32 }) }},
  reverse: {slices: ["mut"], run([dst]) { dst.reverse() }},
  replace_byte: {slices: ["mut"], words: 2, run([dst], [from, to]) { dst.forEach((c, i) => { if (c === (from & 255)) dst[i] = to }) }},
  exchange: {slices: ["mut", "mut"], run([a, b]) {
    const n = Math.min(a.length, b.length), t = a.slice(0, n)
    a.set(b.subarray(0, n))
    b.set(t)
  }},
}
const names = Object.keys(models).filter(name => name in lib)
if (!names.length) throw Error(`exports are ${Object.keys(lib)}`)

const outside = ([at, n]) => at + n > memory.buffer.byteLength
const meet = ([a, n], [b, m]) => n > 0 && m > 0 && a < b + m && b < a + n
function refused(modes, places) {
  return places.some(outside) || places.some((p, i) => places.some((q, j) => i < j && modes[i] + modes[j] !== "inin" && meet(p, q)))
}

function call(name, places, words) {
  const {slices, keeps = () => true, run} = models[name]
  const now = new Uint8Array(memory.buffer), before = now.slice(), label = `${name}(${places}; ${words})`
  const fail = why => { throw Error(`${label} ${why}`) }
  let out, trap = false
  try { out = lib[name](...places.flat(), ...words) } catch (e) {
    if (!(e instanceof WebAssembly.RuntimeError)) throw e
    trap = true
  }
  calls++, traps += trap
  if (refused(slices, places)) {
    if (!trap) fail("should trap")
    if (Buffer.compare(now, before)) fail("trapped after touching memory")
    return
  }
  const wanted = before.slice(), views = places.map(([at, n]) => wanted.subarray(at, at + n))
  if (!keeps(views)) {
    // A broken promise gives up the contents of the writable slices. It never gives up anything else.
    places.forEach(([at, n], i) => { if (slices[i] === "mut") wanted.set(now.subarray(at, at + n), at) })
    if (Buffer.compare(now, wanted)) fail("wrote outside its writable slices")
    return
  }
  if (trap) fail("should not trap")
  const result = run(views, words)
  if (out !== result) fail(`returned ${out} instead of ${result}`)
  if (Buffer.compare(now, wanted)) fail(`left ${now.findIndex((c, i) => c !== wanted[i])} wrong`)
}

function noise() {
  const bytes = new Uint8Array(memory.buffer), kinds = [() => next(256), () => pick([10, 13, 65, 97, 122, 123, 96]), () => 97 + next(26)]
  const kind = pick(kinds)
  for (let i = 0; i < 64; i++) bytes[i] = kind(), bytes[bytes.length - 1 - i] = kind()
}

for (let round = 0; round < 6000; round++) {
  if (round % 4 === 0) noise()
  const size = memory.buffer.byteLength, name = pick(names), {slices, words = 0} = models[name]
  // Put the slices close together at either end of memory, so they often touch or overlap.
  const base = pick([0, size - 24])
  const n = next(12), places = slices.map(() => [base + next(22), pick([0, 1, n, n, next(12)])])
  if (next(40) === 0) places[next(places.length)] = pick([[size, 0], [size, 1], [size + 1, 0], [-1 >>> 0, 1], [1, -1 >>> 0], [2 ** 31, 2 ** 31]])
  call(name, places, Array.from({length: words}, () => pick([0, 10, 97, 65, 255, next(256), 256 + next(256), -1])))
}
// Neighbours are fine and one shared byte is not, on either side.
for (const [a, b] of [[[0, 4], [4, 4]], [[4, 4], [0, 4]], [[0, 4], [3, 4]], [[3, 4], [0, 4]], [[0, 9], [3, 0]], [[3, 0], [0, 9]], [[0, 4], [0, 4]]])
  for (const name of names) if (models[name].slices.length === 2) call(name, [a, b], [])

// At a full 4 GiB a slice can end at 2^32, where a sum in 32 bits is zero. Memory stays
// untouched, so the engine never has to fill it. Skip this if the host refuses to grow.
const top = 2 ** 32
let full = false
try { memory.grow(65536 - memory.buffer.byteLength / PAGE); full = memory.buffer.byteLength === top } catch {}
if (full) {
  const bytes = new Uint8Array(memory.buffer), stops = (name, ...args) => {
    if (!(name in lib)) return
    const near = bytes.slice(top - 16)
    try { lib[name](...args) } catch (e) { if (Buffer.compare(near, bytes.subarray(top - 16))) throw Error("touched memory"); traps++; return }
    throw Error(`${name}(${args}) should trap`)
  }
  bytes.set([1, 2, 3, 4], top - 4)
  stops("exchange", top - 4, 4, top - 4, 4)
  stops("copy", top - 2, 2, top - 4, 4)
  stops("copy", top - 4, 4, top - 2, 2)
  stops("first_line", top - 1, 1, top - 1, 1)
  stops("fill", top - 1, 2, 0)
  stops("fill", 2, top - 1, 0)
  if ("exchange" in lib) {
    lib.exchange(top - 1, 1, top - 2, 1)
    lib.fill(top - 4, 2, 9)
    if (bytes.slice(top - 4).join() !== "9,9,4,3") throw Error(`the last bytes are ${bytes.slice(top - 4)}`)
  }
}
console.log(`${calls} calls agree, ${traps} of them stopped${full ? ", including some at 4 GiB" : ""}`)
