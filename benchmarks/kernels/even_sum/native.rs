static mut INPUT: Vec<i32> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let text = str::from_utf8(data).unwrap();
    unsafe { INPUT = text.split_whitespace().map(|n| n.parse().unwrap()).collect() };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match sum_even(unsafe { &*&raw const INPUT }) {
        Ok(total) => {
            out[0] = total.into();
            true
        }
        Err(Overflow { row }) => {
            out[0] = row as i64;
            false
        }
    }
}
