"""Lookup proofs, rejected source mutations and a collision-heavy native trace."""

import random
import unittest
from unittest.mock import patch

from lab import prove_ts_maps as proof, ts_lookup as lookup, ts_probes as probes
from lab.test_prove_ts_maps import RuntimeChecks
from lab.ts_heap import Checks


DRIVER = b"""
// Four maps see the same operations. The first has two-word values, the second
// has two-word keys, the third has zero-word values and the last has three-word
// keys. The keys [0,k] and [3,0,k] have the hash mixed(k), as k itself does.
fn exercise(self:G)->usize = {
  heap_set(self.h,1,256)
  heap_set(self.h,38,heap_len(self.h))
  let scalar=new_map(1,2)
  let pair=new_map(2,1)
  let present=new_map(1,0)
  let triple=new_map(3,1)
  let empty=new_map(0,0)
  let mut found=0
  for i in 0..100000 {
    if mixed(i)&255==255 {
      heap_set(self.h,130+found,i)
      found=found+1
      if found==84 { break }
    }
  }
  if found!=84 { return 1 }
  if map_find(0,0)!=0 || map_find_wide(0,128)!=0 { return 2 }
  let none=map_slot_wide(empty,128)
  heap_set(self.h,128,0)
  heap_set(self.h,220,3)
  if none==0 || map_find_wide(empty,128)!=none { return 3 }
  map_drop(empty,none)
  if map_find_wide(empty,128)!=0 { return 4 }
  let mut turn=0
  for block in 0..usize_max() {
    let text=stdin_chunk(4096)
    if text.len==0 { break }
    for i in 0..text.len {
      let op=widen(text[i])
      let k=heap_get(self.h,130+op%84)
      heap_set(self.h,129,k)
      heap_set(self.h,222,k)
      let a=map_find(scalar,k)
      let b=map_find_wide(pair,128)
      let d=map_find(present,k)
      let t=map_find_wide(triple,220)
      if (a==0)!=(b==0) || (a==0)!=(d==0) || (a==0)!=(t==0) { return 5 }
      let prior=if a==0 then 0 else heap_get(self.h,a)
      if b!=0 && (heap_get(self.h,b)!=prior || heap_get(self.h,a+1)!=prior+17 || heap_get(self.h,t)!=prior) { return 6 }
      print_num(prior)
      turn=turn+1
      if op<84 {
        let x=map_slot(scalar,k)
        let y=map_slot_wide(pair,128)
        let z=map_slot(present,k)
        let w=map_slot_wide(triple,220)
        if x==0 || y==0 || z==0 || w==0 { return 7 }
        if heap_get(self.h,x)!=prior || heap_get(self.h,y)!=prior { return 8 }
        if prior==0 && heap_get(self.h,x+1)!=0 { return 9 }
        heap_set(self.h,x,turn)
        heap_set(self.h,x+1,turn+17)
        heap_set(self.h,y,turn)
        heap_set(self.h,w,turn)
      } else if op<168 {
        map_drop(scalar,a)
        map_drop(pair,b)
        map_drop(present,d)
        map_drop(triple,t)
      } else if op==252 {
        map_empty(scalar)
        map_empty(pair)
        map_empty(present)
        map_empty(triple)
      }
      let live=heap_get(self.h,scalar)
      if heap_get(self.h,pair)!=live || heap_get(self.h,present)!=live || heap_get(self.h,triple)!=live { return 10 }
      print_num(live)
    }
  }
  0
}
fn main()->usize = exercise(G(word_heap(1048576),word_map()))
"""


def operations(seed, count):
    """0..83 insert, 84..167 delete, 168..251 find, 252 clear."""
    keys = list(range(84))
    delete = [i+84 for i in keys]
    read = [i+168 for i in keys]
    # Exhaust small maps, cross the bitmap word boundary, delete a
    # cluster's first slot, then reinsert keys with tombstones present.
    yield from keys + read + delete[::2] + read + keys[::-1] + read
    # Keep the large capacity and exercise the sparse clearing path.
    yield from [252, 0, 1, 2, 84, 168, 169, 252] + read
    # Exercise repeated compaction with few surviving keys.
    yield from keys + delete[1:] + keys + delete[::3] + read
    rng = random.Random(seed)
    for _ in range(count):
        yield rng.randrange(253)
    yield from read


def answers(ops):
    items = {}
    for turn, op in enumerate(ops, 1):
        key = op % 84
        yield items.get(key, 0)
        if op < 84:
            items[key] = turn
        elif op < 168:
            items.pop(key, None)
        elif op == 252:
            items.clear()
        yield len(items)


