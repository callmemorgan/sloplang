#![no_std]

#[repr(C)]
pub struct Request {
    status: u32,
    ms: usize,
}

fn checked_sum(rows: &[Request], mut total: usize) -> Result<usize, usize> {
    for (i, row) in rows.iter().enumerate() {
        if (500..600).contains(&row.status) {
            total = total.checked_add(row.ms).ok_or(i)?;
        }
    }
    Ok(total)
}

// The C harness owns n initialized records and one disjoint output slot.
// Both remain valid and exclusively in use here until this call returns.
#[no_mangle]
pub unsafe extern "C" fn reduce(
    rows: *const Request,
    n: usize,
    seed: usize,
    out: *mut usize,
) -> i32 {
    let input = unsafe { core::slice::from_raw_parts(rows, n) };
    let (value, failed) = match checked_sum(input, seed) {
        Ok(sum) => (sum, 0),
        Err(row) => (row, 1),
    };
    unsafe { *out = value };
    failed
}
