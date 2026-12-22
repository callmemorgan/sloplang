// Exercises library packages that the translator takes from an overlay or from
// Go's own source.
package main

import (
	"fmt"
	"os"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unsafe"
)

type box[T any] struct{ v T }

func (b *box[T]) set(v T) { b.v = v }

type holder struct{ last any }

func (h *holder) keep[T any](v T) bool {
	var b box[T]
	b.set(v)
	h.last = b.v
	return h.last != nil
}

type inner struct {
	A int
	B string
}
type options struct {
	inner
	C int
}

// files writes, dates and removes a file in the working directory.
func files() {
	const name = "library-test.tmp"
	when := time.Unix(1234567890, 12003000)
	fmt.Println(os.WriteFile(name, []byte("text"), 0o644), os.Chtimes(name, time.Time{}, when))
	s, err := os.Stat(name)
	fmt.Println(err, s.Size(), s.ModTime().Equal(when), s.ModTime().Before(when.Add(1)))
	fmt.Println(os.Remove(name), os.Remove(name) != nil)
	_, err = os.Stat(name)
	fmt.Println(err != nil)
}

func main() {
	files()
	for _, p := range []string{`a`, `a+b`, `^x(\d+)y$`, `[a-c]*|zz`, `\s+`, `(?i)foo\.bar`} {
		re := regexp.MustCompile(p)
		fmt.Println(p, re.MatchString("aab x12y"), re.FindStringSubmatch("x12y"), re.ReplaceAllString("aab zz FOO.bar", "<$0>"))
	}
	s, err := os.Stat("/")
	fmt.Println(err == nil && s.IsDir())
	_, err = os.Stat("/no such file")
	fmt.Println(err)
	fmt.Println(reflect.TypeOf([]int{1}).Kind() == reflect.Slice, reflect.TypeOf("").Kind() == reflect.String, reflect.TypeOf(1.5).Kind() == reflect.Float64, reflect.ValueOf([]string(nil)).IsNil())
	b := []byte("hello")
	fmt.Println(unsafe.String(&b[1], 3))
	h := &holder{}
	fmt.Println(h.keep[int](3))
	fmt.Println(h.last)
	fmt.Println(h.keep("x"))
	fmt.Println(h.last)
	o := options{A: 1, C: 3, B: "b"}
	fmt.Println(o.A, o.B, o.C, (&options{B: "p"}).inner.B)
	var sb strings.Builder
	for i := range 5 {
		sb.WriteString(strings.Repeat("ab", i))
		sb.WriteByte(byte(0xc3))
		sb.WriteByte(0xa9)
		sb.WriteRune('€')
		if i == 2 {
			fmt.Println(sb.String(), sb.Len())
		}
	}
	fmt.Println(sb.String(), sb.Len())
	sb.Reset()
	fmt.Println(sb.String() == "", sb.Len())
	zero := 0.0
	fmt.Println(1/zero, -1/zero, zero/zero, 1/-(1/(1/zero)))
	f := 2.5
	f--
	f++
	fmt.Println(f, strconv.Quote("a\"\n\u00e9"), strconv.FormatFloat(1e21, 'g', -1, 64))
}
