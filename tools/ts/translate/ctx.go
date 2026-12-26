package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"os"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
)

// ctx holds what the whole output shares.
type ctx struct {
	entry    string // the name of main
	again    string // and of resumed, which takes its place after a saved run
	escapes  *escapes
	makerID  map[string]int // the closure number behind each maker
	p        *program
	throwing *throwing // nil when nothing catches a panic
	tctx     *types.Context
	keys     map[types.Type]string
	locals   map[string]*types.Named // types that generic functions declare inside, by key
	// The type arguments of those functions.
	localArgs map[*types.Named][]types.Type
	reps      map[types.Type]*rep
	repKeys   map[string]*rep

	names  map[string]string // key to Slop name
	taken  map[string]bool
	pkgOf  map[string]string
	filled map[string]bool

	typeDecls []string
	consts    []string
	helpers   []string
	funcs     []string

	queue []func()

	globals    map[*types.Var]int
	globalNext int
	inits      map[*types.Initializer]*pkg

	typeIDs   map[string]int
	idTypes   []types.Type
	boxed     map[int]bool
	boxedList []int

	closures map[string]*[]closure // by dispatcher name
	sigs     map[string]*sigInfo
	sigOrder []string
	nclosure int

	methods     map[string]*ifaceMethod
	methodOrder []string
	asserts     map[string]*ifaceAssert
	assertOrder []string

	problems  map[string]bool
	notes     []string        // about problems, not printed yet
	gaps      map[string]bool // the code in their place
	valueIDs  map[string]int
	plainFns  map[int]int // the word for each function that captures nothing
	initNames map[*types.Initializer]string
	sameAny   bool // something compares interfaces
	keyAny    bool // some map has them in its keys

	current    string            // the function being translated
	stubs      bool              // true while writing a stub
	from       map[string]string // who first called each function
	pkgFns     map[string][]string
	uses       map[*types.Package]bool // packages with a function or variable that the program uses
	globalFrom map[*types.Initializer]string
}

type closure struct {
	id   int
	call string // with $env and $0, $1 for the arguments
}

type sigInfo struct {
	name   string
	params []*rep
	result *rep
}

type ifaceMethod struct {
	name  string
	iface *types.Interface
	it    types.Type
	m     *types.Func
	sig   *types.Signature
	arms  []string
	done  map[int]bool
}

type ifaceAssert struct {
	name  string
	iface *types.Interface
	ids   []int
	done  int
}

func newCtx(p *program) *ctx {
	c := &ctx{p: p, makerID: map[string]int{}, tctx: types.NewContext(), keys: map[types.Type]string{}, locals: map[string]*types.Named{}, localArgs: map[*types.Named][]types.Type{}, reps: map[types.Type]*rep{},
		repKeys: map[string]*rep{}, names: map[string]string{}, taken: map[string]bool{}, pkgOf: map[string]string{},
		filled: map[string]bool{}, globals: map[*types.Var]int{}, inits: map[*types.Initializer]*pkg{},
		typeIDs: map[string]int{}, boxed: map[int]bool{}, closures: map[string]*[]closure{}, sigs: map[string]*sigInfo{},
		methods: map[string]*ifaceMethod{}, asserts: map[string]*ifaceAssert{}, problems: map[string]bool{}, gaps: map[string]bool{}, valueIDs: map[string]int{}, plainFns: map[int]int{}, initNames: map[*types.Initializer]string{}, from: map[string]string{}, pkgFns: map[string][]string{}, uses: map[*types.Package]bool{}, globalFrom: map[*types.Initializer]string{}}
	for _, w := range strings.Fields(reservedWords + primitives) {
		c.taken[w] = true
	}
	for _, m := range regexp.MustCompile(`(?m)^(?:fn|type) (\w+)`).FindAllStringSubmatch(runtimeText, -1) {
		c.taken[m[1]] = true
	}
	// finish and main write these.
	for _, name := range strings.Fields("same_any same_inside canonical_any put_error zero_any type_width type_kind type_name go_kind type_comparable plain_type borrows uncaught start plain_fns") {
		c.taken[name] = true
	}
	return c
}

// Words the language or the runtime already uses.
const reservedWords = `fn type let mut in if then else match while for true false requires ensures invariant decreases
prove ghost where old out pub use move return break continue self static private opaque shared
Bool usize isize u8 u16 u32 u64 i8 i16 i32 i64 f64 Bytes Unit Vec Result Ok Err ByteVec ByteView Token Mark Buffer Words
WordMap Strings Input FileSink PathTree Pattern FileMapping Compiler Parser
assert fits_range element_at subspan has_prefix contains starts_with widen narrow print_num write_num print_line print_bytes argc arg stdin_chunk utf8_error report_error
filter ascii_eq compare_bytes join_bytes real real_uint real_lo real_hi real_fits real_finite real_trunc real_pow real_rem
real_bits parse_real real_text real_format is_ascii find_non_ascii regex_compile regex_error regex_test regex_start
regex_end regex_capture_start regex_capture_end glob_test buffer buf_push buf_truncate buf_append buf_clear buf_write
buf_size buf_bytes buf_take_bytes words word_len word_pop word_get word_set word_push word_truncate word_heap heap_len heap_get heap_set strings text_set
text_get text_append text_length word_map map_len map_get map_has map_put map_add map_key map_number heap_share heap_part heap_add heap_swap heap_wait flush_stdout stdout_bytes
env_value working_dir find_control skip_range regex_found byte_vec vec_push vec_extend vec_bytes number_text parse_num
rfind_byte usize_max real_end core_require core_fold_ascii main baseline print_error open_read file_error input_chunk
scan_tree sum_files sum_chunks walk_files probe_files try_sum_chunks sum_files_limited sum_files_joined capture_in run_copies state_open state_save state_wanted state_changes state_restart state_hash
replace_durable stdin_is_pipe stdout_is_tty move clear find_byte find_bytes read_file map_file unescape
G Slice Any R Status Report Exited Signalled LaunchError CaptureError TimedOut OutputLimit capture`

