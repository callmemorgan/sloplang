static mut INPUT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = data };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match sum(unsafe { INPUT }) {
        Ok(total) => {
            out[0] = total;
            true
        }
        Err(bad) => {
            let (kind, at) = match bad {
                Bad::Empty(at) => (1, at),
                Bad::BadDigit(at) => (2, at),
                Bad::TooBig(at) => (3, at),
            };
            (out[0], out[1]) = (kind, at as i64);
            false
        }
    }
}
