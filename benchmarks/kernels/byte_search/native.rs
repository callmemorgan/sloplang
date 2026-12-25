static mut NEEDLE: &[u8] = &[];
static mut TEXT: &[u8] = &[];

pub unsafe fn prepare(data: &'static [u8]) {
    let cut = data.iter().position(|&c| c == b'\n').unwrap();
    unsafe { (NEEDLE, TEXT) = (&data[..cut], &data[cut + 1..]) };
}

pub unsafe fn run(out: &mut [i64; 4]) -> bool {
    match search(unsafe { TEXT }, unsafe { NEEDLE }) {
        Ok(hits) => {
            (out[0], out[1], out[2]) = (hits.count as i64, hits.first as i64, hits.last as i64);
            true
        }
        Err(bad) => {
            out[0] = match bad {
                Bad::EmptyNeedle => 1,
                Bad::Missing => 2,
            };
            false
        }
    }
}