// The compiler's other functions, and names that the runtime takes from modules.
// Only functions and types have to avoid these.
const primitives = `
mapped ReplaceError NotReplaced DurabilityUnknown
count_byte div err_bytes err_line error_text find_any find_ascii_fold input_close input_error input_reopen mapping_bytes
mapping_error mark_any mark_byte monotonic_ms mul open_input pcre_available pcre_bytes_compile pcre_bytes_error pcre_compile pcre_error
print_view read_into read_prefix real_path rem scan_tree_limited scan_tree_rules skip_any stat_path tree_blocks tree_bytes
tree_depth tree_dev tree_empty tree_error tree_inode tree_kind tree_len tree_links tree_mode tree_mtime tree_mtime_ns
tree_name tree_parent tree_path tree_size trailing_zeros try_mapping unix_seconds unpack vec_clear vec_len vec_view view_bytes write_byte`

func slopName(s string) string {
	if s == "_" {
		return "_"
	}
	var b strings.Builder
	for _, r := range s {
		if r < 128 {
			b.WriteRune(r)
		} else {
			fmt.Fprintf(&b, "u%x", r)
		}
	}
	s = b.String()
	if isReserved(s) {
		s += "_"
	}
	return s
}

var reservedSet = func() map[string]bool {
	m := map[string]bool{}
	for _, w := range strings.Fields(reservedWords) {
		m[w] = true
	}
	return m
}()

func isReserved(s string) bool { return reservedSet[s] }

// uniq gives a key one name, close to the one it wants.
func (c *ctx) uniq(key, want string) string {
	if n, ok := c.names[key]; ok {
		return n
	}
	want = slopName(want)
	n := want
	if c.taken[n] {
		if p := c.pkgOf[key]; p != "" {
			n = p + "_" + want
		}
		for i := 2; c.taken[n]; i++ {
			n = fmt.Sprintf("%s%d", want, i)
		}
	}
	c.taken[n] = true
	c.names[key] = n
	return n
}

// why follows the first callers of a function back to main.
func (c *ctx) why(name string) string {
	out := name
	for i := 0; i < 40 && name != ""; i++ {
		name = c.from[name]
		out += " < " + name
	}
	return out
}

func (c *ctx) problem(pos token.Pos, format string, args ...any) string {
	m := fmt.Sprintf(format, args...)
	if at := fmt.Sprintf("%s: %s", c.p.fset.Position(pos), m); !c.problems[at] {
		c.problems[at] = true
		if c.current != "" {
			at += " in " + c.why(c.current)
		}
		c.notes = append(c.notes, at)
	}
	return m
}

// gap writes code that stops the program where something is missing.
func (c *ctx) gap(why string) string {
	s := "trap(" + quote(why) + ")"
	c.gaps[s] = true
	return s
}

// stops says whether a function can reach a gap through calls that name what
// they call. Function values and methods of interfaces don't count.
func (c *ctx) stops(name string) bool {
	text := map[string]string{}
	for _, s := range slices.Concat(c.helpers, c.funcs) {
		head, _, _ := strings.Cut(s, "(")
		text[strings.TrimPrefix(head, "fn ")] = s
	}
	words := regexp.MustCompile(`\w+`)
	for next := []string{name}; len(next) > 0; next = next[1:] {
		s := text[next[0]]
		delete(text, next[0])
		for gap := range c.gaps {
			if strings.Contains(s, gap) {
				return true
			}
		}
		next = append(next, words.FindAllString(s, -1)...)
	}
	return false
}

func (c *ctx) tell() {
	for _, s := range c.notes {
		fmt.Fprintln(os.Stderr, s)
	}
	c.notes = nil
}

// unknown stops the translation of a statement that needs something that the
// type checker didn't find. The overlay may lack that part of a package.
type unknown struct {
	at   token.Pos
	name string
}

const lacking = "such type in the overlay"

// giveUp reports why a statement or a function can't be translated.
func (c *ctx) giveUp(at token.Pos, why any) {
	if u, ok := why.(unknown); ok {
		if u.at != token.NoPos {
			at = u.at
		}
		c.problem(at, "no %s", u.name)
		return
	}
	if os.Getenv("CRASH") != "" {
		panic(why)
	}
	c.problem(at, "crash: %v", why)
}

// helper writes a function the first time that its key comes up.
func (c *ctx) helper(key, want string, body func(name string) string) string {
	n := c.uniq("helper:"+key, want)
	if !c.filled[key] {
		c.filled[key] = true
		i := len(c.helpers)
		c.helpers = append(c.helpers, "")
		c.helpers[i] = body(n)
	}
	return n
}

