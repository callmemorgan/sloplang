package bytealg

import "slop"

func MakeNoZero(n int) []byte { return make([]byte, n) }

func IndexByte(b []byte, c byte) int {
	for i, x := range b {
		if x == c {
			return i
		}
	}
	return -1
}

//slop:find_one(s,c)
func IndexByteString(s string, c byte) int

func Count(b []byte, c byte) int {
	n := 0
	for _, x := range b {
		if x == c {
			n++
		}
	}
	return n
}

func CountString(s string, c byte) int {
	n := 0
	for i := range len(s) {
		if s[i] == c {
			n++
		}
	}
	return n
}

func Compare(a, b []byte) int { return slop.Compare(string(a), string(b)) }

func CompareString(a, b string) int { return slop.Compare(a, b) }
