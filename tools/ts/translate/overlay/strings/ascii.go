package strings

// A set of ASCII characters speeds up long searches in Go. Here it would cost
// more memory than it saves time, so searches go through the characters.
type asciiSet struct{}

func (as *asciiSet) contains(c byte) bool              { return false }
func makeASCIISet(chars string) (as asciiSet, ok bool) { return asciiSet{}, false }
func shouldUseASCIISet(bufLen int) bool                { return false }
