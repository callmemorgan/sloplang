package xxh3

// The originals go through a pointer to an array, which can only start at a
// word here.

//slop:u64(eight_at(p+o))
func readU64(p ptr, o ui) uint64

//slop:u32(four_at(p+o))
func readU32(p ptr, o ui) uint32

func readU16(p ptr, o ui) uint16 { return uint16(readU8(p, o)) | uint16(readU8(p, o+1))<<8 }

func writeU64(p ptr, o ui, v u64) {
	for i := range ui(8) {
		*(*uint8)(ptr(ui(p) + o + i)) = byte(v >> (8 * i))
	}
}
