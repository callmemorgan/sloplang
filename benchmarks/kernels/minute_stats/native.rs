static mut INPUT: Vec<Sample> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = read(str::from_utf8(data).unwrap()) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match summarize(unsafe { &*&raw const INPUT }) {
        Ok(windows) => {
            out[0] = windows.len() as i64;
            bench_use(windows.as_ptr().cast(), size_of_val(&windows[..]));
            true
        }
        Err(e) => {
            out[0] = e.row as i64;
            false
        }
    }
}
