// Package json reads and writes JSON without reflection. It knows the basic
// types, slices and maps of strings, and types with their own JSON methods.
package json

import (
	"errors"
	"io"
	"strconv"
	"unicode/utf16"
	"unicode/utf8"
)

type Kind byte

func (k Kind) String() string {
	switch k {
	case 'n':
		return "null"
	case 'f':
		return "false"
	case 't':
		return "true"
	case '"':
		return "string"
	case '0':
		return "number"
	}
	return string(rune(k))
}

type Value []byte

func (v Value) String() string { return string(v) }
func (v Value) Kind() Kind {
	d := &Decoder{s: string(v)}
	return d.PeekKind()
}

type Token struct {
	kind Kind
	text string
}

func (t Token) Kind() Kind     { return t.kind }
func (t Token) String() string { return t.text }

var (
	BeginObject = Token{'{', "{"}
	EndObject   = Token{'}', "}"}
	Null        = Token{'n', "null"}
	BeginArray  = Token{'[', "["}
	EndArray    = Token{']', "]"}
)

func String(s string) Token { return Token{'"', s} }

type Options int

const (
	duplicates    Options = 1
	deterministic Options = 2
)

func AllowDuplicateNames(allow bool) Options { return duplicates }
func Deterministic(v bool) Options           { return deterministic }
func WithIndent(indent string) Options       { return 0 }

type UnmarshalerFrom interface{ UnmarshalJSONFrom(*Decoder) error }
type MarshalerTo interface{ MarshalJSONTo(*Encoder) error }
type Unmarshaler interface{ UnmarshalJSON([]byte) error }
type Marshaler interface{ MarshalJSON() ([]byte, error) }

var errSyntax = errors.New("invalid JSON")
var errType = errors.New("JSON value of another type")

// A Decoder reads one token or value at a time. It skips commas and colons
// after checking that they are where they belong.
type Decoder struct {
	s     string
	at    int
	stack []byte // '[' and '{', and ':' while an object waits for a value
	first bool   // nothing read yet inside the innermost bracket
}

func NewDecoder(r io.Reader) *Decoder {
	b, _ := io.ReadAll(r)
	return &Decoder{s: string(b)}
}

func (d *Decoder) space() {
	for d.at < len(d.s) {
		switch d.s[d.at] {
		case ' ', '\t', '\n', '\r':
			d.at++
		default:
			return
		}
	}
}

// next moves to the start of the next token. False means a syntax error.
func (d *Decoder) next() bool {
	d.space()
	if len(d.stack) == 0 || d.at >= len(d.s) {
		return d.at < len(d.s)
	}
	c := d.s[d.at]
	switch d.stack[len(d.stack)-1] {
	case ':':
		if c == ':' {
			d.at++
			d.space()
			return d.at < len(d.s)
		}
		return false
	default:
		if c == ']' || c == '}' {
			return true
		}
		if d.first {
			return c != ','
		}
		if c != ',' {
			return false
		}
		d.at++
		d.space()
		return d.at < len(d.s) && d.s[d.at] != ']' && d.s[d.at] != '}'
	}
}

func (d *Decoder) PeekKind() Kind {
	at := d.at
	ok := d.next()
	k := Kind(0)
	if ok {
		k = Kind(d.s[d.at])
		if k == '-' || k >= '0' && k <= '9' {
			k = '0'
		}
	}
	d.at = at
	return k
}

// after records that a value ended.
func (d *Decoder) after() {
	d.first = false
	if n := len(d.stack); n > 0 {
		switch d.stack[n-1] {
		case ':':
			d.stack[n-1] = '{'
		case '{':
			d.stack[n-1] = ':'
		}
	}
}

func (d *Decoder) word(w string) bool {
	if len(d.s)-d.at >= len(w) && d.s[d.at:d.at+len(w)] == w {
		d.at += len(w)
		return true
	}
	return false
}

func (d *Decoder) ReadToken() (Token, error) {
	if !d.next() {
		return Token{}, errSyntax
	}
	c := d.s[d.at]
	if n := len(d.stack); n > 0 && d.stack[n-1] == '{' && c != '"' && c != '}' {
		return Token{}, errSyntax
	}
	switch c {
	case '[', '{':
		d.at++
		d.stack = append(d.stack, c)
		d.first = true
		return Token{Kind(c), string(rune(c))}, nil
	case ']', '}':
		n := len(d.stack)
		if n == 0 || d.stack[n-1] != c-2 {
			return Token{}, errSyntax
		}
		d.at++
		d.stack = d.stack[:n-1]
		d.after()
		return Token{Kind(c), string(rune(c))}, nil
	case '"':
		s, ok := d.text()
		if !ok {
			return Token{}, errSyntax
		}
		d.after()
		return Token{'"', s}, nil
	case 'n', 't', 'f':
		for _, w := range [...]string{"null", "true", "false"} {
			if d.word(w) {
				d.after()
				return Token{Kind(c), w}, nil
			}
		}
		return Token{}, errSyntax
	}
	start := d.at
	if !d.number() {
		return Token{}, errSyntax
	}
	d.after()
	return Token{'0', d.s[start:d.at]}, nil
}

