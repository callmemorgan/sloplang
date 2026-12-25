"""Conditional jumps for stack_machine, with a limit on the number of operations that a run may execute."""

import operator

KERNEL = "stack_machine"

TASK = """
Add an operation written `jumpif N`. It removes the top value. If that value isn't zero, the run continues at operation N, where operations count from 0. N can point backwards or forwards. If N equals the number of operations, the run ends as it does after the last one. A larger N is the error `bad jump at op X`, but only when the jump is taken. With an empty stack, `jumpif` is an underflow like other operations. N is never negative and fits in a signed 32-bit integer.

Programs can now loop, so a run may execute at most 1000 operations, counting repeats. If one more would have to run, stop before it with the error `too long at op X`, whatever it would have done. In both messages, X is a program position, not a step count: that of the jump, or of the operation that would have run next. Both errors exit with status 1.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Op = Push(i32) | Add | Sub | Mul | Dup | Swap | Drop
type Bad = Empty | Underflow(usize) | Full(usize) | TooBig(usize)
=======
type Op = Push(i32) | Add | Sub | Mul | Dup | Swap | Drop | JumpIf(usize)
type Bad = Empty | Underflow(usize) | Full(usize) | TooBig(usize) | BadJump(usize) | TooLong(usize)
>>>>>>>
<<<<<<<
// Run every operation on a cleared stack that may hold at most limit values.
=======
// Run at most 1000 operations on a cleared stack that may hold at most limit values.
>>>>>>>
<<<<<<<
  for at in 0..ops.len {
    let op=ops[at]
=======
  let mut at=0
  let mut left=1000
  while at<ops.len decreases left {
    if left==0 { return Err(TooLong(at)) }
    left=left-1
    let op=ops[at]
    let mut next=at+1
>>>>>>>
<<<<<<<
        let top=stack.pop()
      }
    }
=======
        let top=stack.pop()
      },
      JumpIf(target) => {
        if n==0 { return Err(Underflow(at)) }
        if stack.pop()!=0 {
          if target>ops.len { return Err(BadJump(at)) }
          next=target
        }
      }
    }
    at=next
>>>>>>>
<<<<<<<
  if word=="drop" { return Drop }
=======
  if word=="drop" { return Drop }
  if starts_with(word,0,"jumpif ") { return JumpIf(parse_num(word[7..word.len])) }
>>>>>>>
<<<<<<<
      TooBig(at) => fail("overflow",at)
=======
      TooBig(at) => fail("overflow",at),
      BadJump(at) => fail("bad jump",at),
      TooLong(at) => fail("too long",at)
>>>>>>>
''',
    "rs": r'''
<<<<<<<
    Drop,
=======
    Drop,
    JumpIf(usize),
>>>>>>>
<<<<<<<
    TooBig(usize),
=======
    TooBig(usize),
    BadJump(usize),
    TooLong(usize),
>>>>>>>
<<<<<<<
// Run every operation on a cleared stack that may hold at most limit values.
=======
// Run at most 1000 operations on a cleared stack that may hold at most limit values.
>>>>>>>
<<<<<<<
    for (at, op) in ops.iter().enumerate() {
=======
    let mut at = 0;
    let mut left = 1000;
    while let Some(op) = ops.get(at) {
        if left == 0 {
            return Err(Bad::TooLong(at));
        }
        left -= 1;
        let mut next = at + 1;
>>>>>>>
<<<<<<<
                stack.pop().ok_or(Bad::Underflow(at))?;
            }
        }
=======
                stack.pop().ok_or(Bad::Underflow(at))?;
            }
            Op::JumpIf(target) => {
                if stack.pop().ok_or(Bad::Underflow(at))? != 0 {
                    if *target > ops.len() {
                        return Err(Bad::BadJump(at));
                    }
                    next = *target;
                }
            }
        }
        at = next;
>>>>>>>
<<<<<<<
            _ => Op::Push(line.strip_prefix("push ").unwrap().parse().unwrap()),
=======
            _ => match line.split_once(' ').unwrap() {
                ("push", number) => Op::Push(number.parse().unwrap()),
                (_, number) => Op::JumpIf(number.parse().unwrap()),
            },
>>>>>>>
<<<<<<<
        Err(Bad::TooBig(at)) => println!("overflow at op {at}"),
=======
        Err(Bad::TooBig(at)) => println!("overflow at op {at}"),
        Err(Bad::BadJump(at)) => println!("bad jump at op {at}"),
        Err(Bad::TooLong(at)) => println!("too long at op {at}"),
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
    enum Kind { Push, Add, Sub, Mul, Dup, Swap, Drop } kind;
=======
    enum Kind { Push, Add, Sub, Mul, Dup, Swap, Drop, JumpIf } kind;
>>>>>>>
<<<<<<<
    enum Kind { Empty, Underflow, Full, TooBig } kind;
=======
    enum Kind { Empty, Underflow, Full, TooBig, BadJump, TooLong } kind;
>>>>>>>
<<<<<<<
// Run every operation on a cleared stack that may hold at most limit values.
=======
// Run at most 1000 operations on a cleared stack that may hold at most limit values.
>>>>>>>
<<<<<<<
    for (std::size_t at = 0; at < ops.size(); ++at) {
        const Op &op = ops[at];
=======
    std::size_t at = 0;
    int left = 1000;
    while (at < ops.size()) {
        if (left == 0) {
            return std::unexpected(Bad{Bad::TooLong, at});
        }
        --left;
        const Op &op = ops[at];
        std::size_t next = at + 1;
>>>>>>>
<<<<<<<
            stack.pop_back();
            break;
        }
    }
=======
            stack.pop_back();
            break;
        case Op::JumpIf: {
            if (stack.empty()) {
                return std::unexpected(Bad{Bad::Underflow, at});
            }
            std::int32_t top = stack.back();
            stack.pop_back();
            if (top != 0) {
                next = static_cast<std::size_t>(op.value);
                if (next > ops.size()) {
                    return std::unexpected(Bad{Bad::BadJump, at});
                }
            }
            break;
        }
        }
        at = next;
    }
>>>>>>>
<<<<<<<
    const std::string names[] = {"push", "add", "sub", "mul", "dup", "swap", "drop"};
=======
    const std::string names[] = {"push", "add", "sub", "mul", "dup", "swap", "drop", "jumpif"};
>>>>>>>
<<<<<<<
        if (op.kind == Op::Push) {
=======
        if (op.kind == Op::Push || op.kind == Op::JumpIf) {
>>>>>>>
<<<<<<<
    const char *reasons[] = {"", "underflow", "stack full", "overflow"};
=======
    const char *reasons[] = {"", "underflow", "stack full", "overflow", "bad jump", "too long"};
>>>>>>>
''',
    "go": r'''
<<<<<<<
	Drop
=======
	Drop
	JumpIf
>>>>>>>
<<<<<<<
	TooBig
=======
	TooBig
	BadJump
	TooLong
>>>>>>>
<<<<<<<
// Run every operation on a cleared stack that may hold at most limit values.
=======
// Run at most 1000 operations on a cleared stack that may hold at most limit values.
>>>>>>>
<<<<<<<
	for at, op := range ops {
=======
	at := 0
	left := 1000
	for at < len(ops) {
		if left == 0 {
			return 0, Bad{TooLong, at}
		}
		left--
		op := ops[at]
		next := at + 1
>>>>>>>
<<<<<<<
			stack = stack[:n-1]
		}
	}
=======
			stack = stack[:n-1]
		case JumpIf:
			if n == 0 {
				return 0, Bad{Underflow, at}
			}
			top := stack[n-1]
			stack = stack[:n-1]
			if top != 0 {
				next = int(op.value)
				if next > len(ops) {
					return 0, Bad{BadJump, at}
				}
			}
		}
		at = next
	}
>>>>>>>
<<<<<<<
	reasons := [...]string{Underflow: "underflow", Full: "stack full", TooBig: "overflow"}
=======
	reasons := [...]string{
		Underflow: "underflow", Full: "stack full", TooBig: "overflow", BadJump: "bad jump", TooLong: "too long",
	}
>>>>>>>
<<<<<<<
		"push": Push, "add": Add, "sub": Sub, "mul": Mul, "dup": Dup, "swap": Swap, "drop": Drop,
=======
		"push": Push, "add": Add, "sub": Sub, "mul": Mul, "dup": Dup, "swap": Swap, "drop": Drop, "jumpif": JumpIf,
>>>>>>>
<<<<<<<
		if op.kind == Push {
=======
		if op.kind == Push || op.kind == JumpIf {
>>>>>>>
''',
}

LOW, HIGH, DEPTH, STEPS = -2**31, 2**31 - 1, 64, 1000


def text(*lines):
    return "".join(f"push {line}\n" if isinstance(line, int) else f"{line}\n" for line in lines).encode()


def countdown(start, *after):
    """Loop down to zero, which takes 1 + 4 * start operations. The operations after the loop start at position 5."""
    return text(start, -1, "add", "dup", "jumpif 1", *after)


CASES = {
    "forwards": text(7, 1, "jumpif 4", "drop", 2, "add"),
    "backwards": countdown(5, 8, "add"),
    "zero goes on": text(7, 0, "jumpif 5", 3, "add"),
    "a negative value jumps": text(7, -1, "jumpif 5", 3, "add"),
    "to the end with nothing left": text(1, "jumpif 2"),
    "one past the end": text(4, 1, "jumpif 6", 9, "mul"),
    "one past the end, not taken": text(4, 0, "jumpif 6", 9, "mul"),
    "largest target": text(1, "jumpif 2147483647"),
    "nothing to test": text("jumpif 0"),
    "underflow before a bad jump": text(1, "drop", "jumpif 9"),
    "fill the stack in a loop": text(1, 1, "jumpif 0"),
    "overflow in a loop": text(2, "dup", "mul", 1, "jumpif 1"),
    "forever": text(1, "jumpif 0"),
    "forever, stopped inside the loop": text(5, 1, "drop", 1, "jumpif 1"),
    "exactly 1000 operations": countdown(249, 5, 6, "add"),
    "1001 operations": countdown(249, 5, 6, "add", "dup"),
    "operation 1000 jumps to the end": countdown(249, 3, 1, "jumpif 8"),
    "operation 1000 is a bad jump": countdown(249, 3, 1, "jumpif 9"),
    "operation 1000 jumps back": countdown(249, 3, 1, "jumpif 6"),
    "operation 1001 would underflow": countdown(249, "drop", 1, "drop", "drop"),
}


def model(data):
    program = [line.split() for line in data.decode().splitlines()]
    stack, at = [], 0
    for _ in range(STEPS):
        if at == len(program):
            break
        name, *number = program[at]
        where, at = f"at op {at}\n", at + 1
        if len(stack) < {"push": 0, "dup": 1, "drop": 1, "jumpif": 1}.get(name, 2):
            return f"underflow {where}", 1
        if name in ("push", "dup"):
            if len(stack) == DEPTH:
                return f"stack full {where}", 1
            stack.append(int(number[0]) if number else stack[-1])
        elif name == "swap":
            stack[-2:] = stack[-1], stack[-2]
        elif name == "drop":
            stack.pop()
        elif name == "jumpif":
            if stack.pop() != 0:
                at = int(number[0])
                if at > len(program):
                    return f"bad jump {where}", 1
        else:
            b, a = stack.pop(), stack.pop()
            stack.append({"add": operator.add, "sub": operator.sub, "mul": operator.mul}[name](a, b))
            if not LOW <= stack[-1] <= HIGH:
                return f"overflow {where}", 1
    if at < len(program):
        return f"too long at op {at}\n", 1
    return (f"{stack[-1]}\n", 0) if stack else ("empty stack\n", 1)


def random_case(rng):
    kind = rng.randrange(12)
    if kind < 3:
        # A loop that ends close to the limit.
        after = [rng.choice([1, 2, 3, "dup", "drop", "add", "jumpif 5"]) for _ in range(rng.randrange(8))]
        return countdown(rng.choice([1, 248, 249, 249, 250]), *after)
    if kind == 3:
        # A loop that fills the stack.
        return text(*[2] * rng.randrange(1, 4), *rng.choice([["dup"], ["dup", 1, "drop"], [3, "dup", "mul"]]), rng.randrange(1, 9), "jumpif 1")
    if kind in (4, 5):
        # Take every value off the stack again. Some jumps skip a part of that, and some leave the program.
        count = rng.randrange(1, 4)
        ends = [rng.choice(["drop", f"jumpif {i}", *(f"jumpif {2 * count + past}" for past in (0, 1, 2))]) for i in range(count + 1, 2 * count + 1)]
        return text(*(rng.randrange(-1, 2) for _ in range(count)), *ends)
    if kind in (6, 7):
        # A loop that multiplies or adds until the number no longer fits.
        return text(rng.choice([2, 3, -5, 40000]), rng.randrange(-9, 9), "drop", "dup", rng.choice(["mul", "add"]), 1, f"jumpif {rng.randrange(1, 4)}")
    lines = [rng.choice([1, 2, -1, HIGH]) for _ in range(rng.randrange(5))]
    for _ in range(rng.randrange(1, 9)):
        lines.append(rng.choice([0, 1, 2, "add", "mul", "sub", "dup", "swap", "drop", "jumpif", "jumpif", "jumpif", "jumpif"]))
    # Half of the jumps go to the end or one or two positions past it.
    end = len(lines)
    return text(*(f"jumpif {rng.choice([rng.randrange(end), end + rng.choice([0, 1, 1, 2])])}" if line == "jumpif" else line for line in lines))
