"""Slice proofs for whole words, rejected edits and a native trace that checks every word of the heap."""

from collections import Counter
import random
import unittest
from unittest import mock

from lab import ts_slices
from lab.test_ts_bytes import HelperChecks, fold, operations
from lab.ts_heap import Checks, Runtime


WORDS = 1 << 21
WIDTHS = 0, 1, 2, 5
DRIVER = b"""
// Eight slices live in words 128 to 151. Two neighbors share a width, so one
// can go into the other. Each operation takes eight bytes of input.
fn slot(self:G,k:usize)->Slice = {
  let p=128+k*3
  Slice(heap_get(self.h,p),isize(heap_get(self.h,p+1)),isize(heap_get(self.h,p+2)))
}
fn keep(self:G,k:usize,s:Slice)->Unit = {
  let p=128+k*3
  heap_set(self.h,p,s.at)
  heap_set(self.h,p+1,usize(s.len))
  heap_set(self.h,p+2,usize(s.cap))
}
fn fold(sum x:usize)->usize = sum *% 1099511628211 ^ x
fn skipping(s:Slice,k w:usize)->Slice = Slice(s.at+k*w,s.len-isize(k),s.cap-isize(k))
fn exercise(self:G,in src:[u8])->Unit = {
  // The runtime keeps the first 128 words for itself, with the heap cursor in word 1.
  for i in 0..128 { heap_set(self.h,i,i+7) }
  heap_set(self.h,1,160)
  heap_set(self.h,38,heap_len(self.h))
  for turn in 0..src.len/8 {
    let o=turn*8
    let a=widen(src[o+1])%8
    let w=if a<2 then 0 else if a<4 then 1 else if a<6 then 2 else 5
    let to=slot(a)
    let from=slot(a/2*2+widen(src[o+2])%2)
    let x=widen(src[o+3])
    let y=widen(src[o+4])
    let op=if to.len>900 then 0 else widen(src[o])%10
    let mut extra=0
    if op==0 { keep(a,make_slice(isize(x%12),isize(x%12+y%12),w)) }
    if op==1 { keep(a,append_all(to,from,w)) }
    if op==2 { keep(a,append_zero(to,isize(if y%8==0 then 100+x else x%12),w)) }
    if op==3 {
      // Skip some elements on one side, so that a copy within one slice moves them down or up.
      let down=if y%4==1 && from.len>0 then x%usize(from.len) else 0
      let up=if y%4==3 && to.len>0 then x%usize(to.len) else 0
      extra=usize(copy_slice(skipping(to,up,w),skipping(from,down,w),w))
    }
    if op==4 { clear_slice(to,w) }
    if op==5 {
      let most=usize(from.cap)
      let c=widen(src[o+5])%(most+1)
      let hi=y%(c+1)
      let lo=x%(hi+1)
      keep(a,Slice(from.at+lo*w,isize(hi-lo),isize(c-lo)))
    }
    if op==6 { keep(a,Slice(copied(from.at,usize(from.len)*w),from.len,from.len)) }
    if op==7 && to.len>0 { swap_items(to.at,w,x%usize(to.len),y%usize(to.len)) }
    if op==8 {
      let d=grown(to,1,w)
      for k in 0..w { heap_set(self.h,d.at+usize(to.len)*w+k,x*256+y+k) }
      keep(a,d)
    }
    if op==9 { keep(a,make_list(isize(x%12),w)) }
    let s=slot(a)
    let mut sum=fold(fold(s.at,usize(s.len)),usize(s.cap))
    for i in s.at..s.at+usize(s.cap)*w { sum=fold(sum,heap_get(self.h,i)) }
    print_num(fold(sum,extra))
  }
  // Each answer above covers one slice. A stray write anywhere else shows up here.
  for i in 128..152 { heap_set(self.h,i,0) }
  let mut sum=0
  for i in 0..heap_len(self.h) { sum=fold(sum,heap_get(self.h,i)) }
  print_num(sum)
}
fn main(in src:[u8])->Unit = exercise(G(word_heap(2097152),word_map()),src)
"""


