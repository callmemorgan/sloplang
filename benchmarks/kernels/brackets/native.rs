static mut INPUT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = data };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match depth(unsafe { INPUT }) {
        Ok(deepest) => {
            out[0] = deepest as i64;
            true
        }
        Err(bad) => {
            let (kind, value) = match bad {
                Bad::Mismatch(at) => (1, at),
                Bad::TooDeep(at) => (2, at),
                Bad::OpenBracket(level) => (3, level),
                Bad::OpenText(at) => (4, at),
            };
            (out[0], out[1]) = (kind, value as i64);
            false
        }
    }
}
