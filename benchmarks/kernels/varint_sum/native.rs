static mut INPUT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = data };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match sum(unsafe { INPUT }) {
        Ok(total) => {
            out[0] = total as i64;
            true
        }
        Err(bad) => {
            let (kind, at) = match bad {
                Bad::Truncated(at) => (1, at),
                Bad::TooLong(at) => (2, at),
            };
            (out[0], out[1]) = (kind, at as i64);
            false
        }
    }
}
