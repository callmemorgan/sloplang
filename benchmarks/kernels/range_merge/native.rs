static mut INPUT: Vec<Interval> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let fields: Vec<u32> = data.split(u8::is_ascii_whitespace).filter(|n| !n.is_empty())
        .map(|n| str::from_utf8(n).unwrap().parse().unwrap()).collect();
    unsafe { INPUT = fields.chunks(2).map(|x| Interval { lo: x[0], hi: x[1] }).collect() };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match merge(unsafe { &*&raw const INPUT }) {
        Ok(merged) => {
            out[0] = merged.len() as i64;
            bench_use(merged.as_ptr().cast(), size_of_val(&merged[..]));
            true
        }
        Err(bad) => {
            let (kind, row) = match bad {
                Bad::Reversed(row) => (1, row),
                Bad::Unsorted(row) => (2, row),
            };
            (out[0], out[1]) = (kind, row as i64);
            false
        }
    }
}
