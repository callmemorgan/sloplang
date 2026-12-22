package jsnum

import (
	"math"
	"strconv"
)

// The original asks the json package, which needs reflection.
func (n Number) String() string {
	switch {
	case n.IsNaN():
		return "NaN"
	case n.IsInf():
		if n < 0 {
			return "-Infinity"
		}
		return "Infinity"
	}
	if MinSafeInteger <= n && n <= MaxSafeInteger {
		if i := int64(n); float64(i) == float64(n) {
			return strconv.FormatInt(i, 10)
		}
	}
	f := float64(n)
	format := byte('f')
	if a := math.Abs(f); a != 0 && (a < 1e-6 || a >= 1e21) {
		format = 'e'
	}
	b := strconv.FormatFloat(f, format, -1, 64)
	if k := len(b); format == 'e' && k >= 4 && b[k-4] == 'e' && (b[k-3] == '-' || b[k-3] == '+') && b[k-2] == '0' {
		b = b[:k-2] + b[k-1:]
	}
	return b
}
