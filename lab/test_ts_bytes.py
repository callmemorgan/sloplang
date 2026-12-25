"""Byte proofs, rejected edits and a native trace that checks every byte of the heap."""

import random
import re
import unittest

from lab import ts_bytes
from lab.test_prove_ts_maps import RuntimeChecks
from lab.ts_heap import Checks


DRIVER = b"""
// Eight slices live in words 128 to 151. Each operation takes eight bytes of
// input. It names a target and a source, and the rest are lengths and text.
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
fn exercise(self:G,in src:[u8])->Unit = {
  // The runtime keeps the first 128 words for itself, with the heap cursor in word 1.
  for i in 0..128 { heap_set(self.h,i,i+7) }
  heap_set(self.h,1,160)
  heap_set(self.h,38,heap_len(self.h))
  for turn in 0..src.len/8 {
    let o=turn*8
    let a=widen(src[o+1])%8
    let to=slot(a)
    let from=slot(widen(src[o+2])%8)
    let x=widen(src[o+3])
    let y=widen(src[o+4])
    let start=if o<x%40 then 0 else o-x%40
    let text=src[start..o]
    let op=if to.len>300 then 0 else widen(src[o])%14
    let mut extra=0
    if op==0 { keep(a,make_bytes(isize(x%24),isize(x%24+y%24))) }
    if op==1 { keep(a,append_bytes(to,from)) }
    if op==2 { keep(a,append_zero_bytes(to,isize(x%20))) }
    if op==3 { keep(a,append_text(to,text)) }
    if op==4 { extra=usize(copy_byte_slice(to,from)) }
    if op==5 { extra=usize(copy_text(to,text)) }
    if op==6 { clear_bytes(to) }
    if op==7 {
      let most=usize(from.cap)
      let c=widen(src[o+5])%(most+1)
      let hi=y%(c+1)
      let lo=x%(hi+1)
      keep(a,Slice(from.at+lo,isize(hi-lo),isize(c-lo)))
    }
    if op==8 {
      let n=x%(usize(from.len)+1)
      keep(a,Slice(array_of_bytes(from,isize(n))<<3,isize(n),isize(n)))
    }
    if op==9 { keep(a,bytes_from_text(text)) }
    if op==10 {
      let b=buffer()
      buf_push(b,u8(x))
      push_slice(b,from)
      let copy=buf_take_bytes(b)
      for i in 0..copy.len { extra=fold(extra,widen(copy[i])) }
    }
    if op==11 && from.len>=8 {
      let p=from.at+x%(usize(from.len)-7)
      put_byte(p+y%8,u8(y))
      extra=fold(eight_at(p),four_at(p+4))
    }
    if op==13 { keep(a,append_byte(to,u8(x))) }
    if op==12 && to.len>0 { swap_items(to.at,~0,x%usize(to.len),y%usize(to.len)) }
    let s=slot(a)
    let mut sum=fold(fold(s.at,usize(s.len)),usize(s.cap))
    for i in s.at..s.at+usize(s.cap) { sum=fold(sum,widen(byte_at(i))) }
    print_num(fold(sum,extra))
  }
  // Each answer above covers the slices. A stray write anywhere else shows up here.
  for i in 128..152 { heap_set(self.h,i,0) }
  let mut sum=0
  for i in 0..heap_len(self.h) { sum=fold(sum,heap_get(self.h,i)) }
  print_num(sum)
}
fn main(in src:[u8])->Unit = exercise(G(word_heap(262144),word_map()),src)
"""


def fold(total, x):
    return total*1099511628211 & (1 << 64)-1 ^ x


def operations(seed, count):
    rng = random.Random(seed)
    return bytes(rng.randrange(256) for _ in range(8*count))


