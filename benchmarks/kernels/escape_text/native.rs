static mut INPUT: &[u8] = &[];
static mut LIMIT: usize = 0;
static mut BUFFER: Vec<u8> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let cut = data.iter().position(|&c| c == b'\n').unwrap();
    let limit = str::from_utf8(&data[..cut]).unwrap().parse().unwrap();
    unsafe { (INPUT, LIMIT) = (&data[cut + 1..], limit) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    let buffer = unsafe { &mut *&raw mut BUFFER };
    let result = escape(unsafe { INPUT }, buffer, unsafe { LIMIT });
    bench_use(buffer.as_ptr().cast(), buffer.len());
    match result {
        Ok(size) => {
            out[0] = size as i64;
            true
        }
        Err(full) => {
            out[0] = full.at as i64;
            false
        }
    }
}