func (d *Decoder) digits() bool {
	start := d.at
	for d.at < len(d.s) && d.s[d.at] >= '0' && d.s[d.at] <= '9' {
		d.at++
	}
	return d.at > start
}

func (d *Decoder) number() bool {
	if d.s[d.at] == '-' {
		d.at++
	}
	if d.at < len(d.s) && d.s[d.at] == '0' {
		d.at++
	} else if !d.digits() {
		return false
	}
	if d.at < len(d.s) && d.s[d.at] == '.' {
		d.at++
		if !d.digits() {
			return false
		}
	}
	if d.at < len(d.s) && (d.s[d.at] == 'e' || d.s[d.at] == 'E') {
		d.at++
		if d.at < len(d.s) && (d.s[d.at] == '+' || d.s[d.at] == '-') {
			d.at++
		}
		return d.digits()
	}
	return true
}

func (d *Decoder) hex4() (rune, bool) {
	if len(d.s)-d.at < 4 {
		return 0, false
	}
	n, err := strconv.ParseUint(d.s[d.at:d.at+4], 16, 32)
	d.at += 4
	return rune(n), err == nil
}

func (d *Decoder) text() (string, bool) {
	d.at++
	start := d.at
	for d.at < len(d.s) && d.s[d.at] != '"' && d.s[d.at] != '\\' && d.s[d.at] >= ' ' {
		d.at++
	}
	if d.at < len(d.s) && d.s[d.at] == '"' {
		d.at++
		return d.s[start : d.at-1], utf8.ValidString(d.s[start : d.at-1])
	}
	out := []byte(d.s[start:d.at])
	for d.at < len(d.s) {
		c := d.s[d.at]
		d.at++
		switch {
		case c == '"':
			return string(out), utf8.Valid(out)
		case c < ' ':
			return "", false
		case c != '\\':
			out = append(out, c)
			continue
		}
		if d.at == len(d.s) {
			return "", false
		}
		c = d.s[d.at]
		d.at++
		switch c {
		case '"', '\\', '/':
			out = append(out, c)
		case 'b':
			out = append(out, '\b')
		case 'f':
			out = append(out, '\f')
		case 'n':
			out = append(out, '\n')
		case 'r':
			out = append(out, '\r')
		case 't':
			out = append(out, '\t')
		case 'u':
			r, ok := d.hex4()
			if !ok {
				return "", false
			}
			if utf16.IsSurrogate(r) {
				if !d.word("\\u") {
					return "", false
				}
				low, ok := d.hex4()
				if !ok {
					return "", false
				}
				if r = utf16.DecodeRune(r, low); r == utf8.RuneError {
					return "", false
				}
			}
			out = utf8.AppendRune(out, r)
		default:
			return "", false
		}
	}
	return "", false
}

func (d *Decoder) SkipValue() error {
	depth := 0
	for {
		t, err := d.ReadToken()
		if err != nil {
			return err
		}
		switch t.kind {
		case '[', '{':
			depth++
		case ']', '}':
			depth--
		}
		if depth <= 0 {
			return nil
		}
	}
}

func (d *Decoder) ReadValue() (Value, error) {
	if !d.next() {
		return nil, errSyntax
	}
	start := d.at
	// Let SkipValue see the same separator again as already passed.
	n := len(d.stack)
	if n > 0 && d.stack[n-1] == ':' {
		d.stack[n-1] = '['
		d.first = true
		err := d.SkipValue()
		d.stack[n-1] = '{'
		return Value(d.s[start:d.at]), err
	}
	d.first = true
	err := d.SkipValue()
	return Value(d.s[start:d.at]), err
}

func Unmarshal(in []byte, out any, opts ...Options) error {
	d := &Decoder{s: string(in)}
	if err := UnmarshalDecode(d, out); err != nil {
		return err
	}
	d.space()
	if d.at < len(d.s) {
		return errSyntax
	}
	return nil
}

func UnmarshalRead(in io.Reader, out any, opts ...Options) error {
	return UnmarshalDecode(NewDecoder(in), out)
}

