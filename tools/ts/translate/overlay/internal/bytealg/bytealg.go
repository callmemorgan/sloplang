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

func Compare(a, b []byte) int { return slop.Compare(string(a), string(b)) }

func CompareString(a, b string) int { return slop.Compare(a, b) }
