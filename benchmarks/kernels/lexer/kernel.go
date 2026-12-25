package main

import (
	"fmt"
	"io"
	"os"
)

type Token int

const (
	Name Token = iota
	Number
	Text
	Symbol
	End
)

type Kind int

const (
	BadByte Kind = iota
	OpenText
)

type Bad struct {
	kind Kind
	at   int
}

type Counts struct{ names, numbers, texts, marks int }

// Check whether a name can contain this byte. Names cannot start with a digit.
func word(c uint8) bool {
	return c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '_'
}

// Skip blanks and comments. Then move past one token and return its kind.
func next(src []byte, at int) (Token, int, error) {
	for at < len(src) {
		start := at
		c := src[at]
		at++
		switch {
		case c == ' ' || c == '\t' || c == '\n' || c == '\r':
		case c == '/' && at < len(src) && src[at] == '/':
			for at < len(src) && src[at] != '\n' {
				at++
			}
		case c >= '0' && c <= '9':
			for at < len(src) && src[at] >= '0' && src[at] <= '9' {
				at++
			}
			return Number, at, nil
		case word(c):
			for at < len(src) && word(src[at]) {
				at++
			}
			return Name, at, nil
		case c == '"':
			for at < len(src) && src[at] != '"' {
				if src[at] == '\\' {
					at++
				}
				at++
			}
			if at >= len(src) {
				return End, at, Bad{OpenText, start}
			}
			return Text, at + 1, nil
		case c == '!' || c == '&' || c >= '(' && c <= '/' || c >= ':' && c <= '>' ||
			c == '[' || c == ']' || c >= '{' && c <= '}':
			return Symbol, at, nil
		default:
			return End, at, Bad{BadByte, start}
		}
	}
	return End, at, nil
}

// Count the tokens of each kind until the input ends.
func scan(src []byte) (Counts, error) {
	at := 0
	var counts Counts
	for {
		token, end, err := next(src, at)
		if err != nil {
			return Counts{}, err
		}
		at = end
		switch token {
		case Name:
			counts.names++
		case Number:
			counts.numbers++
		case Text:
			counts.texts++
		case Symbol:
			counts.marks++
		case End:
			return counts, nil
		}
	}
}

// Program
func (bad Bad) Error() string {
	reasons := [...]string{"bad byte", "open text"}
	return fmt.Sprint(reasons[bad.kind], " at ", bad.at)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	counts, err := scan(src)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(counts.names, counts.numbers, counts.texts, counts.marks)
}
