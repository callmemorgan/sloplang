# Rust card: programs

## Answer and build
Reply with one complete program in one fenced code block. It becomes a single file, built with `rustc --edition 2024 -O` on a recent stable compiler. Only the standard library is available, so there is no `regex`, `rand`, `itertools` or `serde`. Warnings are fine, errors are not.

## Input and output
- `io::read_to_string(io::stdin())` returns all of stdin as a `String` and fails on invalid UTF-8. `io::stdin().lock().read_to_end(&mut buf)` reads raw bytes into a `Vec<u8>`.
- `text.lines()` splits at `\n`, drops a `\r` before it and gives no extra line after a final newline. `text.split('\n')` does give an empty last piece.
- `env::args().skip(1)` gives the arguments without the program name.
- `println!` locks and flushes at each line. For much output write to a `BufWriter` or collect a `String` with `writeln!` and print it once. Both need a `use` line for the `Write` trait, from `std::io` or `std::fmt`.
- `eprintln!` writes to stderr. `std::process::exit(1)` ends the program without running destructors, so flush first. `main` can also return `ExitCode`.

```rust
use std::io::{self, BufWriter, Write};

fn main() -> io::Result<()> {
    let text = io::read_to_string(io::stdin())?;
    let mut out = BufWriter::new(io::stdout().lock());
    for (i, line) in text.lines().enumerate() {
        writeln!(out, "{:>3} {:<6}|{:.2}|{:04}", i, line, 1.5, 42)?;
    }
    out.flush()
}
```

## Types and arithmetic
- Integers are `i8` to `i128`, `u8` to `u128`, `isize` and `usize`. An integer literal is `i32` and a float literal is `f64` unless the context sets a type.
- With `-O` an overflow of `+ - *` wraps without a message. Use `checked_add`, `checked_sub`, `checked_mul`, `saturating_sub` or `wrapping_mul` to choose what happens. Division by zero panics.
- `/` truncates toward zero and `%` takes the sign of the left side. `div_euclid` and `rem_euclid` never give a negative remainder.
- `x as u8` cuts off bits without a check. `u8::try_from(x)` returns a `Result`. `i64::from(n)` works when every value fits.
- `"12".parse::<i64>()` accepts a sign and fails on spaces, an empty string or a value that doesn't fit. Call `trim()` first.
- A `String` is UTF-8 and can't be indexed by a number. Use `s.as_bytes()[i]`, `s.chars()` or a slice `&s[a..b]` at character boundaries. `s.len()` counts bytes. `b'a'` is a `u8`.

```rust
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct Size { wide: i64, high: i64 }
enum Lamp { Off, Broken, Level(u8) }

fn glow(l: &Lamp) -> u8 {
    match l {
        Lamp::Off | Lamp::Broken => 0,
        Lamp::Level(n) => *n,
    }
}
```

## Control flow
- `if`, `match` and blocks are expressions. The last expression without a semicolon is the value. `match` must cover every case, and `_` covers the rest.
- `for i in 0..n` stops before `n` and `0..=n` includes it. `(0..n).rev()` counts down and `step_by(2)` skips.
- `loop { ... break value; }` gives a value. Labels such as `'outer:` let `break 'outer` leave nested loops.
- `?` returns early with the `Err` or `None`. The error is converted with `From`, so `Box<dyn std::error::Error>` accepts most errors and `&str`.
- `let Some(x) = opt else { return; };` and `if let Ok(n) = r { ... }` unpack one case.
- Deep recursion overflows the 8 MiB main stack and aborts the program.

## Collections
```rust
use std::cmp::Reverse;
use std::collections::{BTreeMap, BinaryHeap, HashMap, HashSet, VecDeque};

fn main() {
    let mut v = vec![5i64, -2, 9];
    v.push(4);
    v.sort_by_key(|&x| Reverse(x));
    let total: i64 = v.iter().filter(|&&x| x > 0).sum();
    let mut grid = vec![vec![0u8; 3]; 2];
    grid[1][2] = 7;
    let mut stock: BTreeMap<String, usize> = BTreeMap::new();
    *stock.entry("oak".to_string()).or_insert(0) += 1;
    for (name, n) in &stock {
        println!("{name} {n} {total}");
    }
    let text: Vec<String> = v.iter().map(|x| x.to_string()).collect();
    println!("{}", text.join(" "));
    let mut heap = BinaryHeap::from([Reverse(8), Reverse(3)]);
    println!("{:?}", heap.pop().map(|Reverse(x)| x));
    let seen: HashSet<i64> = v.iter().copied().collect();
    let ages: HashMap<&str, u32> = HashMap::from([("Bo", 40)]);
    println!("{} {:?} {:?}", seen.contains(&9), ages.get("Cy"), v.get(99));
    let mut line = VecDeque::from(vec![1, 2]);
    line.push_back(3);
    println!("{:?}", line.pop_front());
}
```

- `HashMap` and `HashSet` iterate in a random order that changes with each run. Use `BTreeMap` or sort before printing.
- `sort` is stable, `sort_unstable` is not. Sort `f64` values with `sort_by(|a, b| a.total_cmp(b))`.
- Indexing past the end panics with exit status 101. `get` returns an `Option`.

## Common mistakes
- Borrowing: a value can't be changed while a reference to it is in use. Copy or `clone()` the part you need first, or use `v.swap(i, j)`, `std::mem::take` or `split_at_mut`.
- Moving: `for x in v` consumes `v`. Use `for x in &v` to keep it.
- `v.len() - 1` on an empty vector wraps to a huge number under `-O`. Write `i + 1 < v.len()`.
- An index must be `usize`. Convert with `as usize` after checking the sign.
- `f64` has no `Ord`, `Eq` or `Hash`.
- Functions don't see local variables of `main`. Pass them or use a closure.

## Complete example
Each line changes a temperature that stays within 0 and 100. An argument can set the start.

```rust
use std::io;
use std::process::ExitCode;

struct Kettle { heat: i64, stops: usize }

fn warm(k: &mut Kettle, line: &str) -> Result<(), String> {
    let change: i64 = line.trim().parse().map_err(|_| line.to_string())?;
    let heat = k.heat.saturating_add(change);
    k.heat = heat.clamp(0, 100);
    if k.heat != heat {
        k.stops += 1;
    }
    Ok(())
}

fn main() -> ExitCode {
    let start = std::env::args().nth(1).and_then(|a| a.parse().ok()).unwrap_or(20);
    let mut k = Kettle { heat: start, stops: 0 };
    let text = io::read_to_string(io::stdin()).unwrap();
    for line in text.lines() {
        if let Err(bad) = warm(&mut k, line) {
            println!("{bad}");
            return ExitCode::from(1);
        }
        println!("{}", k.heat);
    }
    println!("stops {}", k.stops);
    ExitCode::SUCCESS
}
```
