static mut INPUT: Vec<Order> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    let fields: Vec<u32> = str::from_utf8(data).unwrap().split_whitespace().map(|n| n.parse().unwrap()).collect();
    unsafe { INPUT = fields.chunks(3).map(|x| Order { quantity: x[0], price: x[1], discount: x[2] }).collect() };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match total(unsafe { &*&raw const INPUT }) {
        Ok(sum) => {
            out[0] = sum.into();
            true
        }
        Err(rejected) => {
            let kind = match rejected.reason {
                Reason::NoQuantity => 1,
                Reason::TooLarge => 2,
                Reason::BadDiscount => 3,
                Reason::Full => 4,
            };
            (out[0], out[1]) = (kind, rejected.row as i64);
            false
        }
    }
}
