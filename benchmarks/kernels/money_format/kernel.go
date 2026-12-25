package main

import (
	"bufio"
	"fmt"
	"io"
	"os"
)

type TooWide struct{ row int }

// Count the characters of an amount. Every three digits add a comma or the point.
func measure(cents int64) int {
	digits := 3
	for rest := cents / 1000; rest != 0; rest /= 10 {
		digits++
	}
	size := digits + digits/3
	if cents < 0 {
		size++
	}
	return size
}

// Append one amount, such as -1,234,567.05.
func put(buffer []byte, cents int64) []byte {
	n := uint64(cents)
	if cents < 0 {
		n = -n
		buffer = append(buffer, '-')
	}
	digits := 3
	place := uint64(100)
	for place <= n/10 {
		digits++
		place *= 10
	}
	for digits > 0 {
		digits--
		buffer = append(buffer, '0'+byte(n/place))
		if digits == 2 {
			buffer = append(buffer, '.')
		} else if digits%3 == 2 {
			buffer = append(buffer, ',')
		}
		n %= place
		place /= 10
	}
	return buffer
}

// Write one right-aligned line per amount, padded with spaces to the width.
func format(amounts []int64, buffer []byte, width int) ([]byte, error) {
	buffer = buffer[:0]
	for row, cents := range amounts {
		size := measure(cents)
		if size > width {
			return buffer, TooWide{row}
		}
		for range width - size {
			buffer = append(buffer, ' ')
		}
		buffer = put(buffer, cents)
		buffer = append(buffer, '\n')
	}
	return buffer, nil
}

// Program
func (wide TooWide) Error() string {
	return fmt.Sprint("too wide at row ", wide.row)
}

func read(in io.Reader) []int64 {
	var found []int64
	for {
		var cents int64
		if _, err := fmt.Fscan(in, &cents); err != nil {
			return found
		}
		found = append(found, cents)
	}
}

func main() {
	amounts := read(bufio.NewReader(os.Stdin))
	buffer, err := format(amounts, nil, 16)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	os.Stdout.Write(buffer)
}
