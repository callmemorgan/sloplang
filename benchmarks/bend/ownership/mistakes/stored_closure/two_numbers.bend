import Base

type Rule is Type:
  Rule{name: String, test: U32 -> Bool}

# Keep a limit inside a rule for later.
def at_least(limit: U32) -> Rule:
  Rule{"at least", n => (n >= limit : U32)}

def passes(rule: Rule, n: U32) -> Bool:
  match rule:
    case Rule{name, test}:
      test(n)

# Check two numbers against one rule.
def both(rule: Rule) -> Bool:
  Bool.and(passes(rule, 7), passes(rule, 3))

def main() -> IO(Unit):
  IO.print(U32.show(Bool.to_u32(both(at_least(5)))))
