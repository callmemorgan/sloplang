package fmt

import (
	"errors"
	"io"
	"unicode"
	"unicode/utf8"
)

type ScanState interface {
	ReadRune() (r rune, size int, err error)
	UnreadRune() error
	SkipSpace()
	Token(skipSpace bool, f func(rune) bool) (token []byte, err error)
	Width() (wid int, ok bool)
	Read(buf []byte) (n int, err error)
}

type Scanner interface {
	Scan(state ScanState, verb rune) error
}

type scanText struct {
	text     string
	at, last int
}

func (s *scanText) ReadRune() (rune, int, error) {
	if s.at >= len(s.text) {
		return 0, 0, io.EOF
	}
	r, n := utf8.DecodeRuneInString(s.text[s.at:])
	s.at, s.last = s.at+n, s.at
	return r, n, nil
}

func (s *scanText) UnreadRune() error {
	s.at = s.last
	return nil
}

func (s *scanText) SkipSpace() {
	for {
		r, _, err := s.ReadRune()
		if err != nil {
			return
		}
		if !unicode.IsSpace(r) {
			s.UnreadRune()
			return
		}
	}
}

func (s *scanText) Token(skipSpace bool, f func(rune) bool) ([]byte, error) {
	if skipSpace {
		s.SkipSpace()
	}
	from := s.at
	for {
		r, _, err := s.ReadRune()
		if err != nil {
			break
		}
		if !f(r) {
			s.UnreadRune()
			break
		}
	}
	return []byte(s.text[from:s.at]), nil
}

func (s *scanText) Width() (int, bool) { return 0, false }
func (s *scanText) Read([]byte) (int, error) {
	return 0, errors.New("ScanState's Read should not be called")
}

// Sscan only knows values that scan themselves, such as a big.Int.
func Sscan(text string, a ...any) (int, error) {
	s := &scanText{text: text}
	for i, x := range a {
		v, ok := x.(Scanner)
		if !ok {
			return i, errors.New("can't scan type")
		}
		if err := v.Scan(s, 'v'); err != nil {
			return i, err
		}
	}
	return len(a), nil
}
