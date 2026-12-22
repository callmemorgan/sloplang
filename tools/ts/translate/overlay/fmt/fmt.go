// Package fmt covers the verbs that the translated programs use.
package fmt

import (
	"io"
	"os"
	"slop"
	"strconv"
)

type Stringer interface{ String() string }

type State interface {
	Write(b []byte) (n int, err error)
	Width() (wid int, ok bool)
	Precision() (prec int, ok bool)
	Flag(c int) bool
}

type Formatter interface{ Format(f State, verb rune) }

type wrapError struct {
	msg string
	err error
}

func (e *wrapError) Error() string { return e.msg }
func (e *wrapError) Unwrap() error { return e.err }

func Errorf(format string, a ...any) error {
	e := &wrapError{msg: Sprintf(format, a...)}
	for _, x := range a {
		if err, ok := x.(error); ok {
			e.err = err
		}
	}
	return e
}

func plain(x any, verb byte, plus bool) string {
	if x == nil {
		return "<nil>"
	}
	if verb == 'v' || verb == 's' || verb == 'q' {
		if e, ok := x.(error); ok {
			return e.Error()
		}
		if s, ok := x.(Stringer); ok {
			return s.String()
		}
	}
	switch slop.Kind(x) {
	case 1:
		return strconv.FormatBool(slop.Word(x) != 0)
	case 2:
		return strconv.FormatInt(int64(slop.Word(x)), 10)
	case 3:
		return strconv.FormatUint(uint64(slop.Word(x)), 10)
	case 4:
		return strconv.FormatFloat(slop.Real(x), 'g', -1, 64)
	case 5:
		return slop.Text(x)
	}
	switch x := x.(type) {
	case []byte:
		return items(len(x), verb, plus, func(i int) any { return x[i] })
	case []string:
		return items(len(x), verb, plus, func(i int) any { return x[i] })
	case []int:
		return items(len(x), verb, plus, func(i int) any { return x[i] })
	case []any:
		return items(len(x), verb, plus, func(i int) any { return x[i] })
	}
	return "?" + slop.TypeName(x)
}

func items(n int, verb byte, plus bool, at func(int) any) string {
	s := "["
	for i := 0; i < n; i++ {
		if i > 0 {
			s += " "
		}
		s += plain(at(i), verb, plus)
	}
	return s + "]"
}

func pad(s string, width int, left, zero bool) string {
	for n := len([]rune(s)); n < width; n++ {
		if left {
			s += " "
		} else if zero {
			if len(s) > 0 && s[0] == '-' {
				s = "-0" + s[1:]
			} else {
				s = "0" + s
			}
		} else {
			s = " " + s
		}
	}
	return s
}

func Sprintf(format string, a ...any) string {
	out := []byte{}
	next := 0
	for i := 0; i < len(format); i++ {
		c := format[i]
		if c != '%' {
			out = append(out, c)
			continue
		}
		i++
		left, zero, plus, sharp := false, false, false, false
	flags:
		for ; i < len(format); i++ {
			switch format[i] {
			case '-':
				left = true
			case '0':
				zero = true
			case '+':
				plus = true
			case '#':
				sharp = true
			case ' ':
			default:
				break flags
			}
		}
		width, prec := 0, -1
		if i < len(format) && format[i] == '*' {
			width = int(slop.Word(a[next]))
			next++
			i++
		}
		for ; i < len(format) && format[i] >= '0' && format[i] <= '9'; i++ {
			width = width*10 + int(format[i]-'0')
		}
		if i < len(format) && format[i] == '.' {
			prec = 0
			for i++; i < len(format) && format[i] >= '0' && format[i] <= '9'; i++ {
				prec = prec*10 + int(format[i]-'0')
			}
		}
		if i < len(format) && format[i] == '[' {
			n := 0
			for i++; format[i] != ']'; i++ {
				n = n*10 + int(format[i]-'0')
			}
			next = n - 1
			i++
		}
		if i >= len(format) {
			out = append(out, "%!(NOVERB)"...)
			break
		}
		verb := format[i]
		if verb == '%' {
			out = append(out, '%')
			continue
		}
		if next >= len(a) {
			out = append(out, "%!"+string(rune(verb))+"(MISSING)"...)
			continue
		}
		x := a[next]
		next++
		s := ""
		if b, ok := x.([]byte); ok && (verb == 's' || verb == 'q' || verb == 'x' || verb == 'X') {
			x = string(b)
		}
		k := slop.Kind(x)
		switch verb {
		case 'T':
			s = slop.TypeName(x)
		case 'q':
			if k == 2 {
				s = strconv.QuoteRune(rune(slop.Word(x)))
			} else {
				s = strconv.Quote(plain(x, 's', false))
			}
		case 'x', 'X', 'o', 'b':
			base := 16
			if verb == 'o' {
				base = 8
			} else if verb == 'b' {
				base = 2
			}
			if k == 5 {
				for _, b := range []byte(slop.Text(x)) {
					s += string("0123456789abcdef"[b>>4]) + string("0123456789abcdef"[b&15])
				}
			} else if k == 2 {
				s = strconv.FormatInt(int64(slop.Word(x)), base)
			} else {
				s = strconv.FormatUint(uint64(slop.Word(x)), base)
			}
			if verb == 'X' {
				up := []byte(s)
				for i, c := range up {
					if c >= 'a' && c <= 'z' {
						up[i] = c - 32
					}
				}
				s = string(up)
			}
			if sharp && verb == 'x' {
				s = "0x" + s
			}
		case 'c':
			s = string(rune(slop.Word(x)))
		case 'U':
			s = strconv.FormatInt(int64(slop.Word(x)), 16)
			s = "U+" + pad(s, 4, false, true)
		case 'f', 'e', 'g':
			if prec < 0 && verb != 'g' {
				prec = 6
			}
			s = strconv.FormatFloat(slop.Real(x), verb, prec, 64)
		case 'd':
			s = plain(x, 'd', plus)
			if plus && len(s) > 0 && s[0] != '-' {
				s = "+" + s
			}
		default:
			s = plain(x, verb, plus)
			if prec >= 0 && prec < len(s) && verb == 's' {
				s = s[:prec]
			}
		}
		out = append(out, pad(s, width, left, zero)...)
	}
	return string(out)
}

func Sprint(a ...any) string {
	s := ""
	for i, x := range a {
		if i > 0 && slop.Kind(x) != 5 && slop.Kind(a[i-1]) != 5 {
			s += " "
		}
		s += plain(x, 'v', false)
	}
	return s
}

func Sprintln(a ...any) string {
	s := ""
	for i, x := range a {
		if i > 0 {
			s += " "
		}
		s += plain(x, 'v', false)
	}
	return s + "\n"
}

func Fprintf(w io.Writer, format string, a ...any) (int, error) {
	return w.Write([]byte(Sprintf(format, a...)))
}
func Fprint(w io.Writer, a ...any) (int, error)   { return w.Write([]byte(Sprint(a...))) }
func Fprintln(w io.Writer, a ...any) (int, error) { return w.Write([]byte(Sprintln(a...))) }
func Printf(format string, a ...any) (int, error) {
	return os.Stdout.WriteString(Sprintf(format, a...))
}
func Println(a ...any) (int, error) { return os.Stdout.WriteString(Sprintln(a...)) }
func Print(a ...any) (int, error)   { return os.Stdout.WriteString(Sprint(a...)) }
