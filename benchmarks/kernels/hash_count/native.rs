static mut KEYS: Vec<u32> = Vec::new();
static mut SLOTS: Vec<Slot> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    // Without black_box, rustc would build the kernel for a table of exactly 1024 slots.
    let slots = std::hint::black_box(vec![Slot { key: 0, count: 0 }; 1024]);
    unsafe { (KEYS, SLOTS) = (numbers(str::from_utf8(data).unwrap()), slots) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    match tally(unsafe { &*&raw const KEYS }, unsafe { &mut *&raw mut SLOTS }) {
        Ok(summary) => {
            (out[0], out[1]) = (summary.distinct as i64, summary.most as i64);
            true
        }
        Err(full) => {
            out[0] = full.row as i64;
            false
        }
    }
}

// Every build has to leave the same table. The slots have padding, so hash field by field.
#[unsafe(no_mangle)]
pub extern "C" fn bench_check() {
    for slot in unsafe { &*&raw const SLOTS } {
        bench_use((&raw const slot.key).cast(), size_of_val(&slot.key));
        bench_use((&raw const slot.count).cast(), size_of_val(&slot.count));
    }
}
