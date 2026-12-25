enum Op {
    Push(i32),
    Add,
    Sub,
    Mul,
    Dup,
    Swap,
    Drop,
}

enum Bad {
    Empty,
    Underflow(usize),
    Full(usize),
    TooBig(usize),
}

// Add, subtract or multiply. The answer must fit in 32 bits.
fn calculate(op: &Op, a: i32, b: i32) -> Option<i32> {
    match op {
        Op::Add => a.checked_add(b),
        Op::Sub => a.checked_sub(b),
        _ => a.checked_mul(b),
    }
}

// Run every operation on a cleared stack that may hold at most limit values.
fn execute(ops: &[Op], stack: &mut Vec<i32>, limit: usize) -> Result<i32, Bad> {
    stack.clear();
    for (at, op) in ops.iter().enumerate() {
        let n = stack.len();
        match op {
            Op::Push(value) => {
                if n == limit {
                    return Err(Bad::Full(at));
                }
                stack.push(*value);
            }
            Op::Add | Op::Sub | Op::Mul => {
                let (Some(b), Some(a)) = (stack.pop(), stack.last_mut()) else {
                    return Err(Bad::Underflow(at));
                };
                *a = calculate(op, *a, b).ok_or(Bad::TooBig(at))?;
            }
            Op::Dup => {
                let &top = stack.last().ok_or(Bad::Underflow(at))?;
                if n == limit {
                    return Err(Bad::Full(at));
                }
                stack.push(top);
            }
            Op::Swap => {
                if n < 2 {
                    return Err(Bad::Underflow(at));
                }
                stack.swap(n - 2, n - 1);
            }
            Op::Drop => {
                stack.pop().ok_or(Bad::Underflow(at))?;
            }
        }
    }
    stack.last().copied().ok_or(Bad::Empty)
}

// Program
fn read(text: &str) -> Vec<Op> {
    text.lines()
        .map(|line| match line {
            "add" => Op::Add,
            "sub" => Op::Sub,
            "mul" => Op::Mul,
            "dup" => Op::Dup,
            "swap" => Op::Swap,
            "drop" => Op::Drop,
            _ => Op::Push(line.strip_prefix("push ").unwrap().parse().unwrap()),
        })
        .collect()
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut stack = Vec::new();
    match execute(&read(&text), &mut stack, 64) {
        Ok(value) => return println!("{value}"),
        Err(Bad::Empty) => println!("empty stack"),
        Err(Bad::Underflow(at)) => println!("underflow at op {at}"),
        Err(Bad::Full(at)) => println!("stack full at op {at}"),
        Err(Bad::TooBig(at)) => println!("overflow at op {at}"),
    }
    std::process::exit(1);
}