def answers(data):
    """Run the operations on one array that stands for the whole heap."""
    heap, top, slots = bytearray(8*262144), 160, [(0, 0, 0)]*8
    for i in range(128):
        heap[8*i] = i+7
    heap[8*38:8*39] = (262144).to_bytes(8, "little")  # Where the words that alloc can give out end.

    def block(n):
        nonlocal top
        at, top = 8*top, top+(n+7)//8
        return at

    def append(s, tail):
        at, size, cap = s
        if not tail:
            return s
        if size+len(tail) > cap:
            cap = max(16, (max(2*cap, size+len(tail))+7)//8*8)
            moved = block(cap)
            heap[moved:moved+size] = heap[at:at+size]
            at = moved
        heap[at+size:at+size+len(tail)] = tail
        return at, size+len(tail), cap

    for o in range(0, len(data), 8):
        op, a, b, x, y, z = data[o], data[o+1] % 8, data[o+2] % 8, *data[o+3:o+6]
        (at, size, cap), (at2, size2, cap2) = to, source = slots[a], slots[b]
        op, text, extra = 0 if size > 300 else op % 14, data[max(0, o-x % 40):o], 0
        content = bytes(heap[at2:at2+size2])
        if op == 0:
            cap = x % 24+y % 24
            slots[a] = block(cap) if cap else 1, x % 24, cap
        elif op == 1:
            slots[a] = append(to, content)
        elif op == 2:
            slots[a] = append(to, bytes(x % 20))
        elif op == 3:
            slots[a] = append(to, text)
        elif op in (4, 5):
            item = content if op == 4 else text
            extra = min(size, len(item))
            heap[at:at+extra] = item[:extra]
        elif op == 6:
            heap[at:at+size] = bytes(size)
        elif op == 7:
            c = z % (cap2+1)
            hi = y % (c+1)
            lo = x % (hi+1)
            slots[a] = at2+lo, hi-lo, c-lo
        elif op == 8:
            n = x % (size2+1)
            slots[a] = block(n), n, n
            heap[slots[a][0]:slots[a][0]+n] = content[:n]
        elif op == 9:
            slots[a] = append((1, 0, 0), text)
        elif op == 10:
            for item in (x, *content):
                extra = fold(extra, item)
        elif op == 13:
            slots[a] = append(to, bytes([x]))
        elif op == 12:
            if size:
                i, j = at+x % size, at+y % size
                heap[i], heap[j] = heap[j], heap[i]
        elif size2 >= 8:
            p = at2+x % (size2-7)
            heap[p+y % 8] = y
            extra = fold(int.from_bytes(heap[p:p+8], "little"), int.from_bytes(heap[p+4:p+8], "little"))
        at, size, cap = slots[a]
        total = fold(fold(at, size), cap)
        for item in heap[at:at+cap]:
            total = fold(total, item)
        yield fold(total, extra)
    heap[8:16], total = top.to_bytes(8, "little"), 0
    for i in range(0, len(heap), 8):
        total = fold(total, int.from_bytes(heap[i:i+8], "little"))
    yield total


# An unusual input for each helper. The proofs may not treat it differently.
HELPERS = {
    b"byte_at": b"p==1032", b"put_byte": b"p==1032", b"eight_at": b"p==1032", b"four_at": b"p==1032",
    b"copy_bytes": b"n==9", b"clear_byte_range": b"n==9", b"text_to": b"n==9", b"push_slice": b"s.len==9",
    b"make_bytes": b"c==9", b"make_byte_list": b"n==9", b"grown_bytes": b"n==9", b"append_zero_bytes": b"n==9",
    b"append_byte": b"x==9", b"append_bytes": b"t.len==9", b"append_text": b"t.len==9", b"bytes_from_text": b"s.len==9",
    b"array_of_bytes": b"n==9", b"copy_byte_slice": b"to.len==9", b"copy_text": b"t.len==9", b"clear_bytes": b"s.len==9",
    b"word_pointer": b"p==1032", b"swap_items": b"i==9",
}
# Every loop, its index and a statement that spoils the bytes filled before it.
LOOPS = (
    (b"for i in 0..head { put_byte(to+i,byte_at(from+i)) }", b"i", b"put_byte(to,0)"),
    (b"for i in 0..whole { heap_set(self.h,at+i,eight_at(from+head+(i<<3))) }", b"i", b"put_byte(to,0)"),
    (b"for i in head+(whole<<3)..n { put_byte(to+i,byte_at(from+i)) }", b"i", b"put_byte(to,0)"),
    (b"for i in 0..n { put_byte(to+(n-1-i),byte_at(from+(n-1-i))) }", b"i", b"put_byte(to,0)"),
    (b"for i in 0..head { put_byte(at+i,0) }", b"i", b"put_byte(at,1)"),
    (b"for i in 0..whole { heap_set(self.h,((at+head)>>3)+i,0) }", b"i", b"put_byte(at,1)"),
    (b"for i in head+(whole<<3)..n { put_byte(at+i,0) }", b"i", b"put_byte(at,1)"),
    (b"for i in 0..head { put_byte(to+i,t[i]) }", b"i", b"put_byte(to,0)"),
    (b"for k in 0..whole {\n    let i=head+(k<<3)\n", b"k", b"put_byte(to,0)"),
    (b"for i in head+(whole<<3)..n { put_byte(to+i,t[i]) }", b"i", b"put_byte(to,0)"),
    (b"for k in 0..n>>3 {\n    let x=eight_at(s.at+(k<<3))\n", b"k", b"buf_push(b,0)"),
    (b"for i in n>>3<<3..n { buf_push(b,byte_at(s.at+i)) }", b"i", b"buf_push(b,0)"),
)


class Only(Checks):
    """Prove the goals about one helper. The edit under test has to fail one of them."""

    def __init__(self, helper):
        super().__init__()
        self.helper = helper+" "

    def prove(self, name, *claims, **options):
        if name.startswith(self.helper):
            super().prove(name, *claims, **options)
        self.safety.clear()


class HelperChecks(RuntimeChecks):
    """Each edit names the goal that has to reject it, so no claim can go missing unnoticed."""

    def reject(self, checker, edits):
        for before, after, goal in edits:
            with self.subTest(change=after), self.assertRaisesRegex(ValueError, goal):
                checker(Only(goal.split()[0]), self.edit(before, after))

    def starting(self, helper, statement):
        """An edit that runs one more statement at the start of a helper."""
        line = re.search(rb"^fn %s\(.*$" % helper, self.source, re.M)[0]
        head, body = re.match(rb"(.*?\)->\w+(?: !\{\})? = )(.*)", line).groups()
        return line, head+b"{\n  "+statement+(b"" if body == b"{" else b"\n  "+body+b"\n}")


class ByteProofs(HelperChecks, unittest.TestCase):
    def check_for(self, helper):
        accessors = b"byte_at", b"put_byte", b"eight_at", b"four_at"
        fills = b"copy_bytes", b"clear_byte_range", b"text_to", b"push_slice"
        return (ts_bytes.check_accessors if helper in accessors else
                ts_bytes.check_fills if helper in fills else ts_bytes.check_slices)

    def test_no_helper_stops_without_a_reason(self):
        for helper, unusual in HELPERS.items():
            change = self.starting(helper, b"if "+unusual+b" { trap(\"no\") }")
            self.reject(self.check_for(helper), (
                (*change, helper.decode()+" (never stops (inside|for a range inside) the heap|stops only when it has to): sat"),))

    def test_no_helper_touches_the_words_of_the_runtime(self):
        # Word 60 is where the next stack frame starts.
        for helper, unusual in HELPERS.items():
            change = self.starting(helper, b"if "+unusual+b" { heap_set(self.h,60,0) }")
            self.reject(self.check_for(helper), ((*change, helper.decode()+" .*: sat"),))

    def test_every_loop_continues_from_the_bytes_so_far_and_runs_to_the_end(self):
        for loop, index, spoil in LOOPS:
            helper = re.findall(rb"^fn (\w+)", self.source[:self.source.index(loop)], re.M)[-1].decode()
            self.reject(ts_bytes.check_fills, (
                (loop, b"if n>0 { "+spoil+b" }\n"+loop, helper+" enters its .* loop with the bytes so far: sat"),
                (loop, loop.replace(b"{", b"{\nif "+index+b"==3 { trap(\"no\") }\n", 1), helper+" never stops in its .* loop: sat"),
            ))

    def test_native_operations_match_a_model_of_the_whole_heap(self):
        data = operations(2026, 6000)
        self.assertEqual(self.run_native(DRIVER, data), list(answers(data)))

    def test_accessors_agree_on_the_order_and_place_of_every_byte(self):
        one = b"fn byte_at(self:G,p:usize)->u8 = u8(heap_get(self.h,p>>3)>>((p&7)<<3)&255)\n"
        put = b"fn put_byte(self:G,p:usize,v:u8)->Unit = {\n"
        four = b"if shift<=32 { return lo&4294967295 }"
        self.reject(ts_bytes.check_accessors, (
            (one, one.replace(b"&255", b"&127"), "byte_at case 1 only reads its bytes, from low to high: sat"),
            (one, one.replace(b"&255", b"&511"), "byte_at case 1 .* within bounds: sat"),
            (one, one.replace(b"(p&7)<<3", b"(p&7)<<4"), "byte_at case 1 .* within bounds: sat"),
            (put, put+b"  if widen(v)==200 { trap(\"no\") }\n", "put_byte never stops inside the heap: sat"),
            (b"&~(255<<shift)|widen(v)<<shift)", b"|widen(v)<<shift)", "put_byte case 1 changes just the byte at its address: sat"),
            (put, put+b"  heap_set(self.h,(p>>3)+1,0)\n", "put_byte case 1 .* within bounds: sat"),
            (b"heap_get(self.h,i)>>shift|heap_get(self.h,i+1)<<(64-shift)",
             b"heap_get(self.h,i)<<shift|heap_get(self.h,i+1)>>(64-shift)", "eight_at case 2 only reads .* high: sat"),
            # An unaligned read is the only one that needs the next word.
            (b"  if shift==0 { return heap_get(self.h,i) }\n", b"", "eight_at case 1 .* within bounds: sat"),
            (four, four.replace(b"<=32", b"==0"), "four_at case 2 .* within bounds: sat"),
            (four, four.replace(b"<=32", b"<=40"), "four_at case 1 only reads .* high: sat"),
        ))

    def test_a_read_leaves_the_heap_alone(self):
        # Every later proof treats these three as plain reads.
        one = b"= u8(heap_get(self.h,p>>3)>>((p&7)<<3)&255)\n"
        self.reject(ts_bytes.check_accessors, (
            (one, b"= {\n  let v=u8(heap_get(self.h,p>>3)>>((p&7)<<3)&255)\n  heap_set(self.h,p>>3,0)\n  v\n}\n",
             "byte_at case 1 only reads its bytes, from low to high: sat"),
            (b"  if shift==0 { return heap_get(self.h,i) }\n",
             b"  let x=heap_get(self.h,i)\n  heap_set(self.h,i,0)\n  if shift==0 { return x }\n",
             "eight_at case 1 only reads its bytes, from low to high: sat"),
            (b"  let lo=heap_get(self.h,i)>>shift\n",
             b"  let lo=heap_get(self.h,i)>>shift\n  heap_set(self.h,i,0)\n",
             "four_at case 1 only reads its bytes, from low to high: sat"),
        ))

    def test_arithmetic_on_a_byte_stops_past_255(self):
        put = b"fn put_byte(self:G,p:usize,v:u8)->Unit = {\n"
        self.reject(ts_bytes.check_accessors, ((put, put+b"  let more=v+1\n", "review Slop word expression"),))
        self.reject(ts_bytes.check_fills, (
            (b"    for i in 0..n { put_byte(to+(n-1-i),byte_at(from+(n-1-i))) }",
             b"    for i in 0..n { put_byte(to+(n-1-i),byte_at(from+(n-1-i))+1-1) }",
             "copy_bytes fills the next part in its backward loop within bounds: sat"),
        ))

    def test_copies_fill_their_range_once_in_a_safe_direction(self):
        start = b"    let gap=(8-(to&7))&7\n    let head=if gap<n then gap else n\n    for i in 0..head { put_byte(to+i,byte_at"
        whole = b"    for i in 0..whole { heap_set(self.h,at+i,eight_at(from+head+(i<<3))) }\n"
        last = b"    for i in head+(whole<<3)..n { put_byte(to+i,byte_at(from+i)) }\n"
        back = b"put_byte(to+(n-1-i),byte_at(from+(n-1-i)))"
        self.reject(ts_bytes.check_fills, (
            (b"if to<=from || to>=from+n {", b"if to<=from || to>from {", "copy_bytes fills .* byte loop: sat"),
            (back, b"put_byte(to+i,byte_at(from+i))", "copy_bytes fills the next part in its backward loop: sat"),
            (back, b"put_byte(to+(n-i),byte_at(from+(n-i)))", "copy_bytes fills .* backward loop within bounds: sat"),
            (start, b"    if n>0 { put_byte(to,0) }\n"+start, "copy_bytes enters its byte loop with the bytes so far: sat"),
            (whole, whole.replace(b"0..whole", b"whole..0"), "copy_bytes enters its word loop with the bytes so far: sat"),
            (whole, whole.replace(b"head+(i<<3)", b"head"), "copy_bytes fills the next part in its word loop: sat"),
            (whole, whole.replace(b"at+i", b"at+i+1"), "copy_bytes fills .* word loop within bounds: sat"),
            (whole, whole.replace(b"(i<<3)", b"(i<<3)+8"), "copy_bytes fills .* word loop within bounds: sat"),
            (last, last.replace(b"from+i", b"from+i+1"), "copy_bytes fills .* byte loop within bounds: sat"),
            (last, last+b"    if n>0 { put_byte(to,0) }\n", "copy_bytes case 1 fills exactly its range: sat"),
            (start, b"    if n>4096 { trap(\"long\") }\n"+start, "copy_bytes never stops for a range inside the heap: sat"),
        ))

    def test_text_and_clears_stay_inside_their_range(self):
        clear = b"  for i in head+(whole<<3)..n { put_byte(at+i,0) }\n"
        write = b"  for i in head+(whole<<3)..n { put_byte(to+i,t[i]) }\n"
        self.reject(ts_bytes.check_fills, (
            (b"widen(t[i+5])<<40|widen(t[i+6])<<48", b"widen(t[i+6])<<40|widen(t[i+5])<<48",
             "text_to fills the next part in its word loop: sat"),
            (write, write.replace(b"t[i]", b"0"), "text_to fills the next part in its byte loop: sat"),
            (write, write+b"  if n>0 { put_byte(to,0) }\n", "text_to case 1 fills exactly its range: sat"),
            (clear, clear.replace(b"i,0", b"i,1"), "clear_byte_range fills the next part in its byte loop: sat"),
            (b"((at+head)>>3)+i,0)", b"((at+head)>>3)+i,1)", "review Slop runtime"),
            (b"((at+head)>>3)+i,0)", b"((at+head)>>3)+i,eight_at(at))", "clear_byte_range fills .* word loop: sat"),
            (b"widen(t[i+7])<<56", b"widen(t[i+7])<<48", "text_to packs eight bytes from low to high: sat"),
            (write, write.replace(b"t[i]", b"t[i+1]"), "text_to fills the next part in its byte loop within bounds: sat"),
            (clear, clear.replace(b"..n", b"..n+1"), "clear_byte_range fills .* byte loop within bounds: sat"),
            (clear, clear+b"  if n>0 && at>1024 { put_byte(at-1,0) }\n", "clear_byte_range case 1 fills exactly its range: sat"),
        ))

    def test_a_buffer_gets_every_byte_of_a_slice_once(self):
        last = b"  for i in n>>3<<3..n { buf_push(b,byte_at(s.at+i)) }\n"
        self.reject(ts_bytes.check_fills, (
            (b"buf_push(b,u8(x>>48&255))", b"buf_push(b,u8(x>>40&255))", "push_slice fills the next part in its word loop: sat"),
            (last, last.replace(b"n>>3<<3", b"n>>3"), "push_slice fills the next part in its byte loop: sat"),
            (last, b"  if n>0 { buf_push(b,0) }\n"+last, "push_slice enters its byte loop with the bytes so far: sat"),
            (last, last+b"  if n>0 { buf_push(b,0) }\n", "push_slice appends exactly the slice: sat"),
            (last, last+b"  if n>0 { put_byte(s.at,0) }\n", "push_slice appends exactly the slice: sat"),
            (last, last.replace(b" }", b"\n    put_byte(s.at+i,0) }"), "push_slice fills the next part in its byte loop: sat"),
            (last, last+b"  if n>4096 { trap(\"long\") }\n", "push_slice never stops for a range inside the heap: sat"),
        ))

    def test_a_loop_that_stops_early_is_not_a_finished_copy(self):
        line = b"for i in 0..whole { heap_set(self.h,at+i,eight_at(from+head+(i<<3))) }"
        turn = b"heap_set(self.h,at+i,eight_at(from+head+(i<<3)))"
        self.reject(ts_bytes.check_fills, (
            (line, b"for i in 0..whole {\n"+turn+b"\nreturn ()\n}", "review Slop runtime, loop"),
            (line, b"for i in 0..whole {\nif i==9 { break }\n"+turn+b"\n}", "review Slop runtime, loop"),
            (line, b"for i in 0..whole {\nfor k in 0..1 { "+turn+b" }\n}", "review Slop runtime, loop"),
            (line, b"for i in 0..whole {\nif i==9 { trap(\"nine\") }\n"+turn+b"\n}", "copy_bytes never stops in its word loop: sat"),
            (line, b"for i in 0..whole {\nlet no=if i==9 then outside() else 0\n"+turn+b"\n}",
             "copy_bytes never stops in its word loop: sat"),
            (line, b"for i in 0..whole {\nif i==9 { heap_set(self.h,at+i,0) } else { "+turn+b" }\n}",
             "copy_bytes fills the next part in its word loop: sat"),
            (line, b"for i in 0..whole {\nlet spare=alloc(1)\n"+turn+b"\n}", "unexpected allocation"),
        ))

    def test_a_loop_in_a_helper_cannot_hide_inside_another_loop(self):
        # The inner loop clears the same byte eight times. If both indices had
        # one name, the proof would only look at its first turn.
        clear, last = (self.source.index(line) for line in (b"  let gap=(8-(at&7))&7\n", b"fn make_bytes("))
        source = self.source[:clear] + b"""  let rest=if n>=8 then n-8 else n
  for i in 0..rest { put_byte(at+i,0) }
  for k in 0..(if n>=8 then 1 else 0) { let z=array_in(Slice(at+rest,8,0-isize(n)),8) }
}
""" + self.source[last:]
        header = b"fn array_in(s:Slice,n:isize)->usize !{} = {\n"
        runtime = self.edit(header, b"""fn array_in(self:G,s:Slice,n:isize)->usize = {
  if s.cap<0 {
    for j in 0..8 { put_byte(s.at,0) }
    return 0
  }
""", source=source)
        with self.assertRaisesRegex(ValueError, "review Slop runtime, loop in clear_byte_range"):
            ts_bytes.check_fills(Only("clear_byte_range"), runtime)

    def test_no_helper_relies_on_a_result_before_its_proof(self):
        # A copy that calls itself never finishes.
        copy = b"  if to<=from || to>=from+n {\n"
        clear = b"fn clear_byte_range(self:G,at n:usize)->Unit = {\n"
        text = b"fn text_to(self:G,to:usize,t:Bytes,n:usize)->Unit = {\n"
        self.reject(ts_bytes.check_fills, (
            (copy, b"  if n==7 { copy_bytes(to,from,n) } else"+copy, "copy_bytes calls copy_bytes before its proof"),
            (copy, b"  if n==0 { clear_byte_range(to,n) } else"+copy, "copy_bytes calls clear_byte_range before its proof"),
            (clear, clear+b"  if n==7 { clear_byte_range(at,n) }\n",
             "clear_byte_range calls clear_byte_range before its proof"),
            (text, text+b"  if n==7 { text_to(to,t,n) }\n", "text_to calls text_to before its proof"),
        ))

    def test_new_slices_have_the_requested_shape_and_are_never_nil(self):
        fit = b"let ok=if n>=0 && n<=c then 0 else outside()\n  Slice(if c==0 then 1 else alloc((usize(c)+7)>>3)<<3,n,c)"
        right, words = "make_bytes case 1 gives the right result", b"alloc((usize(c)+7)>>3)<<3"
        self.reject(ts_bytes.check_slices, (
            (fit, fit.replace(b"n>=0 && n<=c", b"n<=c"), right+".*: sat"),
            (fit, fit.replace(b"n>=0 && n<=c", b"n>=0"), right+".*: sat"),
            (fit, fit.replace(b"n>=0 && n<=c", b"n>=0 && n<c"), "make_bytes stops only when it has to: sat"),
            (fit, fit.replace(b",n,c)", b",c,c)"), right+": sat"),
            (fit, fit.replace(b",n,c)", b",n,n)"), right+": sat"),
            (fit, fit.replace(b"+7", b""), right+": sat"),
            (fit, fit.replace(b"then 1 else", b"then 0 else"), right+": sat"),
            # This one hands out the last word of the previous block as well.
            (fit, fit.replace(b"\n  Slice(if c==0 then 1 else "+words, b"\n  let p=if c==0 then 1 else "+words +
                              b"\n  let at=if c==8 && p>1024 then p-8 else p\n  clear_byte_range(at,usize(c))\n  Slice(at"),
             "make_bytes case 1 gives the right result: sat"),
            (fit, fit.replace(b"\n  Slice(if c==0 then 1 else "+words, b"\n  let p=if c==0 then 1 else "+words +
                              b"\n  if c>0 { put_byte(p,1) }\n  Slice(p"), "make_bytes case 1 leaves the right bytes: sat"),
            (b" = make_bytes(n,n)\n", b" = {\n  let s=make_bytes(n,n)\n  if n>0 { put_byte(s.at,1) }\n  s\n}\n",
             "make_byte_list case 1 leaves the right bytes: sat"),
            (b" = make_bytes(n,n)\n", b" = {\n  let s=make_bytes(n,n)\n  Slice(s.at,0,n)\n}\n",
             "make_byte_list case 1 gives the right result: sat"),
            # Slop rounds -1/2 to zero, so this lets a negative length through.
            (fit, fit.replace(b"n>=0", b"n/2>=0"), right+" within bounds: sat"),
        ))

    def test_growing_keeps_old_bytes_in_a_block_of_its_own(self):
        stay = b"  if len<=s.cap { return Slice(s.at,len,s.cap) }\n  let twice=s.cap*2\n"
        block, copy = b"  let p=alloc(usize(cap)>>3)<<3\n", b"  copy_bytes(p,s.at,usize(s.len))\n"
        right, contents = "grown_bytes case 2 gives the right result: sat", "grown_bytes case 2 leaves the right bytes: sat"
        self.reject(ts_bytes.check_slices, (
            (stay, stay.replace(b"len<=", b"len<"), "grown_bytes stops only when it has to: sat"),
            (stay, stay.replace(b"len,s.cap)", b"len,len)"), "grown_bytes case 1 gives the right result: sat"),
            (stay, stay.replace(b"s.cap*2", b"s.cap+8"), right),
            (b"let least=if twice<len then len else twice\n  let cap=if least<16", b"let least=twice\n  let cap=if least<16", right),
            (b"else least+7 & ~7\n", b"else least\n", right),
            (copy+b"  Slice(p,len,cap)", copy+b"  Slice(p,s.len,cap)", right),
            # The block just before this slice can belong to another one.
            (block, b"  let p=if cap==16 && s.at>=1040 then s.at-16 else alloc(usize(cap)>>3)<<3\n", right),
            (copy, b"", contents),
            (copy, copy.replace(b"s.len", b"s.cap"), contents),
        ))

    def test_appends_put_the_new_bytes_after_the_old_ones(self):
        clear = b"  if d.at==s.at { clear_byte_range(d.at+usize(s.len),usize(n)) }\n"
        sign = b"  if n<0 { trap(\"makeslice: len out of range\") }\n  if n==0 { return s }\n  let d=grown_bytes(s,n)\n"
        copy, one = b"  copy_bytes(d.at+usize(s.len),t.at,usize(t.len))\n", b"  put_byte(d.at+usize(s.len),x)\n"
        write = b"  text_to(d.at+usize(s.len),t,t.len)\n"
        self.reject(ts_bytes.check_slices, (
            # An append in place can land on bytes that a longer slice left behind.
            (clear, clear.replace(b"==", b"!="), "append_zero_bytes case 2 leaves the right bytes: sat"),
            (clear, clear.replace(b"d.at+usize(s.len)", b"d.at"), "append_zero_bytes case 2 leaves the right bytes: sat"),
            (sign, sign.replace(b"trap(\"makeslice: len out of range\")",
                                b"\n    if s.len+n<0 { trap(\"short\") }\n    return grown_bytes(s,n)\n "),
             "append_zero_bytes case 1 gives the right result: sat"),
            (one, one.replace(b"+usize(s.len)", b""), "append_byte case 1 leaves the right bytes: sat"),
            (one+b"  d\n", one+b"  s\n", "append_byte case 1 gives the right result: sat"),
            (copy, copy.replace(b"t.at", b"d.at"), "append_bytes case 2 leaves the right bytes: sat"),
            (copy, copy.replace(b",t.at", b"+1,t.at"), "append_bytes case 2 .* within bounds: sat"),
            (copy, copy.replace(b"t.at", b"t.at+1"), "append_bytes case 2 .* within bounds: sat"),
            (copy+b"  d\n", copy+b"  s\n", "append_bytes case 2 gives the right result: sat"),
            (clear+b"  d\n", clear+b"  Slice(d.at,s.len,d.cap)\n", "append_zero_bytes case 2 gives the right result: sat"),
            (clear, clear.replace(b"usize(s.len),usize", b"usize(s.len)+1,usize"), "append_zero_bytes case 2 .* within bounds: sat"),
            (copy, copy+b"  heap_set(self.h,60,0)\n", "append_bytes case 2 .* within bounds: sat"),
            (write, write.replace(b"t.len)", b"t.len-1)"), "append_text case 2 leaves the right bytes: sat"),
            (write, write.replace(b",t,", b"+1,t,"), "append_text case 2 .* within bounds: sat"),
            (write+b"  d\n", write+b"  Slice(d.at,d.len,d.cap+1)\n", "append_text case 2 gives the right result: sat"),
            (b"fn append_text(self:G,s:Slice,t:Bytes)->Slice = {\n",
             b"fn append_text(self:G,s:Slice,t:Bytes)->Slice = {\n  if t.len>4096 { trap(\"long\") }\n",
             "append_text stops only when it has to: sat"),
        ))

    def test_text_becomes_a_new_slice(self):
        whole = b"fn bytes_from_text(self:G,s:Bytes)->Slice = append_text(Slice(1,0,0),s)\n"
        self.reject(ts_bytes.check_slices, (
            (whole, whole.replace(b"Slice(1,0,0)", b"Slice(0,0,0)"), "bytes_from_text case 1 gives the right result: sat"),
            (whole, b"fn bytes_from_text(self:G,s:Bytes)->Slice = {\n  let d=append_text(Slice(1,0,0),s)\n"
                    b"  if s.len>0 { put_byte(d.at,1) }\n  d\n}\n", "bytes_from_text case 2 leaves the right bytes: sat"),
            # Go promises a copy, never space that another slice still uses.
            (whole, b"fn bytes_from_text(self:G,s:Bytes)->Slice = {\n  let d=append_text(Slice(1,0,0),s)\n"
                    b"  let at=if s.len==16 && d.at>=1040 then d.at-16 else d.at\n"
                    b"  text_to(at,s,s.len)\n  Slice(at,d.len,d.cap)\n}\n", "bytes_from_text case 2 gives the right result: sat"),
        ))

    def test_copying_between_slices_reports_what_it_copied(self):
        copy, text = b"  copy_bytes(to.at,from.at,usize(n))\n  n\n", b"  text_to(to.at,t,n)\n  isize(n)\n"
        clear = b"fn clear_bytes(self:G,s:Slice)->Unit = clear_byte_range(s.at,usize(s.len))"
        least = b"  let n=if usize(to.len)<t.len then usize(to.len) else t.len\n"
        self.reject(ts_bytes.check_slices, (
            (copy, copy.replace(b"  n\n", b"  from.len\n"), "copy_byte_slice case 1 gives the right result: sat"),
            (copy, copy.replace(b"to.at,from.at", b"from.at,to.at"), "copy_byte_slice case 1 leaves the right bytes: sat"),
            (copy, b"  let spare=alloc(1)\n"+copy, "copy_byte_slice stops only when it has to: sat"),
            (copy, b"  let spare=usize(to.len-from.len)\n"+copy, "copy_byte_slice case 1 .* within bounds: sat"),
            (least, b"  let n=usize(to.len)\n", "copy_text case 1 .* within bounds: sat"),
            (text, text.replace(b"isize(n)", b"isize(t.len)"), "copy_text case 1 gives the right result: sat"),
            (text, text.replace(b"to.at,t,n", b"to.at,t,0"), "copy_text case 1 leaves the right bytes: sat"),
            (clear, clear.replace(b"s.len", b"s.cap"), "clear_bytes case 1 leaves the right bytes: sat"),
        ))

    def test_arrays_and_word_pointers_check_what_they_are_given(self):
        copy, pointer = b"  copy_bytes(to*8,from,usize(n))\n  to\n", b"  if p&7!=0 { trap(\"unsafe pointer into the middle of a word\") }\n"
        self.reject(ts_bytes.check_slices, (
            (b"if !has_prefix(n,s.len) {", b"if !has_prefix(n,s.cap) {", "array_of_bytes case 1 gives the right result: sat"),
            (b"alloc((usize(n)+7)/8)", b"alloc(usize(n)/8)", "array_of_bytes case 1 .* within bounds: sat"),
            (copy, copy.replace(b"  to\n", b"  from>>3\n"), "array_of_bytes case 1 gives the right result: sat"),
            (copy, copy.replace(b"usize(n)", b"usize(n)/2"), "array_of_bytes case 1 leaves the right bytes: sat"),
            (pointer, b"", "word_pointer case 1 gives the right result: sat"),
            (pointer, pointer.replace(b"&7", b"&15"), "word_pointer stops only when it has to: sat"),
            # The high bits fall off, so the program goes on with an address inside a word.
            (pointer, pointer.replace(b"p&7", b"(p&7)<<62"), "word_pointer stays within bounds until it stops: sat"),
        ))

    def test_a_swap_keeps_both_bytes(self):
        swap = b"    put_byte(at+j,x)\n"
        self.reject(ts_bytes.check_slices, (
            (swap, b"", "swap_items case 1 leaves the right bytes: sat"),
            (swap, b"    put_byte(at+j,byte_at(at+i))\n", "swap_items case 1 leaves the right bytes: sat"),
        ))

    def test_failed_checks_have_to_stop(self):
        self.reject(ts_bytes.check_slices, (
            (b"fn outside()->usize !{} = {\n  assert(false,\"index out of range\")\n", b"fn outside()->usize !{} = {\n",
             "review Slop runtime"),
        ))

    def test_the_order_of_the_slice_fields_is_part_of_the_proof(self):
        with self.assertRaisesRegex(ValueError, "review Slop runtime"):
            ts_bytes.check_bytes(Checks(), self.edit(b"{at:usize,len:isize,cap:isize}", b"{at:usize,cap:isize,len:isize}"))

    def test_a_different_but_correct_copy_still_passes(self):
        words = b"    for i in 0..whole { heap_set(self.h,at+i,eight_at(from+head+(i<<3))) }\n"
        for before, after in (
            (b"    let whole=(n-head)>>3\n    let at=(to+head)>>3\n"+words,
             b"    let whole=(n-head)>>4\n    let at=(to+head)>>3\n"+words),
            (b"for i in 0..head { put_byte(to+i,byte_at(from+i)) }",
             b"for i in 0..head {\n      let v=byte_at(from+i)\n      put_byte(i+to,v)\n    }"),
            (words, b"    for i in 0..whole {\n      let x=eight_at(from+head+(i<<3))\n"
                    b"      if i==0 { heap_set(self.h,at,x) } else { heap_set(self.h,at+i,x) }\n    }\n"),
        ):
            with self.subTest(change=after):
                ts_bytes.check_fills(Checks(), self.edit(before, after))


if __name__ == "__main__":
    unittest.main()
