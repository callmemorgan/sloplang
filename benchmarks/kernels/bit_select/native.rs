static mut FIELDS: Vec<u64> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let text = str::from_utf8(data).unwrap();
    unsafe { FIELDS = text.split_whitespace().map(|n| n.parse().unwrap()).collect() };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    let fields = unsafe { &*&raw const FIELDS };
    match nth(&fields[1..], fields[0]) {
        Ok(position) => {
            out[0] = position as i64;
            true
        }
        Err(few) => {
            out[0] = few.total as i64;
            false
        }
    }
}
