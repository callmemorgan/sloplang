"""Simplify low-bit reads of wider ABI words in linked-code questions.

Every input part has an explicit unsigned bound in the question. A rewrite
with modulus m only has to preserve the residue modulo m. With no modulus
it must preserve the exact value. Return a bound for the rewritten term
when it is known to lie in [0, bound), otherwise None.
"""

from . import replay_terms
from .integer_kernel import MAX_NODES


MAX_CHOICES = 128  # Branches to follow when a word could be a flag.


def constant(ops, term):
    """The value of a term without unknowns, or None."""
    # By default Z3 also flattens products. A square of a square of a square
    # and so on would become a list with millions of factors.
    n = ops.simplify(term) if ops is replay_terms else ops.simplify(term, flat=False)
    return n.as_long() if ops.is_int_value(n) else None


def xor_sign(x, y, bits):
    """The sign bit of an XOR depends only on the two bits at that position."""
    modulus = 1 << bits
    return (x % modulus >= modulus//2) != (y % modulus >= modulus//2)


def unwrapped(ops, word, bits):
    """The sum behind a word of this width, or None if nothing wraps."""
    if ops is replay_terms:
        head, args = word.op, word.args
    else:
        head, args = "mod" if ops.is_mod(word) else None, word.children()
    if head == "mod" and ops.is_int_value(args[1]) and args[1].as_long() == 1 << bits:
        return args[0]
    return None


def recentred(ops, total, bits):
    """The same sum up to whole words, with each large constant in it below zero.

    Adding 4294967295 to a 32-bit word subtracts one. Compilers also choose
    between such constants first and add the result later.
    """
    seen = {}

    def visit(term):
        key = id(term) if ops is replay_terms else term.get_id()
        if key not in seen:
            seen[key] = term, rewrite(term)  # Keeping the term keeps its key.
        return seen[key][1]

    def rewrite(term):
        if ops.is_int_value(term):
            n = term.as_long()
            return ops.IntVal(n-(1 << bits)) if 1 << bits-1 <= n < 1 << bits else term
        if ops is replay_terms:
            op, args = term.op, term.args
        else:
            op = {ops.Z3_OP_ADD: "+", ops.Z3_OP_SUB: "-", ops.Z3_OP_ITE: "if"}.get(term.decl().kind())
            args = term.children()
        if op not in ("+", "-", "if"):
            return term
        parts = [arg if op == "if" and not i else visit(arg) for i, arg in enumerate(args)]
        if all(new.eq(old) for new, old in zip(parts, args)):
            return term
        if op == "if":
            return ops.If(*parts)
        first, *rest = parts
        for part in rest:
            first = first+part if op == "+" else first-part
        return first

    return visit(total)


def choice(ops, word):
    """The test and both sides of a conditional value, or None."""
    if ops is replay_terms:
        return word.args if word.op == "if" else None
    return word.children() if word.decl().kind() == ops.Z3_OP_ITE else None


def conjuncts(ops, claim):
    """The claims that this one joins, from left to right."""
    todo, found = [claim], []
    while todo:
        claim = todo.pop()
        if claim.op == "and" if ops is replay_terms else ops.is_and(claim):
            todo.extend(reversed(claim.args if ops is replay_terms else claim.children()))
        else:
            found.append(claim)
    return found


def predicate_bit(ops, word):
    """Recognize a comparison flag stored as 0 or 1, even after truncation or as the outcome of several branches."""
    seen = {}

    def visit(word):
        if ops is replay_terms:
            op, args = word.op, word.args
        else:
            op = {ops.Z3_OP_MOD: "mod", ops.Z3_OP_ITE: "if"}.get(word.decl().kind())
            args = word.children()
        if op == "mod" and ops.is_int_value(args[1]) and args[1].as_long() > 1:
            return flag(args[0])
        if op != "if":
            return None
        test, yes, no = args[0], flag(args[1]), flag(args[2])
        if yes is None or no is None:
            return None
        if isinstance(yes, bool):
            if isinstance(no, bool):
                return yes if yes == no else test if yes else ops.Not(test)
            return ops.Or(test, no) if yes else ops.And(ops.Not(test), no)
        if isinstance(no, bool):
            return ops.Or(ops.Not(test), yes) if no else ops.And(test, yes)
        return ops.Or(ops.And(test, yes), ops.And(ops.Not(test), no))

    def flag(word):
        """A condition, a known truth value or None."""
        if ops.is_int_value(word):
            return {0: False, 1: True}.get(word.as_long())
        key = id(word) if ops is replay_terms else word.get_id()
        if key not in seen:
            if len(seen) >= MAX_CHOICES:
                return None
            seen[key] = None  # Count this one first, so the limit holds for the depth as well.
            seen[key] = visit(word)
        return seen[key]

    found = None if ops.is_int_value(word) else flag(word)
    return ops.BoolVal(found) if isinstance(found, bool) else found


def combine_flags(ops, op, left, right):
    a = predicate_bit(ops, left)
    b = predicate_bit(ops, right)
    if a is not None and b is not None:
        if op == "and":
            return ops.If(ops.And(a, b), 1, 0)
        if op == "or":
            return ops.If(ops.Or(a, b), 1, 0)
        if op == "xor":
            return ops.If(a != b, 1, 0)
    return None


def with_flag(ops, op, left, right):
    """Join a word and a 0 or 1. Only the lowest bit of the word can change."""
    for word, other in ((left, right), (right, left)):
        flag = predicate_bit(ops, other)
        if flag is not None:
            low = word % 2
            return ops.If(flag, {"and": low, "or": word-low+1, "xor": word+1-2*low}[op],
                          0 if op == "and" else word)
    return None


def or_parts(value, disjunction, bits):
    word, a, b = disjunction
    if value is word:
        return a, b
    if bits and value.eq(word % (1 << bits)):
        # A low-byte read of a wider OR sees only the two low bytes.
        return a % (1 << bits), b % (1 << bits)
    return None


def masked_or_zero(ops, x, y, disjunction, bits):
    """Test a run of bits in x | y, preserving unrelated bits in the word."""
    for word, mask in ((x, y), (y, x)):
        n = constant(ops, mask)
        if n is None:
            continue
        lo = n & -n
        hi = n + lo
        if n > 0 and hi & (hi-1) == 0:
            pair = or_parts(word, disjunction, bits)
            if pair is not None:
                a, b = pair
                return ops.And(a % hi < lo, b % hi < lo)
    return None


def unsigned_less(ops, x, y, disjunction, bits=None):
    """Use (a | b) < 2**k iff both unsigned operands fit k bits.

    Keep the actual word for every other use. Identity ties the shortcut
    to the exact value written by OR, even across register overwrites.
    """
    if disjunction is not None:
        for word, other, reverse in ((x, y, False), (y, x, True)):
            n = constant(ops, other)
            if n is None:
                continue
            limit = n + int(reverse)
            if limit > 0 and limit & (limit-1) == 0:
                pair = or_parts(word, disjunction, bits)
                if pair is not None:
                    a, b = pair
                    fits = ops.And(a < limit, b < limit)
                    return ops.Not(fits) if reverse else fits
    return x < y


def low_zeros(ops, term, seen=None):
    """A power of two that divides this integer. One is always a safe answer."""
    # Instructions share operands. Without the earlier answers, each step
    # that uses the last word twice would double the work.
    seen = {} if seen is None else seen
    if ops is replay_terms:
        key, op, args = id(term), term.op, term.args
    else:
        from .integer_terms import OPS
        key, op, args = term.get_id(), OPS.get(term.decl().kind(), (None,))[0], term.children()
    if key in seen:
        return seen[key]
    zeros = 1
    if ops.is_int_value(term):
        n = term.as_long()
        zeros = n & -n or 1 << 64
    elif op == "*":
        zeros = low_zeros(ops, args[0], seen) * low_zeros(ops, args[1], seen)
    elif op in ("+", "-") or op == "mod" and ops.is_int_value(args[1]) and args[1].as_long() > 0:
        zeros = min(low_zeros(ops, args[0], seen), low_zeros(ops, args[1], seen))
    elif op == "if":
        zeros = min(low_zeros(ops, args[1], seen), low_zeros(ops, args[2], seen))
    # No word has more. Without a limit the answer for a repeated square doubles in length.
    seen[key] = min(zeros, 1 << 64)
    return seen[key]


def joined(ops, x, y, parts):
    """x | y is x + y when one side fits in the low bits the other leaves clear.

    Reading a field byte by byte builds it this way.
    """
    for high, low in ((x, y), (y, x)):
        zeros = low_zeros(ops, high)
        if zeros > 1:
            _, bound = bounded(ops, low, parts)
            if bound is not None and bound <= zeros:
                return high + low
    return None


def simplify(ops, value, parts, signed_parts=(), signs=()):
    """Keep the value of a question whose inputs lie within their parts.

    Each entry in signs is an argument word, its width and whether it is
    nonnegative. The caller has proved these and assumes them in the question.
    """
    return bounded(ops, value, parts, signed_parts, signs)[0]


def bounded(ops, value, parts, signed_parts=(), signs=()):
    bare = ops is replay_terms
    if not bare:
        from .integer_terms import OPS
    identity = id if bare else ops.AstRef.get_id
    bounds = {identity(arg): 1 << bits for arg, bits in parts}
    signed = {identity(arg): 1 << bits for arg, bits in signed_parts}
    settled = {(identity(arg), 1 << bits-1): positive for arg, bits, positive in signs}
    seen = {}

    def signed_factor(term, bound, modulus):
        # Machine multiplication may use the raw argument words even
        # for a signed contract. Decoding either factor subtracts zero
        # or an entire word, preserving the low product bits.
        width = signed.get(identity(term))
        if modulus and width and width % modulus == 0:
            return ops.If(term < width//2, term, term-width), None
        return term, bound

    def visit(expr, modulus=None):
        key = identity(expr), modulus
        if key not in seen:
            if len(seen) >= MAX_NODES:
                return expr, None  # Keeping the original is always valid.
            seen[key] = rewrite(expr, modulus)
        return seen[key]

    def literal(term):
        return term.as_long() if ops.is_int_value(term) else None

    def unpack(expr):
        if bare:
            return expr.op, expr.args
        return OPS.get(expr.decl().kind(), (None,))[0], expr.children()

    def rewrite(expr, modulus):
        # An index bound by all() has its own scope and no ABI width.
        # Preserve the whole claim rather than substituting under a binder.
        if (expr.op == "forall" if bare else ops.is_quantifier(expr)):
            return expr, None
        if (n := literal(expr)) is not None:
            # Keep a negative multiplier small. Replacing -7 with
            # 2^64-7 preserves the residue but can introduce a huge
            # intermediate quotient when the input is a signed byte.
            # A negative multiple of the modulus contributes no bits.
            # Signed machine words often contain x + (-2**width).
            if modulus is not None and (n >= 0 or n % modulus == 0):
                n %= modulus
            return ops.IntVal(n), n+1 if n >= 0 else None
        op, args = unpack(expr)
        if op in ("select", "prefix"):
            return expr, None  # The same holds for the index of a computed array.
        if not args or op in ("Int", "Bool", "bool"):
            return expr, bounds.get(identity(expr))
        if op == "read" if bare else ops.is_select(expr):
            # Linked code reads only machine memory, where a cell is a byte.
            # Simplify its address, which needs the exact value.
            array, index = args
            index, _ = visit(index)
            return (replay_terms.Term("Int", "read", array, index) if bare else array[index]), 1 << 8

        if op == "mod" and (k := literal(ops.simplify(args[1]))) is not None and k > 0:
            # Narrowing a 32-bit difference to a byte, for example, can
            # discard all multiples of 256 before doing the subtraction.
            if modulus is not None and k % modulus == 0:
                return visit(args[0], modulus)
            inner, bound = visit(args[0], k)
            if bound is not None and bound <= k:
                return inner, bound
            return inner % k, k
        if op == "if":
            if settled:
                test, sides = unpack(args[0])
                if test == "<" and (known := settled.get((identity(sides[0]), literal(sides[1])))) is not None:
                    return visit(args[1] if known else args[2], modulus)
            test, _ = visit(args[0])
            yes, _ = visit(args[1], modulus)
            no, _ = visit(args[2], modulus)
            return (yes if yes.eq(no) else ops.If(test, yes, no)), None
        if op in ("+", "-", "*") and len(args) == 2:
            # In a signed remainder n - quot(n,d)*d, keep the original
            # factors together. Narrowing only the outside d would hide
            # the relationship between quotient and remainder.
            if bare and op == "-" and args[1].op == "*" and args[1].args[0].op == "quot":
                modulus = None
            x, u = visit(args[0], modulus)
            y, v = visit(args[1], modulus)
            if op == "*":
                if literal(x) == 0 or literal(y) == 0:
                    return ops.IntVal(0), 1
                if literal(x) == 1:
                    return y, v
                if literal(y) == 1:
                    return x, u
                x, u = signed_factor(x, u, modulus)
                y, v = signed_factor(y, v, modulus)
                # Only propagate small bounds. Large or unknown products
                # keep the full narrowing operation.
                limit = 1 << 64
                bound = (u-1)*(v-1)+1 if u and v and max(u, v) <= limit else None
                return x*y, bound
            if op == "-" and x.eq(y):
                return ops.IntVal(0), 1
            if literal(y) == 0:
                return x, u
            if op == "+":
                if literal(x) == 0:
                    return y, v
                return x+y, u+v-1 if u and v else None
            # For a byte x, 255-x is already a byte. The same
            # complement identity holds at every word width.
            if v and (n := literal(x)) is not None and n >= v-1:
                return x-y, n+1
            return x-y, None
        if op == "div" and (k := literal(args[1])) is not None and k > 0:
            # Dividing (k*x) mod (k*m) by k gives x mod m, even
            # for negative x. Both k and the word modulus are positive.
            x, bound = visit(args[0])
            if bound is not None and bound <= k:
                return ops.IntVal(0), 1
            head, items = unpack(x)
            if head == "mod" and (m := literal(items[1])) is not None and m > 0 and m % k == 0:
                kind, factors = unpack(items[0])
                if kind == "*" and len(factors) == 2:
                    for constant, factor in (factors, factors[::-1]):
                        if literal(constant) == k:
                            residue, bound = visit(factor, m//k)
                            if bound is not None and bound <= m//k:
                                return residue, bound
                            return residue % (m//k), m//k
            # For lo + hi*k with 0 <= lo < k, the quotient is hi.
            if head == "+" and len(items) == 2:
                low, rest = items
                mul, pair = unpack(rest)
                if mul == "*" and len(pair) == 2 and (factor := literal(pair[1])) is not None:
                    width = bounds.get(identity(low))
                    if width is not None and width <= k and factor == k:
                        return pair[0], bounds.get(identity(pair[0]))
                    # Adding k*m to a dividend adds m to its quotient.
                    # Drop an entire unused high word on a masked read.
                    if width is not None and modulus is not None and factor % (k*modulus) == 0:
                        return low/k, (width-1)//k+1
            return x/k, (bound-1)//k+1 if bound else None

        # Comparisons, guards and all other operations need exact inputs.
        children = [visit(a)[0] for a in args]
        if bare:
            return replay_terms.Term(expr.ty, op, *children), None
        return expr.decl()(*children), None

    return visit(value)