// plainStart writes a function that gives each function without captures its
// word. Neighbors often have numbers in a row.
func (c *ctx) plainStart() string {
	ids := map[int]int{}
	var words []int
	for id, at := range c.plainFns {
		ids[at] = id
		words = append(words, at)
	}
	sort.Ints(words)
	var b strings.Builder
	b.WriteString("fn plain_fns(self:G)->Unit = {\n")
	for i := 0; i < len(words); {
		at, n := words[i], 1
		for i+n < len(words) && words[i+n] == at+n && ids[at+n] == ids[at]+n {
			n++
		}
		if n == 1 {
			fmt.Fprintf(&b, "  heap_set(self.h,%d,%d)\n", at, ids[at])
		} else {
			fmt.Fprintf(&b, "  for i in 0..%d { heap_set(self.h,%d+i,%d+i) }\n", n, at, ids[at])
		}
		i += n
	}
	b.WriteString("  ()\n}\n")
	return b.String()
}

// The heap stores each scalar in a word. These turn one into the other.
func (c *ctx) toWord(r *rep, v string) string {
	switch r.k {
	case kStruct:
		for _, fd := range r.fields {
			if fd.r.size == 1 {
				return c.toWord(fd.r, v+"."+fd.name)
			}
		}
	case kArray:
		if r.partial() {
			return fmt.Sprintf("heap_get(self.h,%s)&%d", v, r.mask())
		}
		return "heap_get(self.h," + v + ")"
	}
	switch r.k {
	case kBool:
		return "bool_word(" + v + ")"
	case kInt:
		if r.name == "usize" {
			return v
		}
		if r.signed {
			return r.sfx + "_word(" + v + ")"
		}
		return "usize(" + v + ")"
	case kReal:
		return "f64_word(" + v + ")"
	case kText:
		return "text_id(" + v + ")"
	}
	return v
}

func (c *ctx) fromWord(r *rep, w string) string {
	switch r.k {
	case kBool:
		return w + "!=0"
	case kInt:
		if r.name == "usize" {
			return w
		}
		if r.signed {
			return "word_" + r.sfx + "(" + w + ")"
		}
		if r.bits < 64 {
			w += fmt.Sprintf("&%d", uint64(1)<<r.bits-1)
		}
		return r.name + "(" + w + ")"
	case kReal:
		return "word_f64(" + w + ")"
	case kText:
		return "text_of(" + w + ")"
	}
	return w
}

// load and store read and write a value at an address.
func (c *ctx) load(r *rep, at string) string {
	switch r.k {
	case kUnit, kEmpty:
		return "0"
	case kArray:
		return fmt.Sprintf("copied(%s,%d)", at, r.size)
	}
	if r == repByte {
		return "byte_at(" + at + ")"
	}
	return c.loader(r) + "(" + at + ")"
}

// peek is load for a value that is only looked at. Its arrays stay in place.
func (c *ctx) peek(r *rep, at string) string {
	if r.k == kArray {
		return at
	}
	if !r.holdsArray() {
		return c.load(r, at)
	}
	return c.helper("peek:"+r.sfx, r.sfx+"_seen", func(name string) string {
		return "fn " + name + "(self:G,p:usize)->" + c.typeName(r) + " = " + c.build(r, "p", c.peek)
	}) + "(" + at + ")"
}

func (c *ctx) loader(r *rep) string {
	return c.helper("load:"+r.sfx, r.sfx+"_at", func(name string) string {
		switch r.k {
		case kSlice:
			return "fn " + name + "(self:G,p:usize)->Slice = Slice(heap_get(self.h,p),word_int(heap_get(self.h,p+1)),word_int(heap_get(self.h,p+2)))"
		case kIface:
			return "fn " + name + "(self:G,p:usize)->Any = Any(heap_get(self.h,p),heap_get(self.h,p+1))"
		case kStruct:
			return "fn " + name + "(self:G,p:usize)->" + c.typeName(r) + " = " + c.build(r, "p", c.load)
		}
		return "fn " + name + "(self:G,p:usize)->" + r.name + " = " + c.fromWord(r, "heap_get(self.h,p)")
	})
}

func plus(p string, off int) string {
	if off == 0 {
		return p
	}
	return fmt.Sprintf("%s+%d", p, off)
}

func (c *ctx) build(r *rep, p string, load func(*rep, string) string) string {
	var b strings.Builder
	b.WriteString(c.typeName(r) + "(")
	for i, f := range r.fields {
		if i > 0 {
			b.WriteByte(',')
		}
		b.WriteString(load(f.r, plus(p, f.off)))
	}
	b.WriteByte(')')
	return b.String()
}

func (c *ctx) store(r *rep, at, v string) string {
	switch r.k {
	case kUnit, kEmpty:
		return ""
	case kArray:
		if r.partial() {
			return fmt.Sprintf("copy_bytes(%s,%s,%d)", byteAddress(at), byteAddress(v), r.n)
		}
		return fmt.Sprintf("copy_words(%s,%s,%d)", at, v, r.size)
	}
	if r == repByte {
		return "put_byte(" + at + "," + v + ")"
	}
	return c.storer(r) + "(" + at + "," + v + ")"
}

func (c *ctx) storer(r *rep) string {
	return c.helper("store:"+r.sfx, "put_"+r.sfx, func(name string) string {
		switch r.k {
		case kSlice:
			return "fn " + name + "(self:G,p:usize,v:Slice)->Unit = {\n  heap_set(self.h,p,v.at)\n  heap_set(self.h,p+1,int_word(v.len))\n  heap_set(self.h,p+2,int_word(v.cap))\n}"
		case kIface:
			return "fn " + name + "(self:G,p:usize,v:Any)->Unit = {\n  heap_set(self.h,p,v.t)\n  heap_set(self.h,p+1,v.v)\n}"
		case kStruct:
			var b strings.Builder
			for _, f := range r.fields {
				if s := c.store(f.r, plus("p", f.off), "v."+f.name); s != "" {
					b.WriteString("  " + s + "\n")
				}
			}
			return "fn " + name + "(self:G,p:usize,v:" + c.typeName(r) + ")->Unit = {\n" + b.String() + "}"
		}
		return "fn " + name + "(self:G,p:usize,v:" + r.name + ")->Unit = heap_set(self.h,p," + c.toWord(r, "v") + ")"
	})
}

