// Exercises library packages that the translator takes from an overlay or from
// Go's own source.
package main

import (
	"archive/zip"
	"bytes"
	"context"
	_ "embed"
	"errors"
	"flag"
	"fmt"
	"go/token"
	"io"
	"math"
	"math/big"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
	"unsafe"
)

//go:embed note.txt
var note string

var (
	//go:embed "note.*"
	noteBytes []byte
	firstWord = note[:4]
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

type (
	ids  []int
	tags []string
	key  []byte
	list []any
)

func (t tags) String() string { return strings.Join(t, "+") }

// These are values for flags.
func (t *tags) Set(s string) error { *t = append(*t, s); return nil }

type pair struct{ a, b int }

func (p *pair) String() string   { return fmt.Sprintf("%d:%d", p.a, p.b) }
func (p *pair) Set(string) error { p.b++; return nil }

type flat [2]int

func (f flat) String() string   { return fmt.Sprint(f[0] + f[1]) }
func (f flat) Set(string) error { return nil }

type code int

func (c code) Error() string { return fmt.Sprint("code ", int(c)) }

// unsure sets the target of errors.As and says that it doesn't match.
type unsure struct{ error }

func (unsure) As(to any) bool { *to.(*code) = 7; return false }

// zipped puts a file into a zip file and reads it again.
func zipped() {
	var b bytes.Buffer
	w := zip.NewWriter(&b)
	f, err := w.CreateHeader(&zip.FileHeader{Name: "a.txt", Method: zip.Store})
	fmt.Println(err)
	io.WriteString(f, "hello")
	fmt.Println(w.Close(), b.Len())
	r, err := zip.NewReader(bytes.NewReader(b.Bytes()), int64(b.Len()))
	fmt.Println(err, r.File[0].Name)
	in, err := r.File[0].Open()
	fmt.Println(err)
	text, err := io.ReadAll(in)
	fmt.Println(string(text), err)
}

// empty asks package reflect for a length.
func empty(x any) bool {
	switch v := reflect.ValueOf(x); v.Kind() {
	case reflect.String, reflect.Slice, reflect.Map:
		return v.Len() == 0
	}
	return false
}

// files writes, dates and removes a file in the working directory.
func files() {
	const name = "library-test.tmp"
	when := time.Unix(1234567890, 12003000)
	fmt.Println(os.WriteFile(name, []byte("text"), 0o644), os.Chtimes(name, time.Time{}, when))
	s, err := os.Stat(name)
	fmt.Println(err, s.Size(), s.ModTime().Equal(when), s.ModTime().Before(when.Add(1)))
	_, err = os.ReadDir(name)
	fmt.Println(err, os.MkdirAll(name+"/deep", 0o755))
	fmt.Println(os.Remove(name), os.Remove(name) != nil)
	fmt.Println(os.Mkdir(name, 0o755), os.Mkdir(name+"/deep", 0o755), os.Remove(name), os.Remove(name+"/deep"), os.Remove(name))
	_, err = os.Stat(name)
	fmt.Println(err != nil)
}

func main() {
	files()
	fmt.Printf("%q %q %d\n", note, firstWord, noteBytes)
	for _, p := range []string{`a`, `a+b`, `^x(\d+)y$`, `[a-c]*|zz`, `\s+`, `(?i)foo\.bar`} {
		re := regexp.MustCompile(p)
		fmt.Println(p, re.MatchString("aab x12y"), re.FindStringSubmatch("x12y"), re.ReplaceAllString("aab zz FOO.bar", "<$0>"))
	}
	s, err := os.Stat("/")
	fmt.Println(err == nil && s.IsDir())
	_, err = os.Stat("/no such file")
	fmt.Println(err)
	fmt.Println(reflect.TypeOf([]int{1}).Kind() == reflect.Slice, reflect.TypeOf("").Kind() == reflect.String, reflect.TypeOf(1.5).Kind() == reflect.Float64, reflect.ValueOf([]string(nil)).IsNil())
	fmt.Println(reflect.TypeOf("").Kind(), reflect.Ptr, reflect.TypeFor[error](), reflect.TypeFor[error]().Kind(), reflect.ValueOf(5).String(), reflect.ValueOf(tags{"a"}).String())
	fmt.Println(reflect.ValueOf(5), reflect.ValueOf([]any{"a", 2.5}), reflect.ValueOf(tags{"a", "b"}), reflect.Value{}, []any{reflect.ValueOf(5)})
	b := []byte("hello")
	fmt.Println(unsafe.String(&b[1], 3))
	fmt.Println(bytes.Count([]byte("cheese"), []byte("e")), len(bytes.Split([]byte("a,b,,c"), []byte(","))))
	words, numbers := []string{"a", `b"c`, ""}, []int{1, -20, 300}
	fmt.Printf("%q|%4s|%x|%v|%04d|%-4d|%+d|%c|%T\n", words, words, words, words, numbers, numbers, numbers, []int{65, 66}, numbers)
	fmt.Printf("%q|%4d|%s|%U|%+.1f|%+x|%+v\n", []any{"x", 'y', words}, b, b, []int{0x1F600, 65}, 2.5, 10, 7)
	fmt.Printf("%.1s|%.3q|%5.2s|%.2v|%.1s|%.0s|%.9s\n", "✓é", "aé✓b", "éé✓", "é✓é", words, "x", "é")
	fmt.Printf("%#x|%+08.2f|% d|%#U|% x|%#q|%+q|%#v|%#v|%[3]*[1]d\n", -255, 2.5, 5, 'é', "é✓", `a"b`, "é", words, []any{"a", nil, uint8(7)})
	fmt.Printf("%d|%s|%z|%d|%w|%x|%v\n", "text", 5, true, []any{1, "x", nil}, 1, big.NewInt(-255), (*holder)(nil))
	fmt.Printf("%d %d", 1)
	fmt.Printf("%d|%!|%.2f\n", 1, 2, "more")
	var kept sync.Map
	kept.Store("a", [2]int{1, 2})
	old, had := kept.Swap("a", [2]int{3, 4})
	fmt.Println(old == any([2]int{1, 2}), had, kept.CompareAndSwap("a", old, 5), kept.CompareAndSwap("a", [2]int{3, 4}, nil))
	fmt.Println(kept.CompareAndDelete("b", nil), kept.CompareAndDelete("a", 5), kept.CompareAndDelete("a", nil), kept.CompareAndDelete("a", nil))
	pool := sync.Pool{New: func() any { return "new" }}
	pool.Put(nil)
	fmt.Println(pool.Get())
	var lock sync.Mutex
	fmt.Println(lock.TryLock(), lock.TryLock())
	lock.Unlock()
	fmt.Println(lock.TryLock())
	var many sync.RWMutex
	many.RLock()
	fmt.Println(many.TryLock(), many.TryRLock())
	many.RUnlock()
	many.RLocker().Unlock()
	fmt.Println(many.TryLock(), many.TryRLock())
	count, whole := int32(5), atomic.Value{}
	fmt.Println(atomic.CompareAndSwapInt32(&count, 5, 6), atomic.SwapInt32(&count, 12), atomic.AndInt32(&count, 9), atomic.OrInt32(&count, 1))
	whole.Store([2]int{1, 2})
	fmt.Println(count, whole.CompareAndSwap([2]int{1, 3}, [2]int{}), whole.CompareAndSwap([2]int{1, 2}, [2]int{4, 5}), whole.Swap([2]int{}).([2]int)[1])
	small, flags := map[string]int{"a": 1}, flag.NewFlagSet("name", flag.ContinueOnError)
	delete(small, "a")
	fmt.Println(empty("abc"), empty(""), empty([]int{1}), empty(ids{}), empty(small), empty(map[int]int{1: 1}))
	size := flags.Int("size", 5, "how many")
	flags.Bool("quiet", false, "print `nothing`")
	flags.Duration("wait", time.Second, "")
	fmt.Println(flags.Parse([]string{"-size=7", "rest"}), *size, flags.Args())
	flags.SetOutput(os.Stdout)
	flags.Var(&tags{}, "tags", "some tags")
	flags.Var(&pair{}, "none", "a zero pair")
	flags.Var(&pair{1, 2}, "pair", "a pair")
	flags.Var(flat{}, "flat", "an array")
	fmt.Println(flags.Parse([]string{"-other"}))
	fmt.Println(flags.Set("none", "1"), flags.Lookup("none").Value, flags.Set("other", "1"))
	found, ok := errors.AsType[code](unsure{})
	fmt.Println(int(found), ok)
	zipped()
	ctx := context.WithValue(context.WithValue(context.TODO(), code(1), "one"), [1]int{2}, 2.5)
	fmt.Println(ctx, ctx.Value(code(1)), ctx.Value([1]int{2}), ctx.Value(1))
	fmt.Println(regexp.QuoteMeta("1+1=2 (a.b)"), token.Lookup("func"), token.Lookup("fun"))
	fmt.Println(ids{1, 2}, tags{"a", "b"}, list{1, "x", nil}, key("ab"), ids(nil), []any{ids{3}, key("c")})
	fmt.Printf("%v|%q|%s|%x|%#v|%#v|%#v|%03d|%T\n", key("ab"), key("ab"), key("ab"), key("ab"), key("ab"), []any{[]byte("ab"), key("c")}, []byte("ab"), ids{4, 5}, ids{})
	h := &holder{}
	fmt.Println(h.keep[int](3))
	fmt.Println(h.last)
	fmt.Println(h.keep("x"))
	fmt.Println(h.last)
	o := options{A: 1, C: 3, B: "b"}
	fmt.Println(o.A, o.B, o.C, (&options{B: "p"}).inner.B)
	less := func(i, j int) bool { return words[i] < words[j] }
	fmt.Println(sort.SliceIsSorted(words, less))
	sort.Slice(words, less)
	fmt.Println(sort.SliceIsSorted(words, less), words)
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
	sb.Grow(20)
	fmt.Println(sb.Len(), sb.Cap() >= 20)
	drop := func(r rune) rune {
		if r == ' ' || r == 'é' {
			return -1
		}
		return r
	}
	fmt.Println(strings.Map(drop, " a bé"), strings.Map(drop, "é"), strings.Map(drop, "ab"), strings.ToValidUTF8("\xffa\xffb", ""))
	near, err := filepath.Rel("/a/b", "/a/c/d")
	fmt.Println(near, err)
	zero := 0.0
	fmt.Println(1/zero, -1/zero, zero/zero, 1/-(1/(1/zero)))
	fmt.Println(math.Exp(0.5), math.Exp(-745), math.Log(1.3), math.Pow(3.7, 1.3))
	f := 2.5
	f--
	f++
	fmt.Println(f, strconv.Quote("a\"\n\u00e9"), strconv.FormatFloat(1e21, 'g', -1, 64))
}
