package strings

import (
	"unicode"
	"unicode/utf8"
)

// A Builder keeps the pieces and joins them when asked. Text in the
// translated heap is a number, so a piece costs one word whatever its length.
type Builder struct {
	parts []string
	size  int
}

func (b *Builder) String() string {
	if len(b.parts) > 1 {
		b.parts = append(b.parts[:0], join(b.parts))
	}
	if len(b.parts) == 0 {
		return ""
	}
	return b.parts[0]
}

// Tail is String()[from:] without joining what comes before.
func (b *Builder) Tail(from int) string {
	i, n := len(b.parts), b.size
	for n > from {
		i--
		n -= len(b.parts[i])
	}
	return join(b.parts[i:])[from-n:]
}

func (b *Builder) add(s string) {
	if s != "" {
		b.parts = append(b.parts, s)
		b.size += len(s)
	}
}

func (b *Builder) Len() int                          { return b.size }
func (b *Builder) Cap() int                          { return b.size }
func (b *Builder) Reset()                            { b.parts, b.size = nil, 0 }
func (b *Builder) Grow(n int)                        {}
func (b *Builder) Write(p []byte) (int, error)       { b.add(string(p)); return len(p), nil }
func (b *Builder) WriteByte(c byte) error            { b.add(oneByte(c)); return nil }
func (b *Builder) WriteString(s string) (int, error) { b.add(s); return len(s), nil }
func (b *Builder) WriteRune(r rune) (int, error) {
	s := string(r)
	b.add(s)
	return len(s), nil
}

//slop:join_texts(parts)
func join(parts []string) string

//slop:byte_text(c)
func oneByte(c byte) string

func Clone(s string) string { return s }

//slop:find_text(s,substr)
func Index(s, substr string) int

//slop:find_one(s,c)
func IndexByte(s string, c byte) int

func Count(s, substr string) int {
	if len(substr) == 0 {
		return utf8.RuneCountInString(s) + 1
	}
	n := 0
	for {
		i := Index(s, substr)
		if i == -1 {
			return n
		}
		n++
		s = s[i+len(substr):]
	}
}

func IndexRune(s string, r rune) int {
	switch {
	case 0 <= r && r < utf8.RuneSelf:
		return IndexByte(s, byte(r))
	case r == utf8.RuneError:
		for i, r := range s {
			if r == utf8.RuneError {
				return i
			}
		}
		return -1
	case !utf8.ValidRune(r):
		return -1
	}
	return Index(s, string(r))
}

func Join(elems []string, sep string) string {
	var b Builder
	for i, s := range elems {
		if i > 0 {
			b.WriteString(sep)
		}
		b.WriteString(s)
	}
	return b.String()
}

func EqualFold(s, t string) bool {
	for s != "" && t != "" {
		sr, n := utf8.DecodeRuneInString(s)
		tr, m := utf8.DecodeRuneInString(t)
		s, t = s[n:], t[m:]
		if sr == tr {
			continue
		}
		r := unicode.SimpleFold(sr)
		for r != sr && r != tr {
			r = unicode.SimpleFold(r)
		}
		if r != tr {
			return false
		}
	}
	return s == t
}
