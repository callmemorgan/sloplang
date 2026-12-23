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
	c := newCtx(p)
	c.throwing = findThrowing(p)
	c.globalNext = 128
	if *stack > 0 {
		if c.escapes, err = findEscapes(p, *dir, flag.Arg(0)); err != nil {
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
	c.loader(repPtr)
	c.storer(repPtr)
	entry := c.fnRef(m, nil)
	c.entry = entry
	c.dispatcher(nil, repUnit)
	c.settle()
	// A package's init functions run when the program uses anything else in it.
	started := map[string]string{}
	for again := true; again; {
		again = false
		for _, q := range p.all {
			if len(c.pkgFns[q.Path]) == 0 || !reachable(q.Path, last.Path) {
				continue
			}
			for _, o := range p.setup[q.Path] {
				if key := fmt.Sprint(o.Pos()); started[key] == "" {
					started[key] = c.fnRef(o, nil)
					c.settle()
					again = true
				}
			}
		}
	}
	ending := ""
	if q := p.pkgs["os"]; q != nil && len(c.pkgFns["os"]) > 0 {
		if o, ok := q.Types.Scope().Lookup("atExit").(*types.Func); ok {
			ending = "  " + c.fnRef(o, nil) + "()\n"
			c.settle()
		}
	}
	var starts []string
	for _, q := range p.all {
		for _, o := range p.setup[q.Path] {
			if n := started[fmt.Sprint(o.Pos())]; n != "" {
				starts = append(starts, n)
			}
		}
	}
	tail := c.finish()
	// Variables are set in the order that Go would, one package at a time.
	var first []string
	for _, q := range p.all {
		for _, in := range q.Info.InitOrder {
			if n := c.initNames[in]; n != "" {
				first = append(first, "  "+n+"()")
			}
		}
	}
	for _, s := range starts {
		first = append(first, "  "+s+"()")
	}
	if c.throwing != nil {
		ending += "  if word_get(self.h,2)!=0 { trap(\"panic\") }\n"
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
	fmt.Fprintf(&b, "fn start(self:G)->Unit = {\n  word_set(self.h,1,%d)\n  word_set(self.h,60,%d)\n  word_set(self.h,61,%d)\n%s\n  %s()\n%s}\n",
		stackEnd, c.globalNext, stackEnd, strings.Join(first, "\n"), entry, ending)
	fmt.Fprintf(&b, "fn main()->usize = {\n  let g=G(words(%d),word_map())\n  start(g)\n  let code=word_get(g.h,43)\n  if code==0 then 0 else code-1\n}\n", uint64(*heap)+uint64(*stack))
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
	fmt.Fprintf(os.Stderr, "%d functions, %d helpers, %d types, %d problems\n", len(c.funcs), len(c.helpers), len(c.typeDecls), len(c.problems))
}

// The standard library's own set up is left out.
func reachable(path, entry string) bool {
	return path == entry || strings.Contains(strings.Split(path, "/")[0], ".")
}
