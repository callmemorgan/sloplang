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

def main() -> IO(Unit):
  IO.print(U32.show(Bool.to_u32(passes(at_least(5), 7))))
