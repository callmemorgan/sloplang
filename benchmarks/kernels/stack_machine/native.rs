static mut INPUT: Vec<Op> = Vec::new();
static mut STACK: Vec<i32> = Vec::new();

unsafe fn prepare(data: &'static [u8]) {
    unsafe { INPUT = read(str::from_utf8(data).unwrap()) };
}

unsafe fn run(out: &mut [i64; 4]) -> bool {
    let stack = unsafe { &mut *&raw mut STACK };
    match execute(unsafe { &*&raw const INPUT }, stack, 64) {
        Ok(value) => {
            out[0] = value.into();
            bench_use(stack.as_ptr().cast(), size_of_val(&stack[..]));
            true
        }
        Err(bad) => {
            let (kind, at) = match bad {
                Bad::Empty => (1, 0),
                Bad::Underflow(at) => (2, at),
                Bad::Full(at) => (3, at),
                Bad::TooBig(at) => (4, at),
            };
            (out[0], out[1]) = (kind, at as i64);
            false
        }
    }
}