class LookupChecks(RuntimeChecks, unittest.TestCase):
    def test_map_trace_matches_a_dictionary(self):
        ops = bytes(operations(312, 12000))
        self.assertEqual(self.run_native(DRIVER, ops), list(answers(ops)))

    def test_equal_words_require_all_positions_including_the_last(self):
        self.reject(lookup.check_same, (
            (b"if heap_get(self.h,a+i)!=heap_get(self.h,b+i)",
             b"if heap_get(self.h,a+i)==heap_get(self.h,b+i)", "differing word.*sat"),
            (b"heap_get(self.h,b+i) { return false }", b"heap_get(self.h,b+i+1) { return false }", "review Slop"),
            (b"heap_get(self.h,b+i) { return false }", b"heap_get(self.h,b+(i+1)) { return false }",
             "corresponding.*sat"),
        ))

    def test_first_deleted_and_missing_keys(self):
        self.reject(lambda c, r: lookup.check_find(c, r, wide=False), (
            (b"heap_get(self.h,p)==k && !map_dead(m,i)",
             b"heap_get(self.h,p)!=k && !map_dead(m,i)", "compares the key.*sat"),
            (b"heap_get(self.h,p)==k && !map_dead(m,e-1)",
             b"heap_get(self.h,p)==k && map_dead(m,e-1)", "review Slop"),
            (b"let step=1+value_size(m)", b"let step=2+value_size(m)", "stride.*sat"),
            (b"let mut slot=mixed(k)&mask", b"let mut slot=mixed(k)&(mask-1)", "insertion hash.*sat"),
            (b"{ return p+1 }\n      p=p+step\n", b"{ return p+1 }\n      p=p+step+1\n", "advances.*sat"),
        ))
        self.reject(lambda c, r: lookup.check_find(c, r, wide=True), (
            (b"let mut slot=hash_words(k,size)&mask", b"let mut slot=hash_words(k,size-1)&mask",
             "review Slop word"),
            (b"same_words(p,k,size) && !map_dead(m,i)", b"same_words(p,k,size) && !map_dead(m,i+1)",
             "deletion bit.*sat"),
            (b"if same_words(p,k,size) && !map_dead(m,e-1) { return p+size }",
             b"if same_words(p,k,size) && !map_dead(m,e-1) { return p+1 }", "value address.*sat"),
            (b"slot=slot+1&mask\n  }\n  0\n}\nfn map_slot_wide",
             b"slot=slot+2&mask\n  }\n  0\n}\nfn map_slot_wide", "insertion sequence.*sat"),
        ))

    def test_pair_lookup_compares_both_words_of_the_same_entry(self):
        both = b"heap_get(self.h,p)==a && heap_get(self.h,p+1)==b && "
        self.reject(lookup.check_find_pair, (
            (b"let b=heap_get(self.h,k+1)", b"let b=heap_get(self.h,k+2)", "both words of the key.*sat"),
            (b"let step=2+value_size(m)", b"let step=1+value_size(m)", "stride.*sat"),
            (both+b"!map_dead(m,i)", b"heap_get(self.h,p)==a && heap_get(self.h,p+1)!=b && !map_dead(m,i)",
             "compares both words.*sat"),
            (both+b"!map_dead(m,e-1)", b"heap_get(self.h,p)==a && heap_get(self.h,p)==b && !map_dead(m,e-1)", "review Slop"),
            (both+b"!map_dead(m,i) { return p+2 }", both+b"!map_dead(m,i) { return p+1 }", "value address.*sat"),
            (b"pair_hash(a,b)&mask", b"pair_hash(b,a)&mask", "review Slop"),
            (b"{ return p+2 }\n      p=p+step\n", b"{ return p+2 }\n      p=p+step+1\n", "advances.*sat"),
        ))
        self.reject(lambda c, r: lookup.check_find(c, r, wide=True), (
            (b"if size==2 { return map_find_pair(m,k) }", b"if size==3 { return map_find_pair(m,k) }", "review Slop"),
        ))
        self.reject(proof.check_hash_reads, (
            (b"pair_hash(heap_get(self.h,p),heap_get(self.h,p+1))", b"pair_hash(heap_get(self.h,p),heap_get(self.h,p+2))",
             "both words of a pair.*sat"),
            (b"*% 14181476777654086739 +% b", b"*% 14181476777654086739 +% a", "review Slop"),
        ))

    def test_insert_requires_the_matching_hash_and_fresh_value(self):
        self.reject(lookup.check_add, (
            (b"let n=heap_get(self.h,m+1)+1", b"let n=heap_get(self.h,m+1)+2", "both counts.*sat"),
            (b"map_enter(m,hash,n)", b"map_enter(m,hash,n-1)", "review Slop runtime"),
            (b"  map_room(m)\n", b"", "review Slop runtime"),
        ))
        self.reject(lambda c, r: lookup.check_slot(c, r, wide=False), (
            (b"map_add_entry(m,mixed(k))", b"map_add_entry(m,k)", "review Slop runtime"),
            (b"clear_frame(p+1,value_size(m))", b"clear_frame(p+1,value_size(m)-1)", "new value.*sat"),
        ))
        self.reject(lambda c, r: lookup.check_slot(c, r, wide=True), (
            (b"copy_words(p,k,size)", b"copy_words(p,k,size-1)", "review Slop runtime"),
            (b"clear_frame(p+size,value_size(m))", b"clear_frame(p+1,value_size(m))", "value address.*sat"),
        ))

    def test_deletion_marks_one_bit_without_breaking_the_probe_chain(self):
        self.reject(lookup.check_drop, (
            (b"p-key_size(m)-heap_get(self.h,m+2)", b"p-1-heap_get(self.h,m+2)", "word offset.*sat"),
            (b"heap_get(self.h,m+5)+i/64", b"heap_get(self.h,m+5)+i/32", "same word.*sat"),
            (b"heap_get(self.h,at)|1<<(i%64)", b"heap_get(self.h,at)|1<<(i%32)", "selected bit.*sat"),
            (b"heap_get(self.h,at)|1<<(i%64)", b"heap_get(self.h,at)&1<<(i%64)", "selected bit.*sat"),
            (b"heap_set(self.h,m,heap_get(self.h,m)-1)", b"heap_set(self.h,m,heap_get(self.h,m)-2)",
             "live count.*sat"),
        ))

    def test_probe_induction_depends_on_wrap_and_the_inverse(self):
        with patch.object(probes, "distance", lambda start, pos, n: pos-start):
            with self.assertRaisesRegex(ValueError, "every slot has a turn.*sat"):
                probes.check_circle(Checks())
        with patch.object(probes, "position", lambda start, turn, n: start+turn):
            with self.assertRaisesRegex(ValueError, "masked successor.*sat"):
                probes.check_circle(Checks())
