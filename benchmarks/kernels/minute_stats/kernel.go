package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
)

type Sample struct{ second, value uint32 }

type Window struct {
	count                    int
	minute, low, high, total uint32
}

type OutOfOrder struct{ row int }

// Open an empty window for one minute.
func start(minute uint32) Window {
	return Window{minute: minute, low: math.MaxUint32}
}

// Add one sample to a window. A total that no longer fits stays at the largest u32.
func add(window *Window, value uint32) {
	window.count++
	window.low = min(window.low, value)
	window.high = max(window.high, value)
	window.total += min(value, math.MaxUint32-window.total)
}

// Make one window for each minute that has samples. Seconds must not go down.
func summarize(samples []Sample) ([]Window, error) {
	var windows []Window
	open := start(0)
	before := uint32(0)
	for row, sample := range samples {
		if sample.second < before {
			return nil, OutOfOrder{row}
		}
		before = sample.second
		minute := sample.second / 60
		if minute != open.minute {
			if open.count > 0 {
				windows = append(windows, open)
			}
			open = start(minute)
		}
		add(&open, sample.value)
	}
	if open.count > 0 {
		windows = append(windows, open)
	}
	return windows, nil
}

// Program
func (e OutOfOrder) Error() string {
	return fmt.Sprint("out of order at row ", e.row)
}

func main() {
	in := bufio.NewReader(os.Stdin)
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	var samples []Sample
	for {
		var x Sample
		if _, err := fmt.Fscan(in, &x.second, &x.value); err != nil {
			break
		}
		samples = append(samples, x)
	}
	windows, err := summarize(samples)
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	for _, w := range windows {
		fmt.Fprintln(out, w.minute, w.count, w.low, w.high, w.total)
	}
}
