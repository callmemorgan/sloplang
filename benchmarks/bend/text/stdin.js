function stdin_fill(a) {
  const bytes = Buffer.alloc(4 * a.length);
  let size = 0;
  for (let n = 1; n > 0; size += n) n = require("fs").readSync(0, bytes, size, bytes.length - size, null);
  for (let i = 0; i < a.length; i += 1) a[i] = bytes.readUInt32LE(4 * i);
  return io_tup(a, io_done(size));
}
io_eff(CID(fill), stdin_fill);