// Field helpers read as the field's name: Node_Kind(n), set_Node_Kind(n,k).
func (c *ctx) fieldLoad(st *rep, i int) string {
	f := st.fields[i]
	return c.helper("field:"+st.name+"."+f.name, st.name+"_"+f.name, func(name string) string {
		if f.r.k == kEmpty {
			return "fn " + name + "(self:G,p:usize)->usize = 0"
		}
		return "fn " + name + "(self:G,p:usize)->" + c.typeName(f.r) + " = " + c.load(f.r, plus("p", f.off))
	})
}

func (c *ctx) fieldStore(st *rep, i int) string {
	f := st.fields[i]
	return c.helper("setfield:"+st.name+"."+f.name, "set_"+st.name+"_"+f.name, func(name string) string {
		s := c.store(f.r, plus("p", f.off), "v")
		if s == "" {
			s = "()"
		}
		return "fn " + name + "(self:G,p:usize,v:" + c.typeName(f.r) + ")->Unit = " + s
	})
}

func (c *ctx) fieldAddr(st *rep, i int) string {
	f := st.fields[i]
	return c.helper("ptrfield:"+st.name+"."+f.name, st.name+"_"+f.name+"_at", func(name string) string {
		return "fn " + name + "(p:usize)->usize !{} = " + plus("p", f.off)
	})
}

// box and unbox move a value in and out of an interface's second word.
func (c *ctx) box(r *rep, v string) string {
	switch r.k {
	case kEmpty, kUnit:
		return "0"
	case kSlice, kStruct:
		return c.helper("box:"+r.sfx, "box_"+r.sfx, func(name string) string {
			return "fn " + name + "(self:G,v:" + c.typeName(r) + ")->usize = {\n  let p=alloc(" + fmt.Sprint(r.size) + ")\n  " + c.store(r, "p", "v") + "\n  p\n}"
		}) + "(" + v + ")"
	case kArray:
		return v
	}
	return c.toWord(r, v)
}

func (c *ctx) unbox(r *rep, w string) string {
	switch r.k {
	case kEmpty, kUnit:
		return "0"
	case kSlice, kStruct:
		return c.load(r, w)
	case kArray:
		return w
	}
	return c.fromWord(r, w)
}

// Type numbers.
func (c *ctx) typeID(t types.Type) int {
	k := c.key(t)
	if id, ok := c.typeIDs[k]; ok {
		return id
	}
	if strings.Contains(k, "invalid type") {
		panic(unknown{name: lacking})
	}
	c.idTypes = append(c.idTypes, t)
	id := len(c.idTypes)
	c.typeIDs[k] = id
	return id
}

func (c *ctx) typeNumber(t types.Type) string {
	id := c.typeID(t)
	want := "t_" + c.shortType(t)
	return c.helper(fmt.Sprintf("typeid:%d", id), want, func(name string) string {
		return fmt.Sprintf("fn %s()->usize !{} = %d", name, number(t, id))
	}) + "()"
}

// simple is above the numbers of all types whose values are equal just when
// their words in an interface are.
const simple = 1 << 32

func number(t types.Type, id int) int {
	switch u := t.Underlying().(type) {
	case *types.Pointer, *types.Chan:
		return id
	case *types.Basic:
		if u.Info()&(types.IsFloat|types.IsComplex) == 0 {
			return id
		}
	}
	return simple + id
}

func (c *ctx) shortType(t types.Type) string {
	switch t := types.Unalias(t).(type) {
	case *types.Named:
		return t.Obj().Name()
	case *types.Basic:
		return t.Name()
	case *types.Pointer:
		return c.shortType(t.Elem())
	case *types.Slice:
		return c.shortType(t.Elem()) + "s"
	case *types.Map:
		return "map"
	case *types.Signature:
		return "func"
	case *types.Struct:
		return "struct"
	}
	return "type"
}

func (c *ctx) box2iface(t types.Type, v string) string {
	id := c.typeID(t)
	if !c.boxed[id] {
		c.boxed[id] = true
		c.boxedList = append(c.boxedList, id)
	}
	return "Any(" + c.typeNumber(t) + "," + c.box(c.rep(t), v) + ")"
}

// Packages that only make sense inside Go's own runtime.
var blocked = map[string]bool{"runtime": true, "internal/abi": true, "internal/runtime/sys": true, "internal/runtime/maps": true,
	"internal/reflectlite": true, "syscall": true, "net": true, "encoding/json": true, "encoding/json/v2": true, "encoding/json/jsontext": true, "crypto": true, "internal/poll": true}

// Parts of them that work anywhere.
var open = map[string]bool{"net/url": true, "net/netip": true, "net/http": true, "net/http/internal": true, "(syscall.Errno).Error": true, "(syscall.Errno).Is": true}

func (c *ctx) closed(o *types.Func) bool {
	if c.p.added[o] || o.Pkg() == nil || open[o.Pkg().Path()] || open[o.FullName()] {
		return false
	}
	return blocked[strings.Split(o.Pkg().Path(), "/")[0]] || blocked[o.Pkg().Path()]
}

