use crate::model::{Movement, Operation, Posting, Reason};
use crate::money::read_hundredths;

// A name has 1 to 12 lowercase letters.
fn read_name(field: &str) -> Result<&str, Reason<'_>> {
    if field.is_empty() || field.len() > 12 || !field.bytes().all(|c| c.is_ascii_lowercase()) {
        return Err(Reason::BadName);
    }
    Ok(field)
}

// An amount is at least one cent.
fn read_amount(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(cents) if cents > 0 => Ok(cents),
        _ => Err(Reason::BadAmount),
    }
}

// A percentage is at most 100.00.
fn read_percentage(field: &str) -> Result<u64, Reason<'_>> {
    match read_hundredths(field) {
        Some(rate) if rate <= 10000 => Ok(rate),
        _ => Err(Reason::BadPercentage),
    }
}

// Read the fields after open or close.
fn read_account<'a>(fields: &[&'a str]) -> Result<&'a str, Reason<'a>> {
    let &[_, name] = fields else {
        return Err(Reason::WrongFieldCount);
    };
    read_name(name)
}

// Read the fields after deposit or withdraw.
fn read_posting<'a>(fields: &[&'a str]) -> Result<Posting<'a>, Reason<'a>> {
    let &[_, name, amount] = fields else {
        return Err(Reason::WrongFieldCount);
    };
    let name = read_name(name)?;
    let cents = read_amount(amount)?;
    Ok(Posting { name, cents })
}

// Read the fields after transfer.
fn read_movement<'a>(fields: &[&'a str]) -> Result<Movement<'a>, Reason<'a>> {
    let &[_, from, to, amount] = fields else {
        return Err(Reason::WrongFieldCount);
    };
    let from = read_name(from)?;
    let to = read_name(to)?;
    let cents = read_amount(amount)?;
    Ok(Movement { from, to, cents })
}

// Read the field after interest.
fn read_rate<'a>(fields: &[&'a str]) -> Result<u64, Reason<'a>> {
    let &[_, percentage] = fields else {
        return Err(Reason::WrongFieldCount);
    };
    read_percentage(percentage)
}

// Read a line that holds an operation.
pub fn read_operation(line: &str) -> Result<Operation<'_>, Reason<'_>> {
    let fields: Vec<&str> = line.split(' ').collect();
    match fields[0] {
        "open" => Ok(Operation::Open(read_account(&fields)?)),
        "deposit" => Ok(Operation::Deposit(read_posting(&fields)?)),
        "withdraw" => Ok(Operation::Withdraw(read_posting(&fields)?)),
        "transfer" => Ok(Operation::Transfer(read_movement(&fields)?)),
        "interest" => Ok(Operation::Interest(read_rate(&fields)?)),
        "close" => Ok(Operation::Close(read_account(&fields)?)),
        _ => Err(Reason::UnknownOperation),
    }
}
