package main

import (
	"fmt"
	"go/types"
	"strings"
)

// Go compares arrays and the values inside interfaces by what they hold. Here
// an array is an address, and so is any struct, slice or array in an
// interface. The helpers in this file look at what is behind the address.

// scalar says that a value takes one word and that equal values have the same
// word. An interface holds such a value directly.
func (r *rep) scalar() bool {
	switch r.k {
	case kReal, kSlice, kIface, kStruct, kArray:
		return false
	}
	return true
}

// plain says that Slop's own == compares two values as Go does.
func (r *rep) plain() bool {
	for _, x := range r.fields {
		if x.blank || !x.r.plain() {
			return false
		}
	}
	return r.k != kIface && r.k != kArray
}

// byWords says that two values are equal just when their words are. The two
// zeros of a real are equal without that, and an interface can hold anything.
// Fields called _ do not count.
func (r *rep) byWords() bool {
	for _, x := range r.fields {
		if x.blank || !x.r.byWords() {
			return false
		}
	}
	return r.k != kReal && r.k != kIface && (r.k != kArray || r.elem.byWords())
}

// item gives item i of the array at address p without copying it.
func (c *ctx) item(r *rep, p string) string {
	at := p + "+i"
	if r.elem.size > 1 {
		at += fmt.Sprintf("*%d", r.elem.size)
	}
	return c.peek(r.elem, at)
}

// same compares two values.
func (c *ctx) same(r *rep, a, b string) string {
	switch {
	case r.plain():
		return a + "==" + b
	case r.k == kIface:
		c.sameAny = true
		return "same_any(" + a + "," + b + ")"
	case r.k == kArray && r.byWords() && !r.partial():
		return fmt.Sprintf("same_words(%s,%s,%d)", a, b, r.size)
	}
	return c.helper("same:"+r.sfx, "same_"+r.sfx, func(name string) string {
		head := "fn " + name + "(self:G,a b:" + c.typeName(r) + ")->Bool = "
		if r.partial() {
			// The last word counts only as far as the array goes.
			n := r.n / 8
			if n > 0 {
				head += fmt.Sprintf("same_words(a,b,%d) && ", n)
			}
			return head + fmt.Sprintf("(heap_get(self.h,%s)^heap_get(self.h,%s))&%d==0", plus("a", n), plus("b", n), r.mask())
		}
		if r.k == kArray {
			return head + fmt.Sprintf("{\n  for i in 0..%d {\n    if !(%s) { return false }\n  }\n  true\n}", r.n, c.same(r.elem, c.item(r, "a"), c.item(r, "b")))
		}
		var parts []string
		for _, x := range r.fields {
			if !x.blank {
				parts = append(parts, c.same(x.r, "a."+x.name, "b."+x.name))
			}
		}
		if parts == nil {
			return head + "true"
		}
		if len(parts) <= 8 {
			return head + strings.Join(parts, " && ")
		}
		// The compiler limits how deep an expression can go.
		var b strings.Builder
		for len(parts) > 0 {
			n := min(8, len(parts))
			fmt.Fprintf(&b, "  if !(%s) { return false }\n", strings.Join(parts[:n], " && "))
			parts = parts[n:]
		}
		return head + "{\n" + b.String() + "  true\n}"
	}) + "(" + a + "," + b + ")"
}

