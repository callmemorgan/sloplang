// Exercises library packages that the translator takes from an overlay or from
// Go's own source.
package main

import (
	"archive/zip"
	"bytes"
	"context"
	"embed"
	"errors"
	"flag"
	"fmt"
	"go/token"
	"io"
	"io/fs"
	"math"
	"math/big"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"slices"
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

//go:embed notes "note.*"
//go:embed all:notes/.more
var folder embed.FS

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

// path fails for a nil part, and fmt prints that as <nil>.
type part struct {
	parent *part
	name   string
}

func (p *part) path() string {
	if p.parent != nil {
		return p.parent.path() + "." + p.name
	}
	return p.name
}
func (p *part) String() string { return p.path() }

// calm also works when it's nil.
type calm struct{ x int }

func (c *calm) String() string {
	switch c {
	case nil:
		return "none"
	}
	return fmt.Sprint(c.x)
}
func (c *calm) GoString() string {
	if note == "" {
		return fmt.Sprint(c.x)
	}
	return "calm"
}

// These need nothing, an array, another value and everything of a nil pointer.
type board struct{ cells [9]int }

func (b *board) String() string { return fmt.Sprint("a board of ", len(b.cells)) }

type hash [4]byte

func (h *hash) String() string { return fmt.Sprintf("%x", h[:]) }

type choice struct{ name string }

func (c *choice) orFirst() *choice {
	if c == nil {
		return &choice{"first"}
	}
	return c
}
func (c *choice) String() string {
	c = c.orFirst()
	return c.name
}

// user gets along with nil in less common ways.
type user struct{ name string }

func (u *user) hello() string    { return "hello " + u.name }
func (u *user) Name() string     { return "someone" }
func (u *user) String() string   { return ifSo(u != nil, u.hello) }
func (u *user) GoString() string { return "a " + nameOf(u) }
func ifSo(ok bool, f func() string) string {
	if ok {
		return f()
	}
	return "nobody"
}
func nameOf(x interface{ Name() string }) string { return x.Name() }

type guest user

func (g *guest) after(first *guest) string { return first.name + fmt.Sprint(g == nil) }
func (g *guest) Error() string             { return (*guest).after(g, &guest{"first "}) }

type visitor user

func (g *visitor) String() string {
	changed := func() bool { g = &visitor{"in a closure"}; return true }()
	return g.name + fmt.Sprint(changed)
}
func (g *visitor) GoString() string {
	changed := set(&g)
	return g.name + fmt.Sprint(changed)
}
func set(to **visitor) bool { *to = &visitor{"from outside"}; return true }

type line [3]int

func (l *line) String() (s string) {
	for i, _ := range l {
		s += fmt.Sprint(i)
	}
	return
}

// indented has a String that fmt doesn't call.
type indented struct{ text string }

func (i *indented) String(by int) string { return strings.Repeat(" ", by) + i.text }

type boxed[T any] struct{ x T }

func (b *boxed[T]) String() string { return fmt.Sprint(unsafe.Sizeof(b.x)) }

type problem struct{ why error }

func (p *problem) Error() string { return text(p) }
func text(p *problem) string     { return "because " + p.why.Error() }

// required belongs to a flag that has to be given. Its String fails on a zero
// value, because that has no Value inside.
type required struct{ flag.Value }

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
	// The translated os package uses Linux procfs and GNU touch for
	// process metadata and nanosecond timestamps.
	portable := len(os.Args) == 2 && os.Args[1] == "--portable"
	fmt.Println(os.WriteFile(name, []byte("text"), 0o644))
	if !portable {
		fmt.Println(os.Chtimes(name, time.Time{}, when))
	}
	s, err := os.Stat(name)
	fmt.Println(err, s.Size())
	if !portable {
		fmt.Println(s.ModTime().Equal(when), s.ModTime().Before(when.Add(1)))
	}
	_, err = os.ReadDir(name)
	fmt.Println(err, os.MkdirAll(name+"/deep", 0o755))
	f, err := os.Open(name)
	fmt.Println(err, os.WriteFile(name, []byte("newer"), 0o644))
	newer, err := io.ReadAll(f)
	fmt.Println(string(newer), err)
	fmt.Println(os.Remove(name), os.Remove(name) != nil)
	fmt.Println(os.Mkdir(name, 0o755), os.Mkdir(name+"/deep", 0o755), os.Remove(name), os.Remove(name+"/deep"), os.Remove(name))
	_, err = os.Stat(name)
	fmt.Println(err != nil)
	fmt.Println(os.WriteFile(name, nil, 0o600), os.Mkdir(name+"/a", 0o755), os.Mkdir(name+"/a/b", 0o755), os.Mkdir("no such/a", 0o755), os.Mkdir("", 0o755))
	fmt.Println(os.Remove(name), os.Mkdir(name+"/", 0o700), os.MkdirAll(name+"/a/b/", 0o750))
	for _, path := range []string{name + "/", name + "/a/b", "/", ".", "../"} {
		s, err := os.Stat(path)
		fmt.Printf("%q %t %v\n", s.Name(), s.IsDir(), err)
	}
	for _, path := range []string{name, name + "/a", name + "/a/b"} {
		s, _ := os.Stat(path)
		fmt.Print(s.Mode(), " ")
	}
	fmt.Println(os.Remove(name), os.Remove(name+"/a/b"), os.Remove(name+"/a"), os.Remove(name))
	_, err = os.Open("/etc/shadow") // Most users may not read it.
	fmt.Println(err)

	fmt.Println(os.MkdirAll("", 0o755), os.Mkdir(name, 0o755), os.MkdirAll(name+"/a/../b", 0o700), os.MkdirAll(name+"/locked/c", 0o600))
	for _, path := range []string{name, name + "/a", name + "/b", name + "/locked", "/tmp", "/dev/null"} {
		s, err := os.Stat(path)
		fmt.Print(s.Mode(), err, " ")
	}
	fixed := name + "/fixed"
	fmt.Println(os.WriteFile(fixed, []byte("first"), 0o444), os.WriteFile(fixed, nil, 0o444), os.Chtimes("no such file", when, when))
	fmt.Println(os.Mkdir(name+"/shut", 0o500), os.WriteFile(name+"/shut/x", nil, 0o644))
	text, err := os.ReadFile(fixed)
	fmt.Println(string(text), err)
	_, err = os.ReadFile("-")
	fmt.Println(err)
	fmt.Println(filepath.EvalSymlinks(name + "/a/../fixed"))
	fmt.Println(filepath.EvalSymlinks(name + "/none/x"))
	fmt.Println(os.Readlink("/dev/stdin"))
	fmt.Println(os.Readlink(fixed))
	for _, path := range []string{fixed, name + "/a", name + "/b", name + "/shut/x", name + "/shut", name + "/locked/c", name + "/locked", name} {
		fmt.Print(os.Remove(path), " ")
	}
	fmt.Println()

	if portable {
		return
	}
	for _, name := range []string{"SLOP_EMPTY", "SLOP_MISSING", "PATH"} {
		s, ok := os.LookupEnv(name)
		fmt.Print(s != "", ok, slices.Contains(os.Environ(), name+"="+s), " ")
	}
	fmt.Println(filepath.Base(os.Args[0]), os.Args[1:])
	program, err := os.Executable()
	fmt.Println(filepath.Base(program), err)

	fmt.Println(os.WriteFile("/dev/null", []byte("gone"), 0o644), os.WriteFile("/dev/stdout", []byte("direct\n"), 0o644))
	_, err = os.Stat(strings.Repeat("long", 100))
	fmt.Println(errors.Is(err, fs.ErrNotExist), err.(*fs.PathError).Err)
	fmt.Println(os.WriteFile(name, nil, 0o644), os.Chtimes(name, when, time.Unix(0, 0)), os.Chtimes(name, when, time.Time{}))
	s, _ = os.Stat(name)
	fmt.Println(s.ModTime().Unix(), os.Remove("./"+name))
}