// goKind numbers a type as package reflect does.
func goKind(t types.Type) int {
	switch u := t.Underlying().(type) {
	case *types.Basic:
		switch u.Kind() {
		case types.String:
			return 24
		case types.UnsafePointer:
			return 26
		}
		return int(u.Kind())
	case *types.Array:
		return 17
	case *types.Chan:
		return 18
	case *types.Signature:
		return 19
	case *types.Interface:
		return 20
	case *types.Map:
		return 21
	case *types.Pointer:
		return 22
	case *types.Slice:
		return 23
	}
	return 25
}

// Functions.
func recvNamed(t types.Type) *types.Named {
	t = types.Unalias(t)
	if p, ok := t.(*types.Pointer); ok {
		t = types.Unalias(p.Elem())
	}
	n, _ := t.(*types.Named)
	return n
}

// fnRef names a function or method, and queues its body.
func (c *ctx) fnRef(f *types.Func, targs []types.Type) string {
	o := f.Origin()
	sig := o.Type().(*types.Signature)
	want := o.Name()
	e := env{}
	key := fmt.Sprintf("fn:%s", o.FullName())
	if o.Name() == "init" || o.Name() == "_" {
		key += fmt.Sprint(o.Pos())
	}
	if sig.Recv() != nil {
		n := recvNamed(f.Type().(*types.Signature).Recv().Type())
		if n == nil {
			return c.problem(f.Pos(), "method without a named receiver: %s", f.FullName())
		}
		want = n.Obj().Name() + "_" + want
		// Local types in different functions can share a name.
		key += c.key(n)
		ps := sig.RecvTypeParams()
		for i := 0; i < ps.Len() && i < n.TypeArgs().Len(); i++ {
			e[ps.At(i)] = n.TypeArgs().At(i)
		}
	}
	// A method can have type parameters of its own.
	ps := sig.TypeParams()
	for i := 0; i < ps.Len() && i < len(targs); i++ {
		e[ps.At(i)] = targs[i]
	}
	for _, t := range targs {
		key += "," + c.key(t)
	}
	if o.Pkg() != nil {
		c.pkgOf[key] = o.Pkg().Name()
	}
	name := c.uniq(key, want)
	if !c.filled[key] {
		c.filled[key] = true
		c.from[name] = c.current
		if o.Pkg() != nil {
			c.pkgFns[o.Pkg().Path()] = append(c.pkgFns[o.Pkg().Path()], name)
			c.uses[o.Pkg()] = true
		}
		d := c.p.decls[o]
		if d == nil || c.closed(o) {
			c.queue = append(c.queue, func() {
				c.current = name
				c.problem(o.Pos(), "no translation for %s", o.FullName())
				c.funcs = append(c.funcs, c.stub(name, f, e, "missing "+o.FullName()))
			})
			return name
		}
		c.queue = append(c.queue, func() { c.function(name, o, d, c.p.home[o], e) })
	}
	return name
}

func (c *ctx) stub(name string, f *types.Func, e env, msg string) string {
	c.stubs = true
	defer func() { c.stubs = false }()
	sig := c.subst(f.Type(), e).(*types.Signature)
	var b strings.Builder
	b.WriteString("fn " + name + "(self:G")
	if r := sig.Recv(); r != nil {
		b.WriteString(",r:" + c.typeName(c.rep(r.Type())))
	} else if r := f.Type().(*types.Signature).Recv(); r != nil {
		b.WriteString(",r:" + c.typeName(c.rep(c.subst(r.Type(), e))))
	}
	for i := 0; i < sig.Params().Len(); i++ {
		fmt.Fprintf(&b, ",a%d:%s", i, c.typeName(c.rep(sig.Params().At(i).Type())))
	}
	r := c.tupleRep(sig.Results())
	b.WriteString(")->" + c.typeName(r) + " = {\n  " + c.gap(msg) + "\n  " + c.zero(r) + "\n}")
	return b.String()
}

// callKey is the shape of a signature.
func callKey(params []*rep, result *rep) string {
	k := ""
	for _, p := range params {
		k += "," + p.sfx
	}
	if result.k != kUnit {
		k += ",to," + result.sfx
	}
	return k
}

// Calls through function values go by the shape of the signature.
func (c *ctx) dispatcher(params []*rep, result *rep) string {
	k := callKey(params, result)
	n, ok := c.sigs[k]
	if !ok {
		n = &sigInfo{name: c.uniq("call:"+k, "call"+strings.ReplaceAll(k, ",", "_")), params: params, result: result}
		c.sigs[k] = n
		c.sigOrder = append(c.sigOrder, k)
		c.closures[k] = &[]closure{}
	}
	return n.name
}

func (c *ctx) addClosure(params []*rep, result *rep, call string) int {
	c.dispatcher(params, result)
	c.nclosure++
	l := c.closures[callKey(params, result)]
	*l = append(*l, closure{c.nclosure, call})
	return c.nclosure
}

func (c *ctx) sigReps(sig *types.Signature) ([]*rep, *rep) {
	var ps []*rep
	for i := 0; i < sig.Params().Len(); i++ {
		ps = append(ps, c.rep(sig.Params().At(i).Type()))
	}
	return ps, c.tupleRep(sig.Results())
}

// methodCall names the function that picks an interface's method by type.
func (c *ctx) methodCall(it types.Type, m *types.Func, sig *types.Signature) string {
	k := c.key(it) + "." + m.Id()
	im := c.methods[k]
	if im == nil {
		im = &ifaceMethod{iface: it.Underlying().(*types.Interface), it: it, m: m, sig: sig, done: map[int]bool{}}
		im.name = c.uniq("method:"+k, c.shortType(it)+"_"+m.Name())
		c.methods[k] = im
		c.methodOrder = append(c.methodOrder, k)
	}
	return im.name
}

