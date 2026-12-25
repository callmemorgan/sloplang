package main

import (
	"bytes"
	"fmt"
	"io"
	"math"
	"os"
)

type Kind int

const (
	Ragged Kind = iota
	Blocked
	NoPath
)

type Bad struct {
	kind    Kind
	reached int
}

// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
func steps(cells []byte, width int) (uint32, error) {
	if width == 0 || len(cells) == 0 || len(cells)%width != 0 {
		return 0, Bad{kind: Ragged}
	}
	goal := len(cells) - 1
	if cells[0] == '#' || cells[goal] == '#' {
		return 0, Bad{kind: Blocked}
	}
	var distances []uint32
	for range cells {
		distances = append(distances, math.MaxUint32)
	}
	var queue []int
	// Give a free cell its distance and queue it, unless the search has been there.
	visit := func(at int, moves uint32) {
		if cells[at] != '#' && distances[at] == math.MaxUint32 {
			distances[at] = moves
			queue = append(queue, at)
		}
	}
	visit(0, 0)
	for next := 0; next < len(queue); next++ {
		at := queue[next]
		if at == goal {
			return distances[at], nil
		}
		moves := distances[at] + 1
		column := at % width
		if at >= width {
			visit(at-width, moves)
		}
		if at+width < len(cells) {
			visit(at+width, moves)
		}
		if column > 0 {
			visit(at-1, moves)
		}
		if column+1 < width {
			visit(at+1, moves)
		}
	}
	return 0, Bad{NoPath, len(queue)}
}

// Program
func (bad Bad) Error() string {
	switch bad.kind {
	case Ragged:
		return "ragged grid"
	case Blocked:
		return "blocked"
	default:
		return fmt.Sprintf("no path, %d cells reached", bad.reached)
	}
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	first, _, _ := bytes.Cut(src, []byte("\n"))
	moves, err := steps(bytes.ReplaceAll(src, []byte("\n"), nil), len(first))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(moves)
}