// embedded goes through files that are part of the program.
func embedded() {
	fs.WalkDir(folder, ".", func(path string, d fs.DirEntry, err error) error {
		s, _ := d.Info()
		fmt.Println(path, s.Size(), s.Mode(), err)
		return nil
	})
	for _, name := range []string{"notes/sub/b.txt", "notes", "notes/_left_out.txt", "./note.txt"} {
		text, err := folder.ReadFile(name)
		fmt.Printf("%q %v %t\n", text, err, errors.Is(err, fs.ErrNotExist))
	}
	fmt.Println(fs.Glob(folder, "notes/*/*.txt"))
	fmt.Println(folder == embed.FS{})
}

func main() {
	files()
	embedded()
	fmt.Printf("%q %q %d\n", note, firstWord, noteBytes)
	for _, p := range []string{`a`, `a+b`, `^x(\d+)y$`, `[a-c]*|zz`, `\s+`, `(?i)foo\.bar`} {
		re := regexp.MustCompile(p)
		fmt.Println(p, re.MatchString("aab x12y"), re.FindStringSubmatch("x12y"), re.ReplaceAllString("aab zz FOO.bar", "<$0>"))
	}
	b := []byte("hello")
	s, err := os.Stat("/")
	fmt.Println(err == nil && s.IsDir())
	_, err = os.Stat("/no such file")
	fmt.Println(err)
	fmt.Println(reflect.TypeOf([]int{1}).Kind() == reflect.Slice, reflect.TypeOf("").Kind() == reflect.String, reflect.TypeOf(1.5).Kind() == reflect.Float64, reflect.ValueOf([]string(nil)).IsNil())
	fmt.Println(reflect.TypeOf("").Kind(), reflect.Ptr, reflect.TypeFor[error](), reflect.TypeFor[error]().Kind(), reflect.ValueOf(5).String(), reflect.ValueOf(tags{"a"}).String())
	fmt.Println(reflect.ValueOf([]int{1, 2}).Index(1).Int(), reflect.ValueOf(b).Index(0), reflect.ValueOf([]bool{true}).Index(0))
	fmt.Println(reflect.ValueOf(5), reflect.ValueOf([]any{"a", 2.5}), reflect.ValueOf(tags{"a", "b"}), reflect.Value{}, []any{reflect.ValueOf(5)})
	fmt.Println(unsafe.String(&b[1], 3))
	fmt.Println(bytes.Count([]byte("cheese"), []byte("e")), len(bytes.Split([]byte("a,b,,c"), []byte(","))))
	words, numbers := []string{"a", `b"c`, ""}, []int{1, -20, 300}
	fmt.Printf("%q|%4s|%x|%v|%04d|%-4d|%+d|%c|%T\n", words, words, words, words, numbers, numbers, numbers, []int{65, 66}, numbers)
	fmt.Printf("%q|%4d|%s|%U|%+.1f|%+x|%+v\n", []any{"x", 'y', words}, b, b, []int{0x1F600, 65}, 2.5, 10, 7)
	fmt.Printf("%.1s|%.3q|%5.2s|%.2v|%.1s|%.0s|%.9s\n", "✓é", "aé✓b", "éé✓", "é✓é", words, "x", "é")
	fmt.Printf("%#x|%+08.2f|% d|%#U|% x|%#q|%+q|%#v|%#v|%[3]*[1]d\n", -255, 2.5, 5, 'é', "é✓", `a"b`, "é", words, []any{"a", nil, uint8(7)})
	fmt.Printf("%d|%s|%z|%d|%w|%x|%v\n", "text", 5, true, []any{1, "x", nil}, 1, big.NewInt(-255), (*holder)(nil))
	fmt.Println((*time.Time)(nil), []any{(*time.Duration)(nil)})
	fmt.Printf("%v|%s|%d|%+v|%v\n", (*time.Duration)(nil), (*fs.FileMode)(nil), (*time.Month)(nil), (*big.Int)(nil), (*regexp.Regexp)(nil))
	fmt.Printf("%v|%v|%v|%v|%#v|%#v\n", (*part)(nil), &part{&part{nil, "a"}, "b"}, (*calm)(nil), &calm{2}, (*calm)(nil), &calm{2})
	fmt.Println((*board)(nil), &board{}, (*hash)(nil), &hash{1, 2}, (*choice)(nil), &choice{"last"}, (*problem)(nil), &problem{io.EOF})
	fmt.Printf("%v|%#v|%v|%v|%#v|%v|%v\n", (*user)(nil), (*user)(nil), (*guest)(nil), (*visitor)(nil), (*visitor)(nil), (*line)(nil), (*boxed[int])(nil))
	fmt.Printf("%v %5v %s %s\n", (*indented)(nil), (*indented)(nil), (*indented)(nil), (&indented{"x"}).String(2))
	fmt.Printf("%w|%p|%v\n", (*problem)(nil), (*problem)(nil), fmt.Errorf("%w", (*problem)(nil)))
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
	var usage strings.Builder
	flags.SetOutput(&usage)
	flags.Var(&required{&pair{1, 1}}, "must", "a needed pair")
	flags.PrintDefaults()
	_, need, _ := strings.Cut(usage.String(), "-must")
	need, _, _ = strings.Cut(need, ": runtime error") // The translation leaves out the reason.
	fmt.Println(strings.TrimSpace(need))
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
	fmt.Println("# exp log pow")
	fmt.Println(math.Exp(0.5), math.Exp(-745), math.Log(1.3), math.Pow(3.7, 1.3))
	fmt.Println("# formatting")
	f := 2.5
	f--
	f++
	fmt.Println(f, strconv.Quote("a\"\n\u00e9"), strconv.FormatFloat(1e21, 'g', -1, 64))
}