func UnmarshalDecode(d *Decoder, out any, opts ...Options) error {
	switch out := out.(type) {
	case UnmarshalerFrom:
		return out.UnmarshalJSONFrom(d)
	case Unmarshaler:
		v, err := d.ReadValue()
		if err != nil {
			return err
		}
		return out.UnmarshalJSON(v)
	case *Value:
		v, err := d.ReadValue()
		*out = v
		return err
	case *any:
		v, err := d.anything()
		*out = v
		return err
	case *string:
		return scalar(d, '"', out, func(s string) string { return s })
	case *bool:
		if d.PeekKind() == 'f' {
			return scalar(d, 'f', out, func(string) bool { return false })
		}
		return scalar(d, 't', out, func(string) bool { return true })
	case *float64:
		return scalar(d, '0', out, func(s string) float64 { x, _ := strconv.ParseFloat(s, 64); return x })
	case *int:
		return scalar(d, '0', out, func(s string) int { x, _ := strconv.Atoi(s); return x })
	case *[]string:
		return list(d, out)
	case *map[string]string:
		return table(d, out)
	case *map[string]any:
		return table(d, out)
	}
	panic("no JSON decoder for this type")
}

func scalar[T any](d *Decoder, k Kind, out *T, read func(string) T) error {
	switch d.PeekKind() {
	case k:
		t, err := d.ReadToken()
		if err != nil {
			return err
		}
		*out = read(t.text)
		return nil
	case 'n':
		var zero T
		*out = zero
		return d.SkipValue()
	}
	if err := d.SkipValue(); err != nil {
		return err
	}
	return errType
}

func list[T any](d *Decoder, out *[]T) error {
	if d.PeekKind() != '[' {
		if d.PeekKind() == 'n' {
			*out = nil
		} else if err := d.SkipValue(); err == nil {
			return errType
		}
		return d.SkipValue()
	}
	if _, err := d.ReadToken(); err != nil {
		return err
	}
	items := []T{}
	for d.PeekKind() != ']' {
		var item T
		if err := UnmarshalDecode(d, &item); err != nil {
			return err
		}
		items = append(items, item)
	}
	*out = items
	_, err := d.ReadToken()
	return err
}

func table[T any](d *Decoder, out *map[string]T) error {
	*out = map[string]T{}
	return d.Fields(func(name string) error {
		var item T
		if err := UnmarshalDecode(d, &item); err != nil {
			return err
		}
		(*out)[name] = item
		return nil
	})
}

// Fields calls f before each value of an object, which f must read.
func (d *Decoder) Fields(f func(name string) error) error {
	k := d.PeekKind()
	if k == 'n' {
		return d.SkipValue()
	}
	if k != '{' {
		if err := d.SkipValue(); err != nil {
			return err
		}
		return errType
	}
	if _, err := d.ReadToken(); err != nil {
		return err
	}
	for d.PeekKind() != '}' {
		name, err := d.ReadToken()
		if err != nil {
			return err
		}
		if err := f(name.text); err != nil {
			return err
		}
	}
	_, err := d.ReadToken()
	return err
}

func (d *Decoder) anything() (any, error) {
	switch d.PeekKind() {
	case '[':
		var items []any
		err := list(d, &items)
		return items, err
	case '{':
		var m map[string]any
		err := table(d, &m)
		return m, err
	}
	t, err := d.ReadToken()
	if err != nil {
		return nil, err
	}
	switch t.kind {
	case '"':
		return t.text, nil
	case 't':
		return true, nil
	case 'f':
		return false, nil
	case '0':
		return strconv.ParseFloat(t.text, 64)
	}
	return nil, nil
}

// An Encoder writes values without extra space, or with each item on a line of
// its own if it has an indent.
type Encoder struct {
	out    []byte
	stack  []byte
	count  []int
	indent string
}

func (e *Encoder) line() {
	if e.indent != "" {
		e.out = append(e.out, '\n')
		for range e.stack {
			e.out = append(e.out, e.indent...)
		}
	}
}

func (e *Encoder) before() {
	n := len(e.stack)
	if n == 0 {
		return
	}
	if e.stack[n-1] == '{' && e.count[n-1]%2 == 1 {
		e.out = append(e.out, ':')
		if e.indent != "" {
			e.out = append(e.out, ' ')
		}
	} else {
		if e.count[n-1] > 0 {
			e.out = append(e.out, ',')
		}
		e.line()
	}
	e.count[n-1]++
}

func (e *Encoder) WriteToken(t Token) error {
	switch t.kind {
	case '}', ']':
		n := len(e.stack)
		if n == 0 {
			return errSyntax
		}
		some := e.count[n-1] > 0
		e.stack, e.count = e.stack[:n-1], e.count[:n-1]
		if some {
			e.line()
		}
		e.out = append(e.out, byte(t.kind))
		return nil
	case '"':
		e.before()
		e.quote(t.text)
		return nil
	}
	e.before()
	e.out = append(e.out, t.text...)
	if t.kind == '{' || t.kind == '[' {
		e.stack, e.count = append(e.stack, byte(t.kind)), append(e.count, 0)
	}
	return nil
}

