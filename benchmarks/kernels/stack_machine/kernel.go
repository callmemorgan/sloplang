package main

import (
	"bufio"
	"fmt"
	"os"
)

type Kind uint8

const (
	Push Kind = iota
	Add
	Sub
	Mul
	Dup
	Swap
	Drop
)

type Op struct {
	kind  Kind
	value int32
}

type Reason int

const (
	Empty Reason = iota
	Underflow
	Full
	TooBig
)

type Bad struct {
	reason Reason
	at     int
}

// Add, subtract or multiply. The answer must fit in 32 bits.
func calculate(op Op, a, b int32) (int32, bool) {
	var value int64
	switch op.kind {
	case Add:
		value = int64(a) + int64(b)
	case Sub:
		value = int64(a) - int64(b)
	default:
		value = int64(a) * int64(b)
	}
	return int32(value), value == int64(int32(value))
}

// Run every operation on a cleared stack that may hold at most limit values.
func execute(ops []Op, stack []int32, limit int) (int32, error) {
	stack = stack[:0]
	for at, op := range ops {
		n := len(stack)
		switch op.kind {
		case Push:
			if n == limit {
				return 0, Bad{Full, at}
			}
			stack = append(stack, op.value)
		case Add, Sub, Mul:
			if n < 2 {
				return 0, Bad{Underflow, at}
			}
			value, ok := calculate(op, stack[n-2], stack[n-1])
			if !ok {
				return 0, Bad{TooBig, at}
			}
			stack = stack[:n-1]
			stack[n-2] = value
		case Dup:
			if n == 0 {
				return 0, Bad{Underflow, at}
			}
			if n == limit {
				return 0, Bad{Full, at}
			}
			stack = append(stack, stack[n-1])
		case Swap:
			if n < 2 {
				return 0, Bad{Underflow, at}
			}
			stack[n-2], stack[n-1] = stack[n-1], stack[n-2]
		case Drop:
			if n == 0 {
				return 0, Bad{Underflow, at}
			}
			stack = stack[:n-1]
		}
	}
	if len(stack) == 0 {
		return 0, Bad{reason: Empty}
	}
	return stack[len(stack)-1], nil
}

// Program
func (bad Bad) Error() string {
	if bad.reason == Empty {
		return "empty stack"
	}
	reasons := [...]string{Underflow: "underflow", Full: "stack full", TooBig: "overflow"}
	return fmt.Sprint(reasons[bad.reason], " at op ", bad.at)
}

func main() {
	kinds := map[string]Kind{
		"push": Push, "add": Add, "sub": Sub, "mul": Mul, "dup": Dup, "swap": Swap, "drop": Drop,
	}
	in := bufio.NewReader(os.Stdin)
	var ops []Op
	for {
		var name string
		if _, err := fmt.Fscan(in, &name); err != nil {
			break
		}
		op := Op{kind: kinds[name]}
		if op.kind == Push {
			if _, err := fmt.Fscan(in, &op.value); err != nil {
				panic(err)
			}
		}
		ops = append(ops, op)
	}
	value, err := execute(ops, make([]int32, 0, 64), 64)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(value)
}
