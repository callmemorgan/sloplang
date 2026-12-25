package main

import (
	"bufio"
	"fmt"
	"os"
)

type TooFew struct{ total uint64 }

// Count the set bits. The constants repeat the bytes 0x55, 0x33, 0x0F and 0x01.
func ones(word uint64) uint64 {
	pairs := word - word>>1&6148914691236517205
	fours := pairs&3689348814741910323 + pairs>>2&3689348814741910323
	bytes := (fours + fours>>4) & 1085102592571150095
	return bytes * 72340172838076673 >> 56
}

// Find the position of set bit k. Both count from zero, starting at the lowest bit.
func nth(words []uint64, k uint64) (uint64, error) {
	total := uint64(0)
	for index, word := range words {
		next := total + ones(word)
		if k < next {
			for range k - total {
				word &= word - 1
			}
			return 64*uint64(index) + ones(^word&(word-1)), nil
		}
		total = next
	}
	return 0, TooFew{total}
}

// Program
func (few TooFew) Error() string {
	return fmt.Sprint("only ", few.total, " bits")
}

func main() {
	in := bufio.NewReader(os.Stdin)
	var k uint64
	if _, err := fmt.Fscan(in, &k); err != nil {
		panic(err)
	}
	var words []uint64
	for {
		var word uint64
		if _, err := fmt.Fscan(in, &word); err != nil {
			break
		}
		words = append(words, word)
	}
	position, err := nth(words, k)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(position)
}
