package sort

import (
	"math/bits"
	"slop"
)

func Slice(x any, less func(i, j int) bool) {
	n := slop.Len(x)
	pdqsort_func(lessSwap{less, func(i, j int) { slop.Swap(x, i, j) }}, 0, n, bits.Len(uint(n)))
}

func SliceStable(x any, less func(i, j int) bool) {
	stable_func(lessSwap{less, func(i, j int) { slop.Swap(x, i, j) }}, slop.Len(x))
}
