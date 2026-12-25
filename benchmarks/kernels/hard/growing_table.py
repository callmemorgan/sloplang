"""A table for hash_count that starts small and doubles, instead of one with a fixed size."""

from collections import Counter
from itertools import islice

from ..hash_count.cases import TOP, crowd, text

KERNEL = "hash_count"

TASK = """
Let the table grow, so that it never fills up. It starts with 8 slots. When a key that isn't in the table yet would leave more than three quarters of the slots in use, the table first doubles, and every stored key moves to its place in the larger table with its count. Exactly three quarters is still fine, so 6 different keys fit in 8 slots, and a seventh makes the table grow to 16. A key that is already in the table never makes it grow.

After the two numbers that it prints today, the program prints a space and the final number of slots, on the same line. For empty input that line is `0 0 8`. The `table full` error disappears, and there is no longer a limit on the number of different keys. The caller of the counting function still owns the memory for the table, but no longer chooses its size.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
use std.option.{Option}
=======
use std.vec.{copy}
>>>>>>>
<<<<<<<
type Full = {row:usize}

// Find a key or the empty slot where it belongs, unless the table is full.
fn probe(in slots:[Slot],key:u32)->Option[usize] !{} = {
  let start=usize(key *% 2654435769 >> 16)
  for step in 0..slots.len {
    let at=(start+step)&(slots.len-1)
    let slot=slots[at]
    if slot.count==0 || slot.key==key { return Some(at) }
  }
  None
}

// Count each key. The length of the table must be a power of two.
fn tally(in keys:[u32],mut slots:Vec[Slot])->Result[Summary,Full] = {
  for at in 0..slots.len { slots.set(at,Slot(0,0)) }
=======

// Find a key or the empty slot where it belongs. The table needs an empty slot and a length that is a power of two.
fn probe(in slots:[Slot],key:u32)->usize !{} = {
  let mut at=usize(key *% 2654435769 >> 16)&(slots.len-1)
  let mut step=0
  while slots[at].count>0 && slots[at].key!=key decreases slots.len-step {
    at=(at+1)&(slots.len-1)
    step=step+1
  }
  at
}

// Replace the table with empty slots.
fn reset(mut slots:Vec[Slot],size:usize)->Unit = {
  slots.clear()
  for i in 0..size { slots.push(Slot(0,0)) }
}

// Double the table and move each key to its new place.
fn grow(mut slots:Vec[Slot])->Unit = {
  let before=copy(slots)
  reset(mut slots,2*before.len)
  for i in 0..before.len {
    let slot=before[i]
    if slot.count>0 {
      let at=probe(slots,slot.key)
      slots.set(at,slot)
    }
  }
}

// Count each key. The table starts with 8 slots and doubles to keep at least a quarter free.
fn tally(in keys:[u32],mut slots:Vec[Slot])->Summary = {
  reset(mut slots,8)
>>>>>>>
<<<<<<<
    match probe(slots,key) {
      Some(at) => {
        let count=slots[at].count+1
        slots.set(at,Slot(key,count))
        if count==1 { distinct=distinct+1 }
        if count>most { most=count }
      },
      None => { return Err(Full(row)) }
    }
  }
  Ok(Summary(distinct,most))
}
=======
    let mut at=probe(slots,key)
    if slots[at].count==0 {
      distinct=distinct+1
      if 4*distinct>3*slots.len {
        grow(mut slots)
        at=probe(slots,key)
      }
    }
    let count=slots[at].count+1
    slots.set(at,Slot(key,count))
    if count>most { most=count }
  }
  Summary(distinct,most)
}
>>>>>>>
<<<<<<<
fn table()->Vec[Slot] = {
  let mut slots=Vec[Slot]()
  for i in 0..1024 { slots.push(Slot(0,0)) }
  move(slots)
}

fn main(in src:[u8])->usize = {
  let keys=numbers(src)
  let mut slots=table()
  match tally(keys,mut slots) {
    Ok(summary) => {
      write_num(summary.distinct)
      write_byte(32)
      print_num(summary.most)
      0
    },
    Err(full) => {
      print_bytes("table full at key ")
      print_num(full.row)
      1
    }
  }
}
=======
fn main(in src:[u8])->Unit = {
  let keys=numbers(src)
  let mut slots=Vec[Slot]()
  let summary=tally(keys,mut slots)
  write_num(summary.distinct)
  write_byte(32)
  write_num(summary.most)
  write_byte(32)
  print_num(slots.len)
}
>>>>>>>
''',
    "rs": r'''
<<<<<<<
struct Full {
    row: usize,
}

// Find a key or the empty slot where it belongs, unless the table is full.
fn probe(slots: &[Slot], key: u32) -> Option<usize> {
    let start = (key.wrapping_mul(2654435769) >> 16) as usize;
    for step in 0..slots.len() {
        let at = (start + step) & (slots.len() - 1);
        let slot = &slots[at];
        if slot.count == 0 || slot.key == key {
            return Some(at);
        }
    }
    None
}

// Count each key. The length of the table must be a power of two.
fn tally(keys: &[u32], slots: &mut [Slot]) -> Result<Summary, Full> {
    slots.fill(Slot { key: 0, count: 0 });
=======
// Find a key or the empty slot where it belongs. The table needs an empty slot and a length that is a power of two.
fn probe(slots: &[Slot], key: u32) -> usize {
    let mut at = (key.wrapping_mul(2654435769) >> 16) as usize & (slots.len() - 1);
    while slots[at].count > 0 && slots[at].key != key {
        at = (at + 1) & (slots.len() - 1);
    }
    at
}

// Double the table and move each key to its new place.
fn grow(slots: &mut Vec<Slot>) {
    let larger = vec![Slot { key: 0, count: 0 }; 2 * slots.len()];
    for slot in std::mem::replace(slots, larger) {
        if slot.count > 0 {
            let at = probe(slots, slot.key);
            slots[at] = slot;
        }
    }
}

// Count each key. The table starts with 8 slots and doubles to keep at least a quarter free.
fn tally(keys: &[u32], slots: &mut Vec<Slot>) -> Summary {
    slots.clear();
    slots.resize(8, Slot { key: 0, count: 0 });
>>>>>>>
<<<<<<<
    for (row, &key) in keys.iter().enumerate() {
        let at = probe(slots, key).ok_or(Full { row })?;
        let count = slots[at].count + 1;
        slots[at] = Slot { key, count };
        if count == 1 {
            distinct += 1;
        }
        most = most.max(count);
    }
    Ok(Summary { distinct, most })
}
=======
    for &key in keys {
        let mut at = probe(slots, key);
        if slots[at].count == 0 {
            distinct += 1;
            if 4 * distinct > 3 * slots.len() {
                grow(slots);
                at = probe(slots, key);
            }
        }
        let count = slots[at].count + 1;
        slots[at] = Slot { key, count };
        most = most.max(count);
    }
    Summary { distinct, most }
}
>>>>>>>
<<<<<<<
    let mut slots = vec![Slot { key: 0, count: 0 }; 1024];
    match tally(&numbers(&text), &mut slots) {
        Ok(summary) => println!("{} {}", summary.distinct, summary.most),
        Err(full) => {
            println!("table full at key {}", full.row);
            std::process::exit(1);
        }
    }
}
=======
    let mut slots = Vec::new();
    let summary = tally(&numbers(&text), &mut slots);
    println!("{} {} {}", summary.distinct, summary.most, slots.len());
}
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
#include <expected>
#include <optional>
#include <span>
=======
#include <span>
#include <utility>
#include <vector>
>>>>>>>
<<<<<<<
struct Full {
    std::size_t row;
};

// Find a key or the empty slot where it belongs, unless the table is full.
static std::optional<std::size_t> probe(std::span<const Slot> slots, std::uint32_t key) {
    auto start = static_cast<std::uint32_t>(key * 2654435769ull) >> 16;
    for (std::size_t step = 0; step < slots.size(); ++step) {
        std::size_t at = (start + step) & (slots.size() - 1);
        const Slot &slot = slots[at];
        if (slot.count == 0 || slot.key == key) {
            return at;
        }
    }
    return std::nullopt;
}

// Count each key. The length of the table must be a power of two.
static std::expected<Summary, Full> tally(std::span<const std::uint32_t> keys,
                                          std::span<Slot> slots) {
    for (Slot &slot : slots) {
        slot = {};
    }
    std::size_t distinct = 0, most = 0;
    for (std::size_t row = 0; row < keys.size(); ++row) {
        std::uint32_t key = keys[row];
        auto at = probe(slots, key);
        if (!at) {
            return std::unexpected(Full{row});
        }
        std::size_t count = slots[*at].count + 1;
        slots[*at] = {key, count};
        if (count == 1) {
            ++distinct;
        }
        most = std::max(most, count);
    }
    return Summary{distinct, most};
}
=======
// Find a key or the empty slot where it belongs. The table needs an empty slot and a length that is
// a power of two.
static std::size_t probe(std::span<const Slot> slots, std::uint32_t key) {
    std::size_t at = (static_cast<std::uint32_t>(key * 2654435769ull) >> 16) & (slots.size() - 1);
    while (slots[at].count > 0 && slots[at].key != key) {
        at = (at + 1) & (slots.size() - 1);
    }
    return at;
}

// Double the table and move each key to its new place.
static void grow(std::vector<Slot> &slots) {
    std::vector<Slot> larger(2 * slots.size());
    for (const Slot &slot : slots) {
        if (slot.count > 0) {
            larger[probe(larger, slot.key)] = slot;
        }
    }
    slots = std::move(larger);
}

// Count each key. The table starts with 8 slots and doubles to keep at least a quarter free.
static Summary tally(std::span<const std::uint32_t> keys, std::vector<Slot> &slots) {
    slots.assign(8, Slot{});
    std::size_t distinct = 0, most = 0;
    for (std::uint32_t key : keys) {
        std::size_t at = probe(slots, key);
        if (slots[at].count == 0) {
            ++distinct;
            if (4 * distinct > 3 * slots.size()) {
                grow(slots);
                at = probe(slots, key);
            }
        }
        std::size_t count = slots[at].count + 1;
        slots[at] = {key, count};
        most = std::max(most, count);
    }
    return {distinct, most};
}
>>>>>>>
<<<<<<<
#include <iterator>
#include <vector>
=======
#include <iterator>
>>>>>>>
<<<<<<<
    std::vector<Slot> slots(1024);
    auto summary = tally(numbers(std::cin), slots);
    if (!summary) {
        std::cout << "table full at key " << summary.error().row << '\n';
        return 1;
    }
    std::cout << summary->distinct << ' ' << summary->most << '\n';
=======
    std::vector<Slot> slots;
    auto summary = tally(numbers(std::cin), slots);
    std::cout << summary.distinct << ' ' << summary.most << ' ' << slots.size() << '\n';
>>>>>>>
''',
    "go": r'''
<<<<<<<
type Full struct{ row int }

// Find a key or the empty slot where it belongs, unless the table is full.
func probe(slots []Slot, key uint32) (int, bool) {
	start := int(key * 2654435769 >> 16)
	for step := range slots {
		at := (start + step) & (len(slots) - 1)
		slot := slots[at]
		if slot.count == 0 || slot.key == key {
			return at, true
		}
	}
	return 0, false
}

// Count each key. The length of the table must be a power of two.
func tally(keys []uint32, slots []Slot) (Summary, error) {
	clear(slots)
	distinct, most := 0, 0
	for row, key := range keys {
		at, ok := probe(slots, key)
		if !ok {
			return Summary{}, Full{row}
		}
		count := slots[at].count + 1
		slots[at] = Slot{key, count}
		if count == 1 {
			distinct++
		}
		most = max(most, count)
	}
	return Summary{distinct, most}, nil
}
=======
// Find a key or the empty slot where it belongs. The table needs an empty slot and a length that is a power of two.
func probe(slots []Slot, key uint32) int {
	at := int(key*2654435769>>16) & (len(slots) - 1)
	for slots[at].count > 0 && slots[at].key != key {
		at = (at + 1) & (len(slots) - 1)
	}
	return at
}

// Double the table and move each key to its new place.
func grow(slots []Slot) []Slot {
	larger := make([]Slot, 2*len(slots))
	for _, slot := range slots {
		if slot.count > 0 {
			larger[probe(larger, slot.key)] = slot
		}
	}
	return larger
}

// Count each key. The table starts with 8 slots and doubles to keep at least a quarter free.
// Like append, this may reuse the memory of the table that it is given, and it returns the final one.
func tally(keys []uint32, slots []Slot) (Summary, []Slot) {
	slots = append(slots[:0], make([]Slot, 8)...)
	distinct, most := 0, 0
	for _, key := range keys {
		at := probe(slots, key)
		if slots[at].count == 0 {
			distinct++
			if 4*distinct > 3*len(slots) {
				slots = grow(slots)
				at = probe(slots, key)
			}
		}
		count := slots[at].count + 1
		slots[at] = Slot{key, count}
		most = max(most, count)
	}
	return Summary{distinct, most}, slots
}
>>>>>>>
<<<<<<<
func (full Full) Error() string {
	return fmt.Sprint("table full at key ", full.row)
}

func main() {
=======
func main() {
>>>>>>>
<<<<<<<
	summary, err := tally(keys, make([]Slot, 1024))
	if err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	fmt.Println(summary.distinct, summary.most)
=======
	summary, slots := tally(keys, nil)
	fmt.Println(summary.distinct, summary.most, len(slots))
>>>>>>>
''',
}

# Keys that all start in one slot, whatever the size of the table. The second list starts in the last slot.
FIRST, LAST = ([*islice(crowd(home), 100)] for home in (17, 1023))

CASES = {
    "one key": text(5, 5, 5),
    "six keys fit in 8 slots": text(1, 2, 3, 4, 5, 6),
    "a seventh doubles the table": text(1, 2, 3, 4, 5, 6, 7),
    "repeats at three quarters": text(1, 2, 3, 4, 5, 6, 6, 1, 6),
    "repeats before the sixth key": text(1, 1, 1, 1, 1, 2, 3, 4, 5, 6),
    "counts move along": text(1, 1, 2, 2, 2, 3, 4, 5, 6, 7, 2, 1),
    "the most frequent key comes first": text(9, 9, 9, 9, 1, 2, 3, 4, 5, 6),
    "every key again after growing": text(1, 2, 3, 4, 5, 6, 7, 1, 2, 3, 4, 5, 6, 7),
    "repeat the key that doubled the table": text(1, 2, 3, 4, 5, 6, 7, 7, 7),
    "key zero moves along": text(0, 0, 1, 2, 3, 4, 5, 6, 0),
    "largest keys": text(*range(TOP, TOP - 7, -1), TOP),
    "twelve keys fit in 16 slots": text(*range(100, 112), *range(100, 112)),
    "a thirteenth doubles the table again": text(*range(100, 113), *range(100, 113)),
    "keys that start in one slot": text(*FIRST[:13], *FIRST[:13]),
    "keys past the last slot": text(*LAST[:25], *LAST[:25]),
    "96 keys fit in 128 slots": text(*range(0, 960, 10)),
    "a 97th doubles the table": text(*range(0, 970, 10), 0),
}


def model(data):
    counts, slots = Counter(data.split()), 8
    while len(counts) > slots * 3 / 4:
        slots *= 2
    return f"{len(counts)} {max(counts.values(), default=0)} {slots}\n", 0


def random_case(rng):
    # Stay close to three quarters of some size. Mix in repeats before, at and after the last new key.
    count = rng.choice([8, 8, 16, 32, 64, 128]) * 3 // 4 + rng.choice([-1, 0, 0, 1, 1, 2])
    pool = rng.choice([range(200), range(TOP + 1), FIRST, LAST])
    keys = rng.sample(pool, count)
    for _ in range(rng.randrange(count)):
        at = rng.randint(1, len(keys))
        keys.insert(at, rng.choice(keys[:at]))
    return text(*keys)