func (c *ctx) assertName(it types.Type) string {
	k := c.key(it)
	a := c.asserts[k]
	if a == nil {
		a = &ifaceAssert{iface: it.Underlying().(*types.Interface)}
		a.name = c.uniq("assert:"+k, "is_"+c.shortType(it))
		c.asserts[k] = a
		c.assertOrder = append(c.assertOrder, k)
	}
	return a.name
}

// settle translates queued functions, then links interface methods to every
// type that has been stored in an interface, until neither adds anything.
func (c *ctx) settle() {
	for {
		for len(c.queue) > 0 {
			f := c.queue[0]
			c.queue = c.queue[1:]
			f()
		}
		changed := false
		for i := 0; i < len(c.methodOrder); i++ {
			im := c.methods[c.methodOrder[i]]
			for j := 0; j < len(c.boxedList); j++ {
				id := c.boxedList[j]
				if im.done[id] {
					continue
				}
				im.done[id] = true
				t := c.idTypes[id-1]
				if !c.implements(t, im.iface) {
					continue
				}
				changed = true
				im.arms = append(im.arms, c.arm(im, id, t))
			}
		}
		if !changed && len(c.queue) == 0 {
			return
		}
	}
}

func (c *ctx) implements(t types.Type, i *types.Interface) bool {
	return types.Implements(t, i)
}

func (c *ctx) arm(im *ifaceMethod, id int, t types.Type) string {
	c.current = "interface " + im.name
	sel := types.NewMethodSet(t).Lookup(im.m.Pkg(), im.m.Name())
	if sel == nil {
		return ""
	}
	fc := &fn{c: c}
	recv := c.unbox(c.rep(t), "x.v")
	call := fc.methodOn(recv, t, sel.Obj().(*types.Func), sel.Index())
	var args []string
	for i := 0; i < im.sig.Params().Len(); i++ {
		args = append(args, fmt.Sprintf("a%d", i))
	}
	s := call(args)
	if im.sig.Results().Len() == 0 {
		return fmt.Sprintf("  if x.t==%s {\n    %s\n    return ()\n  }", c.typeNumber(t), s)
	}
	return fmt.Sprintf("  if x.t==%s { return %s }", c.typeNumber(t), s)
}

func (c *ctx) finish() []string {
	c.stubs = true // A call that needs a missing type never gets this far.
	var out []string
	for _, k := range c.methodOrder {
		im := c.methods[k]
		var b strings.Builder
		b.WriteString("fn " + im.name + "(self:G,x:Any")
		for i := 0; i < im.sig.Params().Len(); i++ {
			fmt.Fprintf(&b, ",a%d:%s", i, c.typeName(c.rep(im.sig.Params().At(i).Type())))
		}
		r := c.tupleRep(im.sig.Results())
		b.WriteString(")->" + c.typeName(r) + " = {\n")
		for _, a := range im.arms {
			b.WriteString(a + "\n")
		}
		b.WriteString("  trap(" + quote("no method "+im.name) + ")\n  " + c.zero(r) + "\n}")
		out = append(out, b.String())
	}
	for _, k := range c.assertOrder {
		a := c.asserts[k]
		var ids []string
		sort.Ints(c.boxedList)
		for _, id := range c.boxedList {
			if c.implements(c.idTypes[id-1], a.iface) {
				ids = append(ids, "t=="+c.typeNumber(c.idTypes[id-1]))
			}
		}
		if len(ids) == 0 {
			ids = []string{"false"}
		}
		out = append(out, "fn "+a.name+"(t:usize)->Bool !{} = "+strings.Join(ids, " || "))
	}
	// What fmt needs to know about a value.
	var kinds, names, widths, goKinds, uneven, plain strings.Builder
	for _, id := range c.boxedList {
		t := c.idTypes[id-1]
		k := 0
		if b, ok := t.Underlying().(*types.Basic); ok {
			switch {
			case b.Info()&types.IsBoolean != 0:
				k = 1
			case b.Info()&types.IsUnsigned != 0:
				k = 3
			case b.Info()&types.IsInteger != 0:
				k = 2
			case b.Info()&types.IsFloat != 0:
				k = 4
			case b.Info()&types.IsString != 0:
				k = 5
			}
		}
		if u, ok := t.Underlying().(*types.Slice); ok {
			w := fmt.Sprint(c.rep(u.Elem()).size)
			if isByte(u.Elem()) {
				w = "18446744073709551615"
			}
			fmt.Fprintf(&widths, "  if t==%s { return %s }\n", c.typeNumber(t), w)
		}
		fmt.Fprintf(&goKinds, "  if t==%s { return %d }\n", c.typeNumber(t), goKind(t))
		if id, ok := c.typeIDs[c.key(t.Underlying())]; ok && t != t.Underlying() {
			fmt.Fprintf(&plain, "  if t==%s { return %d }\n", c.typeNumber(t), number(t, id))
		}
		if !types.Comparable(t) {
			fmt.Fprintf(&uneven, "  if t==%s { return false }\n", c.typeNumber(t))
		}
		if k != 0 {
			fmt.Fprintf(&kinds, "  if t==%s { return %d }\n", c.typeNumber(t), k)
		}
		fmt.Fprintf(&names, "  if t==%s { return %s }\n", c.typeNumber(t), quote(c.spell(t, false)))
	}
	out = append(out, "fn type_width(t:usize)->usize !{} = {\n"+widths.String()+"  0\n}")
	out = append(out, "fn type_kind(t:usize)->isize !{} = {\n"+kinds.String()+"  0\n}", "fn type_name(t:usize)->Bytes !{} = {\n"+names.String()+"  \"<nil>\"\n}")
	out = append(out, "fn go_kind(t:usize)->usize !{} = {\n"+goKinds.String()+"  0\n}", "fn type_comparable(t:usize)->Bool !{} = {\n"+uneven.String()+"  true\n}")
	out = append(out, "fn plain_type(t:usize)->usize !{} = {\n"+plain.String()+"  t\n}")
	if c.filled["fn:"+helpers+".Zero"] {
		out = append(out, c.zeros())
	}
	if c.throwing != nil {
		out = append(out, `// uncaught stops the program if a panic has nowhere left to go.
fn uncaught(self:G)->Unit = {
  let kind=heap_get(self.h,2)
  if kind!=0 { stop(if type_kind(kind)==5 then text_of(heap_get(self.h,3)) else "panic") }
}`)
	}
	if c.filled["fn:"+helpers+".Borrows"] {
		out = append(out, c.borrows())
	}
	out = append(out, c.insides()...)
	if c.filled["fn:errors.put"] {
		out = append(out, c.putError())
	}
	for _, k := range c.sigOrder {
		s := c.sigs[k]
		var b strings.Builder
		b.WriteString("fn " + s.name + "(self:G,f:usize")
		for i, p := range s.params {
			fmt.Fprintf(&b, ",a%d:%s", i, c.typeName(p))
		}
		b.WriteString(")->" + c.typeName(s.result) + " = {\n  let k=ptr_at(f)\n")
		for _, cl := range *c.closures[k] {
			call := cl.call
			if s.result.k == kUnit {
				fmt.Fprintf(&b, "  if k==%d {\n    %s\n    return ()\n  }\n", cl.id, call)
			} else {
				fmt.Fprintf(&b, "  if k==%d { return %s }\n", cl.id, call)
			}
		}
		b.WriteString("  trap(\"call of a nil function\")\n  " + c.zero(s.result) + "\n}")
		out = append(out, b.String())
	}
	return out
}