func (e *Encoder) WriteValue(v Value) error {
	e.before()
	e.out = append(e.out, v...)
	return nil
}

func (e *Encoder) quote(s string) {
	const digits = "0123456789abcdef"
	e.out = append(e.out, '"')
	for _, r := range s {
		switch {
		case r == '"' || r == '\\':
			e.out = append(e.out, '\\', byte(r))
		case r == '\b':
			e.out = append(e.out, '\\', 'b')
		case r == '\f':
			e.out = append(e.out, '\\', 'f')
		case r == '\n':
			e.out = append(e.out, '\\', 'n')
		case r == '\r':
			e.out = append(e.out, '\\', 'r')
		case r == '\t':
			e.out = append(e.out, '\\', 't')
		case r < ' ':
			e.out = append(e.out, '\\', 'u', '0', '0', digits[r>>4], digits[r&15])
		default:
			e.out = utf8.AppendRune(e.out, r)
		}
	}
	e.out = append(e.out, '"')
}

func Marshal(in any, opts ...Options) ([]byte, error) {
	e := &Encoder{}
	err := MarshalEncode(e, in)
	return e.out, err
}

func MarshalWrite(out io.Writer, in any, opts ...Options) error {
	b, err := Marshal(in)
	if err == nil {
		_, err = out.Write(b)
	}
	return err
}

// MarshalIndent is never called with a prefix.
func MarshalIndent(in any, prefix, indent string) ([]byte, error) {
	e := &Encoder{indent: indent}
	err := MarshalEncode(e, in)
	return e.out, err
}

func MarshalEncode(e *Encoder, in any, opts ...Options) error {
	switch in := in.(type) {
	case nil:
		return e.WriteToken(Null)
	case MarshalerTo:
		return in.MarshalJSONTo(e)
	case Marshaler:
		b, err := in.MarshalJSON()
		if err != nil {
			return err
		}
		return e.WriteValue(b)
	case Value:
		return e.WriteValue(in)
	case string:
		return e.WriteToken(Token{'"', in})
	case bool:
		return e.WriteValue(Value(strconv.FormatBool(in)))
	case int:
		return e.WriteValue(Value(strconv.Itoa(in)))
	case float64:
		return e.WriteValue(Value(strconv.FormatFloat(in, 'g', -1, 64)))
	case []any:
		return ListTo(e, in, func(x any) error { return MarshalEncode(e, x) })
	case []string:
		e.WriteToken(BeginArray)
		for _, s := range in {
			e.WriteToken(Token{'"', s})
		}
		return e.WriteToken(EndArray)
	}
	panic("no JSON encoder for this type")
}

func MarshalIndentWrite(out io.Writer, in any, prefix, indent string) error {
	b, err := MarshalIndent(in, prefix, indent)
	if err == nil {
		_, err = out.Write(b)
	}
	return err
}

// Field writes one name and value of an object.
func (e *Encoder) Field(name string, v any) error {
	e.WriteToken(Token{'"', name})
	return MarshalEncode(e, v)
}

// ListTo writes an array, with put writing each item.
func ListTo[T any](e *Encoder, items []T, put func(T) error) error {
	e.WriteToken(BeginArray)
	for _, x := range items {
		if err := put(x); err != nil {
			return err
		}
	}
	return e.WriteToken(EndArray)
}

// ListFrom reads an array, with get reading each item.
func ListFrom[T any](d *Decoder, out *[]T, get func(*T) error) error {
	switch d.PeekKind() {
	case 'n':
		*out = nil
		return d.SkipValue()
	case '[':
		d.ReadToken()
	default:
		if err := d.SkipValue(); err != nil {
			return err
		}
		return errType
	}
	items := []T{}
	for d.PeekKind() != ']' {
		var item T
		if err := get(&item); err != nil {
			return err
		}
		items = append(items, item)
	}
	*out = items
	_, err := d.ReadToken()
	return err
}

// NumberTo and NumberFrom handle integers of any named type, and TextTo and
// TextFrom strings.
func NumberTo[T ~int | ~int32](e *Encoder, x T) error {
	return e.WriteValue(Value(strconv.Itoa(int(x))))
}
func NumberFrom[T ~int | ~int32](d *Decoder, out *T) error {
	return scalar(d, '0', out, func(s string) T { x, _ := strconv.Atoi(s); return T(x) })
}
func TextTo[T ~string](e *Encoder, x T) error { return e.WriteToken(String(string(x))) }
func TextFrom[T ~string](d *Decoder, out *T) error {
	return scalar(d, '"', out, func(s string) T { return T(s) })
}
