// Compare every nonempty input of up to four bytes with Go's UTF-8 decoder.
// Run with make check-ts-utf8. The build supplies the reader from its proof.
package main

/*
#cgo CFLAGS: -O3 -pthread -I${SRCDIR}/../../bootstrap
#cgo LDFLAGS: -lm -pthread
#include "reader.h"

// Batch the last two bytes to avoid crossing the C boundary for every call.
static void decode_chunk(unsigned prefix, int width, uint32_t *answers) {
    uint8_t b[4] = {prefix >> 8, prefix, 0, 0};
    size_t limit = width == 1 ? 256 : 65536;
    for (unsigned i=0; i<limit; ++i) {
        b[2] = i >> 8;
        b[3] = i;
        ty_0_Char r = sl_0_char_at((Bytes){b+(4-width), (size_t)width},0);
        if (r.f_size > 4 || r.f_code > 0x10ffff) abort();
        answers[i] = ((uint32_t)r.f_size << 24) | (uint32_t)r.f_code;
    }
}
*/
import "C"
import (
	"fmt"
	"runtime"
	"sync"
	"unicode/utf8"
)

func checkWidth(width int) {
	var wg sync.WaitGroup
	workers := min(8, runtime.GOMAXPROCS(0))
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(w int) {
			defer wg.Done()
			var out [65536]C.uint32_t
			tiles := 1
			if width > 2 {
				tiles = 1 << (8 * (width - 2))
			}
			for prefix := w; prefix < tiles; prefix += workers {
				C.decode_chunk(C.uint(prefix), C.int(width), &out[0])
				limit := 65536
				if width == 1 {
					limit = 256
				}
				for i := 0; i < limit; i++ {
					b := [4]byte{byte(prefix >> 8), byte(prefix), byte(i >> 8), byte(i)}
					code, size := utf8.DecodeRune(b[4-width:])
					want := (uint32(size) << 24) | uint32(code)
					if uint32(out[i]) != want {
						panic(fmt.Sprintf("input %x mismatch got %08x, expected %08x", b[4-width:], out[i], want))
					}
				}
			}
		}(w)
	}
	wg.Wait()
	fmt.Printf("Length %d matched all %d inputs\n", width, uint64(1)<<(8*width))
}

func main() {
	for width := 1; width <= 4; width++ {
		checkWidth(width)
	}
}
