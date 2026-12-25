package main

import (
	"bufio"
	"fmt"
	"os"
	"strconv"
	"strings"
)

type Missing struct{ row int }

// Find the first position whose key is not below the wanted key.
func locate(keys []uint32, key uint32) int {
	lo, hi := 0, len(keys)
	for lo < hi {
		mid := lo + (hi-lo)/2
		if keys[mid] < key {
			lo = mid + 1
		} else {
			hi = mid
		}
	}
	return lo
}

// Add up the positions of all queries. Each one must be among the sorted keys.
func join(keys, queries []uint32) (int, error) {
	total := 0
	for row, key := range queries {
		at := locate(keys, key)
		if at == len(keys) || keys[at] != key {
			return 0, Missing{row}
		}
		total += at
	}
	return total, nil
}

// Program
func (missing Missing) Error() string {
	return fmt.Sprint("missing query ", missing.row)
}

func numbers(in *bufio.Reader) []uint32 {
	line, err := in.ReadString('\n')
	if err != nil {
		panic(err)
	}
	var found []uint32
	for _, field := range strings.Fields(line) {
		n, err := strconv.ParseUint(field, 10, 32)
		if err != nil {
			panic(err)
		}
		found = append(found, uint32(n))
	}
	return found
}

func main() {
	in := bufio.NewReader(os.Stdin)
	keys := numbers(in)
	queries := numbers(in)
	total, err := join(keys, queries)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(total)
}
