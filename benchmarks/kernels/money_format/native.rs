static mut AMOUNTS: Vec<i64> = Vec::new();
static mut BUFFER: Vec<u8> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    unsafe { AMOUNTS = read(str::from_utf8(data).unwrap()) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    let buffer = unsafe { &mut *&raw mut BUFFER };
    let result = format(unsafe { &*&raw const AMOUNTS }, buffer, 16);
    bench_use(buffer.as_ptr().cast(), buffer.len());
    out[0] = buffer.len() as i64;
    match result {
        Ok(()) => true,
        Err(wide) => {
            out[1] = wide.row as i64;
            false
        }
    }
}
