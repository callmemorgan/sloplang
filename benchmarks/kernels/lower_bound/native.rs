static mut KEYS: Vec<u32> = Vec::new();
static mut QUERIES: Vec<u32> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let (keys, queries) = str::from_utf8(data).unwrap().split_once('\n').unwrap();
    unsafe { (KEYS, QUERIES) = (numbers(keys), numbers(queries)) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match join(unsafe { &*&raw const KEYS }, unsafe { &*&raw const QUERIES }) {
        Ok(total) => {
            out[0] = total as i64;
            true
        }
        Err(missing) => {
            out[0] = missing.row as i64;
            false
        }
    }
}
