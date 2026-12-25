struct Overflow {
    row: usize,
}

// Add the even numbers. An error carries the row that overflowed the total.
fn sum_even(xs: &[i32]) -> Result<i32, Overflow> {
    xs.iter()
        .enumerate()
        .filter(|&(_, x)| x % 2 == 0)
        .try_fold(0i32, |total, (row, &x)| {
            total.checked_add(x).ok_or(Overflow { row })
        })
}

// Program
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let xs: Vec<i32> = text
        .split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect();
    match sum_even(&xs) {
        Ok(total) => println!("{total}"),
        Err(Overflow { row }) => {
            println!("overflow at row {row}");
            std::process::exit(1);
        }
    }
}
