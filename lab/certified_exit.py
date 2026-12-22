"""Establish the native process result of an already certified program."""

from . import division_kernel, integer_kernel as kernel, integer_search, replay_terms
from .focus_proof import Failure


def status(facts, result, maximum):
    """Use the entry contract alone. Never infer status from the compiled bytes.

    The whole-program proof establishes that main returns a value and
    satisfies all the clauses. The only free variable is its usize result.
    """
    budget = kernel.Budget()
    byte = result % 256

    def impossible(question):
        nodes = replay_terms.encode(question)
        try:
            steps = integer_search.refutation(division_kernel.Problem(nodes, budget), budget)
        except kernel.Unsupported:
            return False
        division_kernel.Problem(nodes, kernel.Budget()).refute(steps, kernel.Budget())
        return True

    def witness(question):
        # Try literal endpoints first, then bisect the target's full
        # range. The search only proposes a value. Check it directly.
        nodes = replay_terms.encode(question)
        hints = {0, 1, maximum}
        for op, *items in nodes:
            if op == "int":
                hints.update((items[0]-1, items[0], items[0]+1))
        for n in sorted(hints):
            budget.use(len(nodes))
            if kernel.matches(nodes, [n]):
                return n
        low, high = 0, maximum
        while low < high:
            mid = (low+high)//2
            if impossible([*question, result <= mid]):
                low = mid+1
            else:
                high = mid
        return low if kernel.matches(nodes, [low]) else None

    try:
        question = replay_terms.encode(facts)
        if any(op == "forall" for op, *_ in question):
            from . import linked_ranges
            example = linked_ranges.answer(question, budget)
            if example is None or len(example) != 1:
                raise kernel.Unsupported("expected a possible exit status")
            status = example[0] % 256
            other = replay_terms.encode([*facts, byte != status])
            return status if linked_ranges.answer(other, budget) is None else None
        example = witness(facts)
        if example is not None:
            other = [*facts, byte != example % 256]
            if impossible(other):
                return example % 256
            if witness(other) is not None:
                # Two checked results with different low bytes establish
                # that this command only qualifies for a source proof.
                return None
    except kernel.Invalid as exc:
        raise Failure("code_unknown", f"could not check the exit status. {exc}") from exc
    raise Failure("code_unknown", "could not establish one exit status. Use --hosted for a source-only build")
