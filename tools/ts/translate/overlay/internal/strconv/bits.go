package strconv

// Go reads the bits of a number through its address. Here that would take new
// memory on every call, and a float32 doesn't have its 32 bits in memory.
//
//slop:u64(f64_word(f))
func float64bits(f float64) uint64

//slop:word_f64(usize(b))
func float64frombits(b uint64) float64

//slop:single_bits(f)
func float32bits(f float32) uint32

//slop:bits_single(b)
func float32frombits(b uint32) float32
