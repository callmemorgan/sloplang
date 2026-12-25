use crate::model::Book;
use crate::money::show;

// Add up all balances. The balance of a closed account is zero.
fn total(book: &Book) -> u64 {
    book.accounts.iter().map(|account| account.balance).sum()
}

// Print one line for each account, then the total.
pub fn print_report(book: &Book) {
    for account in &book.accounts {
        let balance = if account.closed {
            "closed".to_string()
        } else {
            show(account.balance)
        };
        println!("{} {balance} {}", account.name, account.operations);
    }
    println!("total {}", show(total(book)));
}
