static mut INPUT: &[u8] = &[];
static mut COLUMN: usize = 0;

pub unsafe fn prepare(data: &'static [u8]) {
    let cut = data.iter().position(|&c| c == b'\n').unwrap();
    unsafe {
        COLUMN = str::from_utf8(&data[..cut]).unwrap().parse().unwrap();
        INPUT = &data[cut + 1..];
    }
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match total(unsafe { INPUT }, unsafe { COLUMN }) {
        Ok(sum) => {
            out[0] = sum as i64;
            true
        }
        Err(bad) => {
            let (kind, row) = match bad {
                Bad::MissingColumn(row) => (1, row),
                Bad::BadNumber(row) => (2, row),
                Bad::TooBig(row) => (3, row),
                Bad::OpenQuote(row) => (4, row),
            };
            (out[0], out[1]) = (kind, row as i64);
            false
        }
    }
}