// putError writes the function that stores an error for errors.As. Each pointer
// that can be a target has a branch with the types of error that fit.
func (c *ctx) putError() string {
	isError := types.Universe.Lookup("error").Type().Underlying().(*types.Interface)
	var errs []types.Type
	for _, id := range c.boxedList {
		if t := c.idTypes[id-1]; c.implements(t, isError) {
			errs = append(errs, t)
		}
	}
	var b strings.Builder
	for _, id := range c.boxedList {
		p, ok := c.idTypes[id-1].Underlying().(*types.Pointer)
		if !ok || !isIface(p.Elem()) && !c.implements(p.Elem(), isError) {
			continue
		}
		to, v := p.Elem(), "x"
		if !isIface(to) {
			v = c.unbox(c.rep(to), "x.v")
		}
		var fits []string
		for _, t := range errs {
			if types.AssignableTo(t, to) {
				fits = append(fits, "x.t=="+c.typeNumber(t))
			}
		}
		if len(fits) == 0 {
			fits = []string{"false"}
		}
		fmt.Fprintf(&b, "  if to.t==%s {\n    if !(%s) { return 0 }\n", c.typeNumber(c.idTypes[id-1]), strings.Join(fits, " || "))
		if s := c.store(c.elem(to), "to.v", v); s != "" {
			b.WriteString("    " + s + "\n")
		}
		b.WriteString("    return 1\n  }\n")
	}
	return "fn put_error(self:G,to x:Any)->isize = {\n" + b.String() + "  -1\n}"
}

// borrows writes the function behind slop.Borrows. A method that asks whether
// its receiver is nil can take care of that itself.
func (c *ctx) borrows() string {
	var b strings.Builder
	for _, id := range c.boxedList {
		t := c.idTypes[id-1]
		if _, ok := t.Underlying().(*types.Pointer); !ok {
			continue
		}
		for _, name := range []string{"Format", "GoString", "Error", "String"} {
			if m := types.NewMethodSet(t).Lookup(nil, name); m != nil && c.needsValue(m, map[types.Object]bool{}) {
				fmt.Fprintf(&b, "  if t==%s && name==%s { return true }\n", c.typeNumber(t), quote(name))
			}
		}
	}
	return "fn borrows(t:usize,name:Bytes)->Bool !{} = {\n" + b.String() + "  false\n}"
}

// zeros writes the function behind slop.Zero.
func (c *ctx) zeros() string {
	var b strings.Builder
	for _, id := range c.boxedList {
		t := c.idTypes[id-1]
		r := c.rep(t)
		if p, ok := t.Underlying().(*types.Pointer); ok {
			to := c.elem(p.Elem())
			fmt.Fprintf(&b, "  if t==%s { return Any(t,%s) }\n", c.typeNumber(t), to.first(fmt.Sprintf("alloc(%d)", max(1, to.size))))
		} else if r.k == kSlice || r.k == kStruct || r.k == kArray {
			fmt.Fprintf(&b, "  if t==%s { return Any(t,alloc(%d)) }\n", c.typeNumber(t), r.size)
		}
	}
	return "fn zero_any(self:G,t:usize)->Any = {\n" + b.String() + "  Any(t,0)\n}"
}

