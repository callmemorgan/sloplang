package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
)

type Hits struct{ count, first, last int }

type Bad int

const (
	EmptyNeedle Bad = iota
	Missing
)

// Compare the needle with the text at one position.
func matches(text, needle []byte, at int) bool {
	for i, c := range needle {
		if text[at+i] != c {
			return false
		}
	}
	return true
}

// Search from left to right. Occurrences never overlap.
func search(text, needle []byte) (Hits, error) {
	if len(needle) == 0 {
		return Hits{}, EmptyNeedle
	}
	count, first, last, at := 0, 0, 0, 0
	for at+len(needle) <= len(text) {
		if matches(text, needle, at) {
			if count == 0 {
				first = at
			}
			last = at
			count++
			at += len(needle)
		} else {
			at++
		}
	}
	if count == 0 {
		return Hits{}, Missing
	}
	return Hits{count, first, last}, nil
}

// Program
func (bad Bad) Error() string {
	return [...]string{"empty needle", "missing"}[bad]
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	needle, text, _ := bytes.Cut(src, []byte("\n"))
	hits, err := search(text, needle)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(hits.count, hits.first, hits.last)
}
