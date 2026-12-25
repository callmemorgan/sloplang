package main

import (
	"fmt"
	"io"
	"os"
)

type Kind int

const (
	Mismatch Kind = iota
	TooDeep
	OpenBracket
	OpenText
)

type Bad struct {
	kind  Kind
	value int
}

// The top three bits of a bracket tell its pair: 1 for (), 2 for [] and 3 for {}.
func pair(c uint8) uint64 {
	return uint64(c >> 5)
}

// Find the quote that ends the text opened at src[start]. Skip escaped bytes.
func closing(src []byte, start int) (int, error) {
	i := start + 1
	for i < len(src) {
		switch src[i] {
		case '"':
			return i, nil
		case '\\':
			i += 2
		default:
			i++
		}
	}
	return 0, Bad{OpenText, start}
}

// Find the greatest depth. The stack keeps two bits for each open bracket.
func depth(src []byte) (int, error) {
	stack := uint64(0)
	level, deepest := 0, 0
	for i := 0; i < len(src); i++ {
		c := src[i]
		switch c {
		case '"':
			end, err := closing(src, i)
			if err != nil {
				return 0, err
			}
			i = end
		case '(', '[', '{':
			if level == 32 {
				return 0, Bad{TooDeep, i}
			}
			stack = stack<<2 | pair(c)
			level++
			deepest = max(deepest, level)
		case ')', ']', '}':
			if stack&3 != pair(c) {
				return 0, Bad{Mismatch, i}
			}
			stack >>= 2
			level--
		}
	}
	if level > 0 {
		return 0, Bad{OpenBracket, level}
	}
	return deepest, nil
}

// Program
func (bad Bad) Error() string {
	if bad.kind == OpenBracket {
		return fmt.Sprint(bad.value, " left open")
	}
	reasons := map[Kind]string{Mismatch: "mismatch", TooDeep: "too deep", OpenText: "open text"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.value)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	deepest, err := depth(src)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(deepest)
}
