package main

import (
	"bytes"
	"fmt"
	"io"
	"os"
	"strconv"
)

type Full struct{ at int }

// Return 0 to copy a byte, u to write it as \u00XX, or the letter that follows a backslash.
func classify(c uint8) uint8 {
	switch c {
	case '"', '\\':
		return c
	case '\n':
		return 'n'
	case '\t':
		return 't'
	case '\r':
		return 'r'
	}
	if c < 32 {
		return 'u'
	}
	return 0
}

// Escape text for a JSON string. The buffer never holds more than limit bytes.
func escape(text, buffer []byte, limit int) ([]byte, error) {
	const digits = "0123456789abcdef"
	buffer = buffer[:0]
	for at, c := range text {
		kind := classify(c)
		if kind == 0 {
			if len(buffer) >= limit {
				return buffer, Full{at}
			}
			buffer = append(buffer, c)
		} else {
			size := 2
			if kind == 'u' {
				size = 6
			}
			if len(buffer)+size > limit {
				return buffer, Full{at}
			}
			buffer = append(buffer, '\\', kind)
			if kind == 'u' {
				buffer = append(buffer, '0', '0', digits[c>>4], digits[c&15])
			}
		}
	}
	return buffer, nil
}

// Program
func (full Full) Error() string {
	return fmt.Sprint("full at ", full.at)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	line, text, _ := bytes.Cut(src, []byte("\n"))
	limit, err := strconv.Atoi(string(line))
	if err != nil {
		panic(err)
	}
	buffer, err := escape(text, nil, limit)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	os.Stdout.Write(append(buffer, '\n'))
}
