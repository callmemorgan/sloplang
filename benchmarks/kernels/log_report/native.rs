static mut INPUT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = data };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match report(unsafe { INPUT }) {
        Ok(total) => {
            (out[0], out[1], out[2]) = (total.lines as i64, total.failed as i64, total.slowest.into());
            true
        }
        Err(bad) => {
            let (kind, line) = match bad {
                Bad::BadLevel(line) => (1, line),
                Bad::BadStatus(line) => (2, line),
                Bad::BadDuration(line) => (3, line),
                Bad::BadPath(line) => (4, line),
            };
            (out[0], out[1]) = (kind, line as i64);
            false
        }
    }
}
