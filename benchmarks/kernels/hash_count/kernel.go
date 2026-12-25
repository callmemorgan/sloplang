package main

import (
	"bufio"
	"fmt"
	"os"
)

// A slot is empty while its count is 0.
type Slot struct {
	key   uint32
	count int
}

type Summary struct{ distinct, most int }

type Full struct{ row int }

// Find a key or the empty slot where it belongs, unless the table is full.
func probe(slots []Slot, key uint32) (int, bool) {
	start := int(key * 2654435769 >> 16)
	for step := range slots {
		at := (start + step) & (len(slots) - 1)
		slot := slots[at]
		if slot.count == 0 || slot.key == key {
			return at, true
		}
	}
	return 0, false
}

// Count each key. The length of the table must be a power of two.
func tally(keys []uint32, slots []Slot) (Summary, error) {
	clear(slots)
	distinct, most := 0, 0
	for row, key := range keys {
		at, ok := probe(slots, key)
		if !ok {
			return Summary{}, Full{row}
		}
		count := slots[at].count + 1
		slots[at] = Slot{key, count}
		if count == 1 {
			distinct++
		}
		most = max(most, count)
	}
	return Summary{distinct, most}, nil
}

// Program
func (full Full) Error() string {
	return fmt.Sprint("table full at key ", full.row)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	var keys []uint32
	for {
		var key uint32
		if _, err := fmt.Fscan(in, &key); err != nil {
			break
		}
		keys = append(keys, key)
	}
	summary, err := tally(keys, make([]Slot, 1024))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(summary.distinct, summary.most)
}
