package main

import (
	"fmt"
	"io"
	"math"
	"os"
	"strings"
)

type Level int

const (
	Info Level = iota
	Warn
	Error
)

type Kind int

const (
	BadLevel Kind = iota
	BadStatus
	BadDuration
	BadPath
)

type Bad struct {
	kind Kind
	line int
}

type Report struct {
	lines, failed int
	slowest       uint32
}

// Read a level, then step over the space after it.
func severity(src string, at int) (Level, int, bool) {
	rest := src[at:]
	if strings.HasPrefix(rest, "INFO ") {
		return Info, at + 5, true
	}
	if strings.HasPrefix(rest, "WARN ") {
		return Warn, at + 5, true
	}
	if strings.HasPrefix(rest, "ERROR ") {
		return Error, at + 6, true
	}
	return 0, 0, false
}

// Read a number that fits in 32 bits, then step over the space after it.
func number(src string, at int) (uint32, int, bool) {
	start := at
	n := uint64(0)
	for at < len(src) && src[at] >= '0' && src[at] <= '9' {
		n = n*10 + uint64(src[at]-'0')
		if n > math.MaxUint32 {
			return 0, 0, false
		}
		at++
	}
	if at == start || at == len(src) || src[at] != ' ' {
		return 0, 0, false
	}
	return uint32(n), at + 1, true
}

// Each line holds a level, a status, a duration and a path. The last newline is optional.
func report(src string) (Report, error) {
	lines, failed := 0, 0
	slowest := uint32(0)
	at := 0
	for at < len(src) {
		level, start, ok := severity(src, at)
		if !ok {
			return Report{}, Bad{BadLevel, lines}
		}
		status, next, ok := number(src, start)
		if !ok || next-start != 4 {
			return Report{}, Bad{BadStatus, lines}
		}
		duration, end, ok := number(src, next)
		if !ok {
			return Report{}, Bad{BadDuration, lines}
		}
		if end == len(src) || src[end] == ' ' || src[end] == '\n' {
			return Report{}, Bad{BadPath, lines}
		}
		for end < len(src) && src[end] != '\n' {
			end++
		}
		at = end + 1
		lines++
		if level == Error || status >= 500 && status <= 599 {
			failed++
		}
		slowest = max(slowest, duration)
	}
	return Report{lines, failed, slowest}, nil
}

// Program
func (bad Bad) Error() string {
	fields := [...]string{"level", "status", "duration", "path"}
	return fmt.Sprint("bad ", fields[bad.kind], " on line ", bad.line)
}

func main() {
	src, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	total, err := report(string(src))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(total.lines, total.failed, total.slowest)
}
