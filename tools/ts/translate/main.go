package main

import (
	_ "embed"
	"flag"
	"fmt"
	"go/types"
	"os"
	"strings"
)

//go:embed runtime.slop
var runtimeText string

func main() {
	dir := flag.String("C", ".", "directory of the Go module")
	overlay := flag.String("overlay", "overlay", "directory of replacement packages")
	out := flag.String("o", "", "output file")
	heap := flag.Int("heap", 1<<29, "words of heap")
	stack := flag.Int("stack", 1<<26, "words of stack, or 0 to keep every variable in the heap")
	flag.Parse()
	// The runtime reserves words 0..127. The target's Words allocator
	// accepts at most PTRDIFF_MAX bytes, with eight bytes in each word.
	const maxWords = 1<<60 - 1
	if *heap < 128 || *stack < 0 || uint64(*heap)+uint64(*stack) > maxWords {
		fmt.Fprintln(os.Stderr, "need at least 128 heap words, a nonnegative stack and at most 2^60-1 words in total")
		os.Exit(1)
	}
	p, err := load(*dir, *overlay, flag.Arg(0))
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	var e *escapes
	if *stack > 0 {
		if e, err = findEscapes(p, *dir, flag.Arg(0)); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(1)
		}
	}
	last := p.all[len(p.all)-1]
	m, ok := last.Types.Scope().Lookup("main").(*types.Func)
	if !ok {
		fmt.Fprintln(os.Stderr, "no main function in", last.Path)
		os.Exit(1)
	}
	// Leaving out an init function also leaves out all that only it needs, so
	// the work starts over.
	left := map[*types.Func]bool{}
	c, started := begin(p, m, e, left)
	for c == nil {
		c, started = begin(p, m, e, left)
	}
	c.tell()
	ending := ""
	if q := p.pkgs["os"]; q != nil && len(c.pkgFns["os"]) > 0 {
		if o, ok := q.Types.Scope().Lookup("atExit").(*types.Func); ok {
			ending = "  " + c.fnRef(o, nil) + "()\n"
			c.settle()
		}
	}
	// A program that can save its heap goes on in this function in a later run.
	if o, ok := last.Types.Scope().Lookup("resumed").(*types.Func); ok {
		c.current = ""
		c.again = c.fnRef(o, nil)
		c.settle()
	}
	tail := c.finish()
	// Each package sets its late variables and then runs its init functions.
	order, late := p.startOrder()
	var first []string
	run := func(name string, throws bool) {
		first = append(first, "  "+name+"()")
		if throws {
			first = append(first, "  "+uncaught)
		}
	}
	set := func(q *pkg, now bool) {
		for _, in := range q.Info.InitOrder {
			if n := c.initNames[in]; n != "" && late[in.Lhs[0]] == now {
				run(n, c.throwing != nil && c.throwing.starts(q, in.Rhs))
			}
		}
	}
	for _, q := range p.all {
		set(q, false)
	}
	for _, q := range order {
		set(q, true)
		for _, o := range p.setup[q.Path] {
			if n := started[o]; n != "" {
				run(n, c.throwing != nil && c.throwing.bodies[p.decls[o]].throws)
			}
		}
	}
	if c.throwing != nil {
		ending += "  " + uncaught + "\n"
	}
	if c.globalNext < 128 || c.globalNext > *heap {
		fmt.Fprintf(os.Stderr, "globals need %d words. Rebuild with a larger --heap\n", c.globalNext)
		os.Exit(1)
	}
	stackEnd := uint64(c.globalNext) + uint64(*stack)
	var b strings.Builder
	b.WriteString(runtimeText)
	for _, part := range [][]string{c.typeDecls, c.consts, c.helpers, c.funcs, tail} {
		for _, s := range part {
			if s != "" {
				b.WriteString(s + "\n")
			}
		}
	}
	b.WriteString(c.plainStart())
	fmt.Fprintf(&b, "fn start(self:G)->Unit = {\n  heap_set(self.h,1,%d)\n  heap_set(self.h,38,heap_len(self.h))\n  heap_set(self.h,60,%d)\n  heap_set(self.h,61,%d)\n  plain_fns()\n%s\n  %s()\n%s}\n",
		stackEnd, c.globalNext, stackEnd, strings.Join(first, "\n"), c.entry, ending)
	begin := "  start(g)\n"
	if c.again != "" {
		fmt.Fprintf(&b, "fn go_on(self:G)->Unit = {\n  heap_set(self.h,60,%d)\n  %s()\n%s}\n", c.globalNext, c.again, ending)
		begin = "  let kept=state_open(g.h,g.names)\n  if kept>1 { return kept-2 }\n  if kept==1 { go_on(g) } else { start(g) }\n"
	}
	fmt.Fprintf(&b, "fn main()->usize = {\n  let g=G(word_heap(%d),word_map())\n%s  let code=heap_get(g.h,43)\n  if code==0 then 0 else code-1\n}\n", uint64(*heap)+uint64(*stack), begin)
	if *out == "" {
		os.Stdout.WriteString(b.String())
	} else if err := os.WriteFile(*out, []byte(b.String()), 0o644); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if w := os.Getenv("WHY"); w != "" {
		for _, q := range p.all {
			if n := c.pkgFns[q.Path]; len(n) > 0 {
				fmt.Fprintf(os.Stderr, "%5d %s\n", len(n), q.Path)
				if strings.HasPrefix(q.Path, w) {
					for _, x := range n {
						fmt.Fprintln(os.Stderr, "      ", c.why(x))
					}
				}
			}
		}
	}
	c.tell()
	fmt.Fprintf(os.Stderr, "%d functions, %d helpers, %d types, %d problems\n", len(c.funcs), len(c.helpers), len(c.typeDecls), len(c.problems))
}

// begin translates main and the init functions, with all that they call. If an
// init function in Go's library would stop the program, it adds it to left and
// gives up. Most of the library works without them.
func begin(p *program, m *types.Func, e *escapes, left map[*types.Func]bool) (*ctx, map[*types.Func]string) {
	c := newCtx(p)
	c.throwing = findThrowing(c)
	c.globalNext = 128
	c.escapes = e
	c.loader(repPtr)
	c.storer(repPtr)
	c.entry = c.fnRef(m, nil)
	c.dispatcher(nil, repUnit)
	c.settle()
	// Init functions run in the packages that the program uses or imports as _.
	// Calls in the first value of an unused variable only run if the name is _
	// or the variable is in the main package. Most of the others have no effect.
	last := p.all[len(p.all)-1]
	started := map[*types.Func]string{}
	for again := true; again; {
		again = false
		for _, q := range p.all {
			if q != last && !c.uses[q.Types] && !p.blank[q.Types] {
				continue
			}
			for _, in := range q.Info.InitOrder {
				if (q == last || in.Lhs[0].Name() == "_") && q.calls(in.Rhs) && c.start(in, q) {
					c.settle()
					again = true
				}
			}
			for _, o := range p.setup[q.Path] {
				if started[o] != "" || left[o] || c.closed(o) {
					continue
				}
				c.current = ""
				started[o] = c.fnRef(o, nil)
				c.settle()
				if !q.Module && len(c.gaps) > 0 && c.stops(started[o]) {
					left[o] = true
					return nil, nil
				}
				again = true
			}
		}
	}
	for _, q := range p.all {
		for _, o := range p.setup[q.Path] {
			if left[o] {
				c.current = ""
				c.problem(o.Pos(), "%s starts without this init function, because the overlay lacks something it needs", q.Path)
			}
		}
	}
	return c, started
}