def answers(data, seen):
    """Run the operations on one list that stands for the whole heap. Count the cases that are easy to miss."""
    heap, top, slots = [i+7 for i in range(128)]+[0]*(WORDS-128), 160, [(0, 0, 0)]*8
    heap[38] = WORDS  # Where the words that alloc can give out end.

    def block(n):
        nonlocal top
        at, top = top, top+n
        return at

    def append(s, tail, w):
        at, size, cap = s
        total = size+len(tail)
        if not tail:
            return s
        if total > cap and w == 0:
            return 1, total, total
        if total > cap:
            quarter = cap+cap//4+192
            seen["a quarter more room"] += cap >= 256 and quarter > total
            cap = max(total, 2*cap if cap < 256 else quarter, 4 if total > 1 else 1)
            moved = block(cap*w)
            heap[moved:moved+size*w] = heap[at:at+size*w]
            at = moved
        heap[at+size*w:at+total*w] = [x for item in tail for x in item]
        return at, total, cap

    for o in range(0, len(data), 8):
        op, a, x, y, z = data[o], data[o+1] % 8, *data[o+3:o+6]
        w, b = WIDTHS[a//2], a//2*2+data[o+2] % 2
        (at, size, cap), (at2, size2, cap2) = to, source = slots[a], slots[b]
        op, extra = 0 if size > 900 else op % 10, 0
        content = [heap[at2+i*w:at2+i*w+w] for i in range(size2)]
        if op in (0, 9):
            cap = x % 12+(y % 12 if op == 0 else 0)
            slots[a] = block(cap*w) if cap and w else 1, x % 12, cap
        elif op == 1:
            slots[a] = append(to, content, w)
        elif op == 2:
            slots[a] = append(to, [[0]*w]*(x % 12 if y % 8 else 100+x), w)
        elif op == 3:
            down, up = x % size2 if y % 4 == 1 and size2 else 0, x % size if y % 4 == 3 and size else 0
            extra, source_at, target_at = min(size-up, size2-down), at2+down*w, at+up*w
            seen["a copy down that overlaps"] += target_at < source_at < target_at+extra*w
            seen["a copy up that overlaps"] += source_at < target_at < source_at+extra*w
            heap[target_at:target_at+extra*w] = [x for item in content[down:down+extra] for x in item]
        elif op == 4:
            heap[at:at+size*w] = [0]*(size*w)
        elif op == 5:
            c = z % (cap2+1)
            hi = y % (c+1)
            lo = x % (hi+1)
            slots[a] = at2+lo*w, hi-lo, c-lo
        elif op == 6:
            slots[a] = block(size2*w), size2, size2
            heap[slots[a][0]:slots[a][0]+size2*w] = [x for item in content for x in item]
        elif op == 7 and size:
            i, j = at+x % size*w, at+y % size*w
            heap[i:i+w], heap[j:j+w] = heap[j:j+w], heap[i:i+w]
        elif op == 8:
            slots[a] = append(to, [[x*256+y+k for k in range(w)]], w)
        at, size, cap = slots[a]
        total = fold(fold(at, size), cap)
        for item in heap[at:at+cap*w]:
            total = fold(total, item)
        yield fold(total, extra)
    heap[1], total = top, 0
    for item in heap:
        total = fold(total, item)
    yield total


# An unusual input for each helper. The proofs may not treat it differently.
HELPERS = {
    b"make_slice": b"c==9", b"make_list": b"n==9", b"copied": b"n==9", b"grown": b"n==9", b"append_zero": b"n==9",
    b"append_all": b"t.len==9", b"copy_slice": b"to.len==9", b"clear_slice": b"s.len==9", b"swap_items": b"i==9",
}


class SliceProofs(HelperChecks, unittest.TestCase):
    def test_native_operations_match_a_model_of_the_whole_heap(self):
        data, seen = operations(2026, 6000), Counter()
        self.assertEqual(self.run_native(DRIVER, data), list(answers(data, seen)))
        self.assertEqual(len(seen), 3)
        self.assertGreater(min(seen.values()), 10, seen)

    def test_no_helper_stops_without_a_reason(self):
        for helper, unusual in HELPERS.items():
            change = self.starting(helper, b"if "+unusual+b" { trap(\"no\") }")
            self.reject(ts_slices.check_elements, ((*change, helper.decode()+" stops only when it has to: sat"),))

    def test_no_helper_touches_the_words_of_the_runtime(self):
        # Word 60 is where the next stack frame starts.
        for helper, unusual in HELPERS.items():
            change = self.starting(helper, b"if "+unusual+b" { heap_set(self.h,60,0) }")
            self.reject(ts_slices.check_elements, ((*change, helper.decode()+" .*: sat"),))

    def test_facts_about_products_need_a_proof(self):
        def size_grows(size, width, m, n):
            return ts_slices.z3.Implies(m < n, size(m) < size(n))

        runtime = Runtime(self.source, self.compiler)
        for name, wrong, goal in (
            ("alone", lambda size, width, n: size(n) >= n, "elements take no words"),
            ("ordered", size_grows, "a smaller number leaves room"),
            ("joined", lambda size, m, n, total: size(m)+size(n) == size(total), "two runs of elements"),
        ):
            with self.subTest(fact=name), mock.patch.object(ts_slices, name, wrong), self.assertRaisesRegex(ValueError, goal+".*: sat"):
                ts_slices.check_elements(Checks(), runtime)

    def test_new_slices_have_the_requested_shape_and_are_never_nil(self):
        check = b"  let ok=if n>=0 && n<=c then 0 else outside()\n"
        fit = check+b"  Slice(if c==0 || w==0 then 1 else alloc(usize(c)*w),n,c)"
        block = check+b"  let p=if c==0 || w==0 then 1 else alloc(usize(c)*w)\n"
        right = "make_slice case 1 gives the right result"
        self.reject(ts_slices.check_elements, (
            (fit, fit.replace(b"n>=0 && n<=c", b"n<=c"), right+".*: sat"),
            (fit, fit.replace(b"n>=0 && n<=c", b"n>=0"), right+".*: sat"),
            (fit, fit.replace(b"n>=0 && n<=c", b"n>=0 && n<c"), "make_slice stops only when it has to: sat"),
            (fit, fit.replace(b"then 1 else", b"then 0 else"), right+": sat"),
            (fit, fit.replace(b"usize(c)*w", b"usize(c)"), right+": sat"),
            (fit, fit.replace(b"usize(c)*w", b"usize(n)*w"), right+": sat"),
            (fit, fit.replace(b",n,c)", b",c,c)"), right+": sat"),
            (fit, fit.replace(b",n,c)", b",n,n)"), right+": sat"),
            # The words just before the new block belong to something else.
            (fit, block+b"  let at=if c==1 && w>0 && p>=128+usize(c)*w then p-usize(c)*w else p\n"
                        b"  if at!=p { let done=clear_frame(at,usize(c)*w) }\n  Slice(at,n,c)", right+": sat"),
            (fit, block+b"  if n<c && w>0 { heap_set(self.h,p+usize(n)*w,1) }\n  Slice(p,n,c)",
             "make_slice case 1 leaves the right words: sat"),
            (b" = make_slice(n,n,w)\n", b" = make_slice(0,n,w)\n", "make_list case 1 gives the right result: sat"),
            (b" = make_slice(n,n,w)\n", b" = {\n  let s=make_slice(n,n,w)\n  if n>0 && w>0 { heap_set(self.h,s.at,1) }\n  s\n}\n",
             "make_list case 1 leaves the right words: sat"),
        ))

    def test_a_path_that_stops_still_has_to_keep_its_claims(self):
        # Slop rounds -1/2 to 0, so this returns a slice longer than its capacity. The model rounds
        # down and takes the inner branch, where the program stops. The claim rules that out.
        make = b"  Slice(if c==0 || w==0 then 1 else alloc(usize(c)*w),n,c)"
        check = b"  let ok=if n>=0 && n<=c then 0 else outside()\n"+make
        halves = (b"  if n<0 { trap(\"no\") }\n  if n>c {\n    if (c-n)/2<0 {\n      let ok=outside()\n"
                  b"      if w==0 { return Slice(1,n,c) }\n    }\n    return Slice(1,n,c)\n  }\n"+make)
        self.reject(ts_slices.check_elements, ((check, halves, "make_slice stays within bounds until it stops: sat"),))

    def test_growing_keeps_old_elements_in_a_block_of_its_own(self):
        stay = b"  let len=s.len+n\n  if len<=s.cap { return Slice(s.at,len,s.cap) }\n  // An empty"
        empty = b"  if w==0 { return Slice(1,len,len) }\n"
        twice = b"if s.cap<256 then s.cap*2 else s.cap+s.cap/4+192"
        least = b"  let least=if twice<len then len else twice\n  let cap=if least<4 && len>1 then 4 else least\n"
        block, copy = b"  let p=alloc(usize(cap)*w)\n", b"  copy_words(p,s.at,usize(s.len)*w)\n"
        right, contents = "grown case 3 gives the right result", "grown case 3 leaves the right words: sat"
        self.reject(ts_slices.check_elements, (
            (stay, stay.replace(b"len<=", b"len<"), "grown stops only when it has to: sat"),
            (stay, stay.replace(b"len,s.cap)", b"len,len)"), "grown case 1 gives the right result: sat"),
            (empty, empty.replace(b"(1,", b"(0,"), "grown case 2 gives the right result: sat"),
            (empty, empty.replace(b"len,len", b"len,s.cap"), "grown case 2 gives the right result: sat"),
            (empty, b"", "grown stops only when it has to: sat"),
            # Appending one at a time would then copy every element each time.
            (twice, twice.replace(b"s.cap*2", b"s.cap+1"), right+": sat"),
            (twice, twice.replace(b"+s.cap/4", b""), right+": sat"),
            (twice, twice.replace(b"s.cap/4", b"s.cap/8"), right+": sat"),
            (least, least.replace(b"if twice<len then len else twice", b"twice"), right+": sat"),
            (least, least.replace(b" && len>1 then 4", b" && len>1 then 2"), right+".*: sat"),
            (block, block.replace(b"cap", b"least"), right+".*: sat"),
            (block, block.replace(b"*w", b""), right+".*: sat"),
            # The block just before this slice can belong to another one.
            (block, block.replace(b"let p", b"let fresh")
             + b"  let p=if cap==4 && s.cap>0 && w>0 && s.at>=128+4*w then s.at-4*w else fresh\n", right+": sat"),
            # A count above the number of words in use is as good as any other.
            (copy, copy+b"  if usize(n)>p { heap_set(self.h,p+usize(s.len)*w,7) }\n", contents),
            (copy, b"", contents),
            (copy, copy.replace(b"*w", b""), contents),
            (copy, copy.replace(b"s.len", b"s.cap"), contents),
            (copy+b"  Slice(p,len,cap)", copy+b"  Slice(p,s.len,cap)", right+": sat"),
        ))

    def test_appends_put_the_new_elements_after_the_old_ones(self):
        sign = b"  if n<0 { trap(\"makeslice: len out of range\") }\n  if n==0 { return s }\n  let d=grown(s,n,w)\n"
        clear = b"  if d.at==s.at && w>0 {\n    let done=clear_frame(d.at+usize(s.len)*w,usize(n)*w)\n  }\n  d\n"
        copy = b"  copy_words(d.at+usize(s.len)*w,t.at,usize(t.len)*w)\n  d\n"
        self.reject(ts_slices.check_elements, (
            # An append in place can land on elements that a longer slice left behind.
            (clear, clear.replace(b"==", b"!="), "append_zero case 2 leaves the right words: sat"),
            (clear, clear.replace(b"d.at+usize(s.len)*w", b"d.at"), "append_zero case 2 leaves the right words: sat"),
            (clear, clear.replace(b"usize(n)*w", b"usize(n)"), "append_zero case 2 .*: sat"),
            (clear, clear.replace(b"  d\n", b"  s\n"), "append_zero case 2 gives the right result: sat"),
            (sign, sign.replace(b"trap(\"makeslice: len out of range\")",
                                b"\n    if s.len+n<0 { trap(\"short\") }\n    return grown(s,n,w)\n "),
             "append_zero case 1 gives the right result: sat"),
            (copy, copy.replace(b"t.at", b"d.at"), "append_all case 2 leaves the right words: sat"),
            (copy, copy.replace(b"t.at", b"t.at+1"), "append_all case 2 .* within bounds: sat"),
            (clear, clear.replace(b"usize(n)*w", b"usize(n)*w+1"), "append_zero case 2 .* within bounds: sat"),
            # The new elements can come from the place where they go.
            (copy, b"  if w>0 { let done=clear_frame(d.at+usize(s.len)*w,usize(t.len)*w) }\n"+copy,
             "append_all case 2 leaves the right words: sat"),
            (copy, copy.replace(b"usize(s.len)*w", b"usize(s.len)"), "append_all case 2 .*: sat"),
            (copy, copy.replace(b"usize(t.len)*w", b"usize(t.len)"), "append_all case 2 .*: sat"),
            (copy, copy.replace(b"  d\n", b"  s\n"), "append_all case 2 gives the right result: sat"),
            (copy, b"  heap_set(self.h,60,0)\n"+copy, "append_all case 2 .* within bounds: sat"),
        ))

    def test_copies_and_clears_move_whole_elements(self):
        block, copied = b"  let p=alloc(n)\n  copy_words(p,from,n)\n", "copied case 1 "
        words = b"  copy_words(to.at,from.at,usize(n)*w)\n"
        copy = words+b"  n\n"
        clear = b"  for i in 0..usize(s.len)*w { heap_set(self.h,s.at+i,0) }\n"
        self.reject(ts_slices.check_elements, (
            (block, block.replace(b"alloc(n)", b"alloc(n/2)"), copied+".* within bounds: sat"),
            (block, block.replace(b"p,from,n", b"p,from,n/2"), copied+"leaves the right words: sat"),
            (block, block.replace(b"p,from,n", b"from,p,n"), copied+"leaves the right words: sat"),
            (block, block.replace(b"p,from,n", b"p,from+n+n,n"), copied+".* within bounds: sat"),
            (block+b"  p\n", block+b"  if n>1000000 { return from }\n  p\n", copied+"gives the right result: sat"),
            (copy, copy.replace(b"  n\n", b"  from.len\n"), "copy_slice case 1 gives the right result: sat"),
            (copy, copy.replace(b"to.at,from.at", b"from.at,to.at"), "copy_slice case 1 leaves the right words: sat"),
            (copy, copy.replace(b"*w", b""), "copy_slice case 1 .*: sat"),
            (words, b"  if w!=9 {\n  "+words+b"  }\n", "copy_slice case 2 leaves the right words: sat"),
            (copy, b"  let spare=alloc(1)\n"+copy, "copy_slice stops only when it has to: sat"),
            (clear, clear.replace(b"i,0)", b"i,1)"), "clear_slice fills the next part in its word loop: sat"),
            # Even a read whose result goes nowhere has to stay inside the heap.
            (clear, b"  let spare=heap_get(self.h,s.at+usize(s.len)*w)\n"+clear, "clear_slice case 1 .* within bounds: sat"),
            (clear, clear.replace(b"*w", b""), "clear_slice .*: sat"),
            (clear, clear.replace(b"s.len", b"s.cap"), "clear_slice case 1 leaves the right words: sat"),
            (clear, clear.replace(b"0..", b"1.."), "clear_slice enters its word loop with the words so far: sat"),
            (clear, clear.replace(b"{ heap_set", b"{\n    if i==3 { break }\n    heap_set"), "review Slop runtime, loop"),
        ))

    def test_a_swap_keeps_both_elements(self):
        turn = (b"  for k in 0..w {\n    let a=at+i*w+k\n    let b=at+j*w+k\n    let x=heap_get(self.h,a)\n"
                b"    heap_set(self.h,a,heap_get(self.h,b))\n    heap_set(self.h,b,x)\n  }\n")
        fills, contents = "swap_items fills the next part in its word loop", "swap_items case 1 leaves the right words: sat"
        self.reject(ts_slices.check_elements, (
            (turn, turn.replace(b"    heap_set(self.h,b,x)\n", b""), fills+": sat"),
            (turn, turn.replace(b"self.h,b,x", b"self.h,b,heap_get(self.h,a)"), fills+": sat"),
            (turn, turn.replace(b"at+j*w+k", b"at+j*w"), fills+": sat"),
            (turn, turn.replace(b"at+i*w+k", b"at+i+k"), fills+".*: sat"),
            (turn, turn.replace(b"0..w", b"0..(if w<1 then w else 1)"), contents),
            (turn, turn+b"  if i!=j && w>0 { heap_set(self.h,at+i*w,0) }\n", contents),
        ))

    def test_different_but_correct_code_still_passes(self):
        for before, after in (
            (b"if s.cap<256 then s.cap*2 else s.cap+s.cap/4+192", b"s.cap*2"),
            (b"  copy_words(to.at,from.at,usize(n)*w)\n  n\n", b"  if to.at!=from.at { copy_words(to.at,from.at,usize(n)*w) }\n  n\n"),
            (b"  for i in 0..usize(s.len)*w { heap_set(self.h,s.at+i,0) }\n",
             b"  let n=usize(s.len)*w\n  let done=clear_frame(s.at,n)\n"),
        ):
            with self.subTest(change=after):
                ts_slices.check_elements(Checks(), self.edit(before, after))


if __name__ == "__main__":
    unittest.main()