// spell writes a type as package reflect does. With paths, each package has its
// whole path, as it does in the type arguments of a generic type.
func (c *ctx) spell(t types.Type, paths bool) string {
	name := func(t types.Type) string { return c.spell(t, paths) }
	of := func(p *types.Package) string {
		if p == nil {
			return ""
		} else if paths && p.Name() != "main" {
			return p.Path() + "."
		}
		return p.Name() + "."
	}
	list := func(t *types.Tuple, variadic bool) string {
		var out []string
		for v := range t.Variables() {
			out = append(out, name(v.Type()))
		}
		if last := len(out) - 1; variadic {
			out[last] = "..." + name(t.At(last).Type().(*types.Slice).Elem())
		}
		return "(" + strings.Join(out, ", ") + ")"
	}
	braces := func(word string, parts []string) string {
		if len(parts) == 0 {
			return word + " {}"
		}
		return word + " { " + strings.Join(parts, "; ") + " }"
	}
	switch t := types.Unalias(t).(type) {
	case *types.Basic:
		if t.Kind() == types.UnsafePointer {
			return "unsafe.Pointer"
		}
		return types.Typ[t.Kind()].Name() // byte is uint8
	case *types.Named:
		var args []string
		for _, a := range slices.AppendSeq(slices.Clone(c.localArgs[t]), t.TypeArgs().Types()) {
			args = append(args, c.spell(a, true))
		}
		s := of(t.Obj().Pkg()) + t.Obj().Name()
		if args != nil {
			s += "[" + strings.Join(args, ",") + "]"
		}
		return s
	case *types.Pointer:
		return "*" + name(t.Elem())
	case *types.Slice:
		return "[]" + name(t.Elem())
	case *types.Array:
		return fmt.Sprintf("[%d]%s", t.Len(), name(t.Elem()))
	case *types.Map:
		return "map[" + name(t.Key()) + "]" + name(t.Elem())
	case *types.Chan:
		switch in, ok := types.Unalias(t.Elem()).(*types.Chan); {
		case t.Dir() == types.RecvOnly:
			return "<-chan " + name(t.Elem())
		case t.Dir() == types.SendOnly:
			return "chan<- " + name(t.Elem())
		case ok && in.Dir() == types.RecvOnly:
			return "chan (" + name(in) + ")"
		}
		return "chan " + name(t.Elem())
	case *types.Signature:
		s := "func" + list(t.Params(), t.Variadic())
		switch t.Results().Len() {
		case 0:
			return s
		case 1:
			return s + " " + name(t.Results().At(0).Type())
		}
		return s + " " + list(t.Results(), false)
	case *types.Struct:
		var parts []string
		for i := range t.NumFields() {
			s := name(t.Field(i).Type())
			if !t.Field(i).Embedded() {
				s = t.Field(i).Name() + " " + s
			}
			if t.Tag(i) != "" {
				s += " " + strconv.Quote(t.Tag(i))
			}
			parts = append(parts, s)
		}
		return braces("struct", parts)
	case *types.Interface:
		var parts []string
		for m := range t.Methods() {
			s := m.Name() + strings.TrimPrefix(name(m.Type()), "func")
			if !m.Exported() {
				s = of(m.Pkg()) + s
			}
			parts = append(parts, s)
		}
		return braces("interface", parts)
	}
	return t.String()
}

// Package variables have fixed addresses.
func (c *ctx) global(v *types.Var) string {
	if _, ok := c.globals[v]; !ok {
		r := c.rep(v.Type())
		c.globals[v] = c.globalNext
		c.globalNext += max(r.size, 1)
		c.uses[v.Pkg()] = true
		q := c.p.pkgs[v.Pkg().Path()]
		for _, in := range q.Info.InitOrder {
			for _, l := range in.Lhs {
				if l == v {
					c.start(in, q)
				}
			}
		}
	}
	key := fmt.Sprintf("global:%s.%s@%d", v.Pkg().Path(), v.Name(), v.Pos())
	c.pkgOf[key] = v.Pkg().Name()
	n := c.uniq(key, "g_"+v.Name())
	if !c.filled[key] {
		c.filled[key] = true
		c.consts = append(c.consts, fmt.Sprintf("fn %s()->usize !{} = %d", n, c.globals[v]))
	}
	return n + "()"
}

// start queues the code that sets a package variable, unless it's there already.
func (c *ctx) start(in *types.Initializer, q *pkg) bool {
	if c.inits[in] != nil {
		return false
	}
	c.inits[in] = q
	c.globalFrom[in] = c.current
	c.queue = append(c.queue, func() { c.initializer(in, q) })
	return true
}

func (c *ctx) constant(o *types.Const) string {
	key := "const:" + o.Pkg().Path() + "." + o.Name() + fmt.Sprint(o.Pos())
	c.pkgOf[key] = o.Pkg().Name()
	n := c.uniq(key, o.Name())
	if !c.filled[key] {
		c.filled[key] = true
		r := c.rep(o.Type())
		c.consts = append(c.consts, "fn "+n+"()->"+r.name+" !{} = "+intLiteral(o.Val()))
	}
	return n + "()"
}

func intLiteral(v constant.Value) string {
	v = constant.ToInt(v)
	return v.ExactString()
}

func quote(s string) string {
	var b strings.Builder
	b.WriteByte('"')
	for _, ch := range []byte(s) {
		switch ch {
		case '"', '\\':
			b.WriteByte('\\')
			b.WriteByte(ch)
		case '\n':
			b.WriteString("\\n")
		case '\r':
			b.WriteString("\\r")
		case '\t':
			b.WriteString("\\t")
		default:
			b.WriteByte(ch)
		}
	}
	b.WriteByte('"')
	return b.String()
}

var _ = ast.IsExported
