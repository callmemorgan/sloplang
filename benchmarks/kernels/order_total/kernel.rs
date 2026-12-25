struct Order {
    quantity: u32,
    price: u32,
    discount: u32,
}

enum Reason {
    NoQuantity,
    TooLarge,
    BadDiscount,
    Full,
}

struct Rejected {
    row: usize,
    reason: Reason,
}

// Reject an order without a quantity.
fn check(order: &Order) -> Result<&Order, Reason> {
    if order.quantity == 0 {
        return Err(Reason::NoQuantity);
    }
    Ok(order)
}

// Work out the price of one order and take off the discount.
fn charge(order: &Order) -> Result<u32, Reason> {
    let cost = order
        .quantity
        .checked_mul(order.price)
        .ok_or(Reason::TooLarge)?;
    cost.checked_sub(order.discount).ok_or(Reason::BadDiscount)
}

// Add up all charges. An error carries the first bad row.
fn total(orders: &[Order]) -> Result<u32, Rejected> {
    let mut sum: u32 = 0;
    for (row, order) in orders.iter().enumerate() {
        let cost = check(order)
            .and_then(charge)
            .map_err(|reason| Rejected { row, reason })?;
        sum = sum.checked_add(cost).ok_or(Rejected {
            row,
            reason: Reason::Full,
        })?;
    }
    Ok(sum)
}

// Program
fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let fields: Vec<u32> = text
        .split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect();
    let orders: Vec<Order> = fields
        .chunks(3)
        .map(|x| Order {
            quantity: x[0],
            price: x[1],
            discount: x[2],
        })
        .collect();
    match total(&orders) {
        Ok(sum) => println!("{sum}"),
        Err(Rejected { row, reason }) => {
            let reason = match reason {
                Reason::NoQuantity => "no quantity",
                Reason::TooLarge => "too large",
                Reason::BadDiscount => "bad discount",
                Reason::Full => "full",
            };
            println!("row {row}: {reason}");
            std::process::exit(1);
        }
    }
}
