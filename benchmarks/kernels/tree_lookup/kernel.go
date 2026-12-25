package main

import (
	"bufio"
	"fmt"
	"os"
)

type Kind int

const (
	Missing Kind = iota
	BadLink
)

type Bad struct {
	kind error
	row  int
}

// Links are one-based positions, and 0 means there is no child.
type Node struct{ key, value, left, right uint32 }

// Walk down from node 1. Visiting more nodes than there are means a cycle.
func lookup(nodes []Node, key uint32) (uint32, error) {
	at := min(1, len(nodes))
	visits := 0
	for at != 0 {
		if at > len(nodes) || visits == len(nodes) {
			return 0, BadLink
		}
		node := nodes[at-1]
		if key == node.key {
			return node.value, nil
		}
		if key < node.key {
			at = int(node.left)
		} else {
			at = int(node.right)
		}
		visits++
	}
	return 0, Missing
}

// Add up the values of all queries. The total wraps at 32 bits.
func total(nodes []Node, queries []uint32) (uint32, error) {
	sum := uint32(0)
	for row, key := range queries {
		value, err := lookup(nodes, key)
		if err != nil {
			return 0, Bad{err, row}
		}
		sum += value
	}
	return sum, nil
}

// Program
func (kind Kind) Error() string {
	return [...]string{"missing", "bad link in"}[kind]
}

func (bad Bad) Error() string {
	return fmt.Sprint(bad.kind, " query ", bad.row)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	var count int
	if _, err := fmt.Fscan(in, &count); err != nil {
		panic(err)
	}
	nodes := make([]Node, count)
	for i := range nodes {
		node := &nodes[i]
		if _, err := fmt.Fscan(in, &node.key, &node.value, &node.left, &node.right); err != nil {
			panic(err)
		}
	}
	var queries []uint32
	for {
		var key uint32
		if _, err := fmt.Fscan(in, &key); err != nil {
			break
		}
		queries = append(queries, key)
	}
	sum, err := total(nodes, queries)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(sum)
}
