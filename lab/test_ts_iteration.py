"""Map iteration before and after one or more cleanups."""

import unittest

from lab import ts_growth as growth, ts_iteration as iteration
from lab.test_prove_ts_maps import RuntimeChecks


CURSORS = b"""
fn compact(self:G,m turn:usize)->Unit = {
  for i in heap_get(self.h,m+1)..16 {
    let p=map_slot(m,turn*100+i+1)
    heap_set(self.h,p,turn+1)
  }
  for i in 0..16 {
    if (i+turn)%5!=0 {
      let k=heap_get(self.h,map_entry(m,i+1))
      map_drop(m,map_find(m,k))
    }
  }
}
fn cursors(self:G)->usize = {
  heap_set(self.h,1,256)
  heap_set(self.h,38,heap_len(self.h))
  let m=new_map(1,1)
  let other=new_map(1,1)
  if map_era(0)!=0 || map_first(0)!=0 || map_size(0)!=0 { return 1 }
  if map_moved(0,0,7)!=7 || map_first(m)!=0 { return 2 }
  for i in 0..12 {
    compact(m,i)
    print_num(usize(map_size(m)))
    print_num(map_first(m))
    for e in 0..20 { print_num(map_next(m,e)) }
    map_room(m)
    let log=map_era(m)
    if log==0 || heap_get(self.h,m+3)!=16 { return 3 }
    heap_set(self.h,129+i,log)
    // Allocate another history in the gaps. Follow links, not offsets.
    compact(other,i)
    map_room(other)
    for j in 0..i+2 {
      let since=heap_get(self.h,128+j)
      for e in 0..20 { print_num(map_moved(log,since,e)) }
    }
  }
  // More records than the compiler's default recursion limit.
  let saved=map_era(m)
  for i in 0..1600 {
    compact(m,12+i)
    map_room(m)
  }
  if map_moved(map_era(m),saved,16)!=0 { return 4 }
  0
}
fn main()->usize = cursors(G(word_heap(131072),word_map()))
"""


def cursor_answers():
    history = []
    for turn in range(12):
        live = [i+1 for i in range(16) if (i+turn) % 5 == 0]
        yield len(live)
        yield live[0]
        for e in range(20):
            yield next((k for k in live if k > e), 0)
        history.append(live)
        for since in range(len(history)+1):
            for e in range(20):
                for kept in history[since:]:
                    e = sum(k <= e for k in kept)
                yield e


class IterationChecks(RuntimeChecks, unittest.TestCase):
    def test_positions_across_interleaved_histories(self):
        self.assertEqual(self.run_native(CURSORS), list(cursor_answers()))

    def test_first_entry_size_and_history_follow_the_map_header(self):
        self.reject(iteration.check_accessors, (
            (b"else map_next(m,0)", b"else map_next(m,1)", "review Slop runtime"),
            (b"else isize(heap_get(self.h,m))", b"else isize(heap_get(self.h,m+1))", "review Slop runtime"),
            (b"else heap_get(self.h,m+7)", b"else heap_get(self.h,m+6)", "review Slop runtime"),
        ))
        self.reject(iteration.check_next, (
            (b"for i in e..n", b"for i in e+1..n", "scans the suffix.*sat"),
            (b"if !map_dead(m,i) { return i+1 }", b"if !map_dead(m,i) { return i }", "advances the cursor.*sat"),
            (b"if !map_dead(m,i) { return i+1 }", b"if !map_dead(m,i+1) { return i+1 }", "review Slop runtime"),
        ))

    def test_each_record_links_to_its_successor(self):
        self.reject(growth.check_history, (
            (b"if prev==0 {\n    heap_set(self.h,log,log)", b"if prev==1 {\n    heap_set(self.h,log,log)",
             "first cleanup.*sat"),
            (b"heap_set(self.h,log,log)", b"heap_set(self.h,log,prev)", "links to itself.*sat"),
            (b"heap_set(self.h,log,heap_get(self.h,prev))", b"heap_set(self.h,log,heap_get(self.h,prev+1))",
             "links the previous.*sat"),
            (b"heap_set(self.h,prev,log)", b"heap_set(self.h,prev,prev)", "links the previous.*sat"),
            (b"heap_set(self.h,log+1,used)", b"heap_set(self.h,log+2,used)", "review Slop runtime"),
        ))

    def test_replay_stops_at_the_latest_record_and_clamps_the_prefix(self):
        self.reject(iteration.check_moved, (
            (b"if since==0 then log else since", b"if since==0 then since else log", "oldest.*sat"),
            (b"for i in 0..log-since", b"for i in 0..log-since-1", "oldest.*sat"),
            (b"at=heap_get(self.h,at)\n    let used", b"at=heap_get(self.h,log)\n    let used", "review Slop runtime"),
            (b"if at==log { break }", b"if at!=log { break }", "newest record.*sat"),
            (b"if pos<used then pos else used", b"if pos<used then used else pos", "clamped prefix.*sat"),
            (b"at+2+(if pos", b"at+3+(if pos", "clamped prefix.*sat"),
        ))
