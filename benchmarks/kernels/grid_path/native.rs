static mut CELLS: Vec<u8> = Vec::new();
static mut WIDTH: usize = 0;

unsafe fn prepare(data: &'static [u8]) {
    unsafe { (CELLS, WIDTH) = read(data.to_vec()) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match steps(unsafe { &*&raw const CELLS }, unsafe { WIDTH }) {
        Ok(moves) => {
            out[0] = moves.into();
            true
        }
        Err(bad) => {
            (out[0], out[1]) = match bad {
                Bad::Ragged => (1, 0),
                Bad::Blocked => (2, 0),
                Bad::NoPath(reached) => (3, reached as i64),
            };
            false
        }
    }
}
