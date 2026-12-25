static mut INPUT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = data };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match scan(unsafe { INPUT }) {
        Ok(counts) => {
            *out = [counts.names, counts.numbers, counts.texts, counts.marks].map(|n| n as i64);
            true
        }
        Err(bad) => {
            let (kind, at) = match bad {
                Bad::BadByte(at) => (1, at),
                Bad::OpenText(at) => (2, at),
            };
            (out[0], out[1]) = (kind, at as i64);
            false
        }
    }
}