// canonical gives equal map keys the same words. The two zeros become one, each
// NaN gets a number that no other has, because Go never finds one again, and an
// interface gets the address of the first equal value that was a key. Only a
// new key has to keep its values. Without that, one that was never in a key
// gets 0 instead, which no key has.
func (c *ctx) canonical(r *rep, v, keep string) string {
	switch {
	case r.byWords():
		return v
	case r.k == kIface:
		c.keyAny = true
		return "canonical_any(" + v + "," + keep + ")"
	}
	return c.helper("canonical:"+r.sfx, "canonical_"+r.sfx, func(name string) string {
		head := "fn " + name + "(self:G,v:" + c.typeName(r) + ",keep:Bool)->" + c.typeName(r) + " = "
		if r.k == kReal {
			n := c.globalNext
			c.globalNext++
			return head + fmt.Sprintf("{\n  if v==v { return v+0.0 }\n  let n=heap_get(self.h,%d)+1\n  heap_set(self.h,%d,n)\n  word_f64(9221120237041090560|n)\n}", n, n)
		}
		if r.k == kArray {
			at := fmt.Sprintf("p+i*%d", r.elem.size)
			return head + fmt.Sprintf("{\n  let p=%s\n  for i in 0..%d { %s }\n  p\n}", c.load(r, "v"), r.n, c.store(r.elem, at, c.canonical(r.elem, c.item(r, "p"), "keep")))
		}
		var parts []string
		for _, x := range r.fields {
			if x.blank {
				parts = append(parts, c.zero(x.r))
			} else {
				parts = append(parts, c.canonical(x.r, "v."+x.name, "keep"))
			}
		}
		return head + c.typeName(r) + "(" + strings.Join(parts, ",") + ")"
	}) + "(" + v + "," + keep + ")"
}

// first keeps one address for each value, in a map from value to address.
func (c *ctx) first(r *rep, p string) string {
	return c.helper("first:"+r.sfx, "first_"+r.sfx, func(name string) string {
		m := c.globalNext
		c.globalNext++
		kept := fmt.Sprintf("heap_get(self.h,%d)", m)
		own := "p"
		if !r.byWords() {
			own = c.box(r, "v") // A lookup with -0 can come before the key itself.
		}
		return fmt.Sprintf(`fn %s(self:G,p:usize,keep:Bool)->usize = {
  let v=%s
  if !keep {
    let was=%s
    return if was==0 then 0 else ptr_at(was)
  }
  if %s==0 { heap_set(self.h,%d,new_map(%d,1)) }
  let at=%s
  if ptr_at(at)==0 { put_ptr(at,%s) }
  ptr_at(at)
}`, name, c.canonical(r, c.peek(r, "p"), "keep"), c.lookup("find", r, kept, "v"), kept, m, r.size, c.lookup("slot", r, kept, "v"), own)
	}) + "(" + p + ",keep)"
}

// inside writes a function that treats each type in an interface as its own.
func (c *ctx) inside(head, tail string, arm func(r *rep) string) string {
	var b strings.Builder
	b.WriteString(head)
	for _, id := range c.boxedList {
		t := c.idTypes[id-1]
		if r := c.rep(t); !types.Comparable(t) {
			fmt.Fprintf(&b, "  if x.t==%s { trap(\"an interface holds a type that has no ==\") }\n", c.typeNumber(t))
		} else if !r.scalar() {
			fmt.Fprintf(&b, "  if x.t==%s { return %s }\n", c.typeNumber(t), arm(r))
		}
	}
	return b.String() + tail
}

func (c *ctx) insides() (out []string) {
	if c.sameAny {
		out = append(out, fmt.Sprintf("fn same_any(self:G,x y:Any)->Bool = if x.t!=y.t then false else if x.t<%d then x.v==y.v else same_inside(x,y)", simple))
		out = append(out, c.inside("fn same_inside(self:G,x y:Any)->Bool = {\n", "  x.v==y.v\n}", func(r *rep) string {
			if r.k == kStruct {
				return c.same(r, c.peek(r, "x.v"), c.peek(r, "y.v"))
			}
			return c.same(r, c.unbox(r, "x.v"), c.unbox(r, "y.v"))
		}))
	}
	if c.keyAny {
		out = append(out, c.inside(fmt.Sprintf("fn canonical_any(self:G,x:Any,keep:Bool)->Any = {\n  if x.t<%d { return x }\n", simple), "  x\n}", func(r *rep) string {
			if r.k == kReal {
				return "Any(x.t," + c.toWord(r, c.canonical(r, c.unbox(r, "x.v"), "keep")) + ")"
			}
			return "Any(x.t," + c.first(r, "x.v") + ")"
		}))
	}
	return out
}
