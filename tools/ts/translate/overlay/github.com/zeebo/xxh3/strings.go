package xxh3

// The originals read a string through its header, which has no counterpart in
// the translated heap. A slice of bytes has the layout they expect.

func HashString(s string) uint64                      { return Hash([]byte(s)) }
func HashStringSeed(s string, seed uint64) uint64     { return HashSeed([]byte(s), seed) }
func HashString128(s string) Uint128                  { return Hash128([]byte(s)) }
func HashString128Seed(s string, seed uint64) Uint128 { return Hash128Seed([]byte(s), seed) }

func (h *Hasher) updateString(buf string) { h.update([]byte(buf)) }

func (h *Hasher) update(buf []byte) {
	if h.key == nil {
		h.key = key
		h.Reset()
	}
	for h.len == 0 && len(buf) > len(h.buf) {
		accumBlockScalar(&h.acc, ptr(&buf[0]), h.key)
		buf = buf[_block:]
		h.blk++
	}
	for len(buf) > 0 {
		if h.len < u64(len(h.buf)) {
			n := copy(h.buf[h.len:], buf)
			h.len += u64(n)
			buf = buf[n:]
			continue
		}
		accumBlockScalar(&h.acc, ptr(&h.buf), h.key)
		h.blk++
		h.len = _stripe
		copy(h.buf[:_stripe], h.buf[_block:])
	}
}
