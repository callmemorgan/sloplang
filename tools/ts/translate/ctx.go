package main

import (
	"fmt"
	"go/ast"
	"go/constant"
	"go/token"
	"go/types"
	"os"
	"regexp"
	"sort"
	"strings"
)

// ctx holds what the whole output shares.
type ctx struct {
	entry    string // the name of main
	escapes  *escapes
	makerID  map[string]int // the closure number behind each maker
	p        *program
	throwing *throwing // nil when nothing catches a panic
	tctx     *types.Context
	keys     map[types.Type]string
	reps     map[types.Type]*rep
	repKeys  map[string]*rep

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

	problems  map[string]int
	valueIDs  map[string]int
	initNames map[*types.Initializer]string

	current    string            // the function being translated
	from       map[string]string // who first called each function
	pkgFns     map[string][]string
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
	c := &ctx{p: p, makerID: map[string]int{}, tctx: types.NewContext(), keys: map[types.Type]string{}, reps: map[types.Type]*rep{},
		repKeys: map[string]*rep{}, names: map[string]string{}, taken: map[string]bool{}, pkgOf: map[string]string{},
		filled: map[string]bool{}, globals: map[*types.Var]int{}, inits: map[*types.Initializer]*pkg{},
		typeIDs: map[string]int{}, boxed: map[int]bool{}, closures: map[string]*[]closure{}, sigs: map[string]*sigInfo{},
		methods: map[string]*ifaceMethod{}, asserts: map[string]*ifaceAssert{}, problems: map[string]int{}, valueIDs: map[string]int{}, initNames: map[*types.Initializer]string{}, from: map[string]string{}, pkgFns: map[string][]string{}, globalFrom: map[*types.Initializer]string{}}
	for _, w := range strings.Fields(reservedWords) {
		c.taken[w] = true
	}
	for _, m := range regexp.MustCompile(`(?m)^(?:fn|type) (\w+)`).FindAllStringSubmatch(runtimeText, -1) {
		c.taken[m[1]] = true
	}
	c.taken["type_width"], c.taken["type_kind"], c.taken["type_name"], c.taken["go_kind"], c.taken["start"] = true, true, true, true, true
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
buf_size buf_bytes buf_take_bytes words word_len word_pop word_get word_set word_push word_truncate strings text_set
text_get text_append text_length word_map map_len map_get map_has map_put map_add map_key flush_stdout stdout_bytes
env_value working_dir find_control skip_range regex_found byte_vec vec_push vec_extend vec_bytes number_text parse_num
rfind_byte usize_max real_end core_require core_fold_ascii main baseline print_error open_read file_error input_chunk
scan_tree sum_files sum_chunks walk_files probe_files try_sum_chunks sum_files_limited sum_files_joined capture_in run_copies
replace_durable stdin_is_pipe stdout_is_tty move clear find_byte find_bytes read_file map_file unescape
G Slice Any R Status Report Exited Signalled LaunchError CaptureError TimedOut OutputLimit capture`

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
	if c.problems[m] == 0 {
		fmt.Fprintf(os.Stderr, "%s: %s in %s\n", c.p.fset.Position(pos), m, c.why(c.current))
	}
	c.problems[m]++
	return m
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
		return "word_get(self.h," + v + ")"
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

func (c *ctx) loader(r *rep) string {
	return c.helper("load:"+r.sfx, r.sfx+"_at", func(name string) string {
		switch r.k {
		case kSlice:
			return "fn " + name + "(self:G,p:usize)->Slice = Slice(word_get(self.h,p),word_int(word_get(self.h,p+1)),word_int(word_get(self.h,p+2)))"
		case kIface:
			return "fn " + name + "(self:G,p:usize)->Any = Any(word_get(self.h,p),word_get(self.h,p+1))"
		case kStruct:
			return "fn " + name + "(self:G,p:usize)->" + c.typeName(r) + " = " + c.build(r, "p")
		}
		return "fn " + name + "(self:G,p:usize)->" + r.name + " = " + c.fromWord(r, "word_get(self.h,p)")
	})
}

func plus(p string, off int) string {
	if off == 0 {
		return p
	}
	return fmt.Sprintf("%s+%d", p, off)
}

func (c *ctx) build(r *rep, p string) string {
	var b strings.Builder
	b.WriteString(c.typeName(r) + "(")
	for i, f := range r.fields {
		if i > 0 {
			b.WriteByte(',')
		}
		b.WriteString(c.load(f.r, plus(p, f.off)))
	}
	b.WriteByte(')')
	return b.String()
}

func (c *ctx) store(r *rep, at, v string) string {
	switch r.k {
	case kUnit, kEmpty:
		return ""
	case kArray:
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
			return "fn " + name + "(self:G,p:usize,v:Slice)->Unit = {\n  word_set(self.h,p,v.at)\n  word_set(self.h,p+1,int_word(v.len))\n  word_set(self.h,p+2,int_word(v.cap))\n}"
		case kIface:
			return "fn " + name + "(self:G,p:usize,v:Any)->Unit = {\n  word_set(self.h,p,v.t)\n  word_set(self.h,p+1,v.v)\n}"
		case kStruct:
			var b strings.Builder
			for _, f := range r.fields {
				if s := c.store(f.r, plus("p", f.off), "v."+f.name); s != "" {
					b.WriteString("  " + s + "\n")
				}
			}
			return "fn " + name + "(self:G,p:usize,v:" + c.typeName(r) + ")->Unit = {\n" + b.String() + "}"
		}
		return "fn " + name + "(self:G,p:usize,v:" + r.name + ")->Unit = word_set(self.h,p," + c.toWord(r, "v") + ")"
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
	c.idTypes = append(c.idTypes, t)
	id := len(c.idTypes)
	c.typeIDs[k] = id
	return id
}

func (c *ctx) typeNumber(t types.Type) string {
	id := c.typeID(t)
	want := "t_" + c.shortType(t)
	return c.helper(fmt.Sprintf("typeid:%d", id), want, func(name string) string {
		return fmt.Sprintf("fn %s()->usize !{} = %d", name, id)
	}) + "()"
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
	b.WriteString(")->" + c.typeName(r) + " = {\n  trap(" + quote(msg) + ")\n  " + c.zero(r) + "\n}")
	return b.String()
}

// Calls through function values go by the shape of the signature.
func (c *ctx) dispatcher(params []*rep, result *rep) string {
	k := ""
	for _, p := range params {
		k += "_" + p.sfx
	}
	if result.k != kUnit {
		k += "_to_" + result.sfx
	}
	n, ok := c.sigs[k]
	if !ok {
		n = &sigInfo{name: c.uniq("call:"+k, "call"+k), params: params, result: result}
		c.sigs[k] = n
		c.sigOrder = append(c.sigOrder, k)
		c.closures[k] = &[]closure{}
	}
	return n.name
}

func (c *ctx) addClosure(params []*rep, result *rep, call string) int {
	k := ""
	for _, p := range params {
		k += "_" + p.sfx
	}
	if result.k != kUnit {
		k += "_to_" + result.sfx
	}
	c.dispatcher(params, result)
	c.nclosure++
	l := c.closures[k]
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
	var kinds, names, widths, goKinds strings.Builder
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
		if k != 0 {
			fmt.Fprintf(&kinds, "  if t==%s { return %d }\n", c.typeNumber(t), k)
		}
		fmt.Fprintf(&names, "  if t==%s { return %s }\n", c.typeNumber(t), quote(types.TypeString(t, func(p *types.Package) string { return p.Name() })))
	}
	out = append(out, "fn type_width(t:usize)->usize !{} = {\n"+widths.String()+"  0\n}")
	out = append(out, "fn type_kind(t:usize)->isize !{} = {\n"+kinds.String()+"  0\n}", "fn type_name(t:usize)->Bytes !{} = {\n"+names.String()+"  \"<nil>\"\n}")
	out = append(out, "fn go_kind(t:usize)->usize !{} = {\n"+goKinds.String()+"  0\n}")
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

// Package variables have fixed addresses.
func (c *ctx) global(v *types.Var) string {
	if _, ok := c.globals[v]; !ok {
		r := c.rep(v.Type())
		c.globals[v] = c.globalNext
		c.globalNext += max(r.size, 1)
		q := c.p.pkgs[v.Pkg().Path()]
		for _, in := range q.Info.InitOrder {
			for _, l := range in.Lhs {
				if l == v && c.inits[in] == nil {
					c.inits[in] = q
					c.globalFrom[in] = c.current
					c.queue = append(c.queue, func() { c.initializer(in, q) })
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
