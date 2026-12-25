static mut NODES: Vec<Node> = Vec::new();
static mut QUERIES: Vec<u32> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    unsafe { (NODES, QUERIES) = read(str::from_utf8(data).unwrap()) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match total(unsafe { &*&raw const NODES }, unsafe { &*&raw const QUERIES }) {
        Ok(sum) => {
            out[0] = sum.into();
            true
        }
        Err(bad) => {
            let kind = match bad.kind {
                Kind::Missing => 1,
                Kind::BadLink => 2,
            };
            (out[0], out[1]) = (kind, bad.row as i64);
            false
        }
    }
}
