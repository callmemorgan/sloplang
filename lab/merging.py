"""Prove a claim about two long expressions by finding the parts that they share.

A compiler computes the neighbors of a cell in its own way, and a contract
says it in another. The sums of all eight cells then agree, but only because
each index does. A search that looks at whole sums has to go through every
combination of cases. This looks at sample states instead, and proves parts
equal from the inside out. Each proof then gets to use what is now the same.

The samples only suggest what to prove. A part stands for another one only
after the kernel has checked that they agree wherever the facts hold.
"""

from random import Random

from . import integer_kernel as kernel, loop_samples, replay_terms
from .replay_terms import Term


STATES = 24   # Sample states to compare the parts in.
TRIES = 24    # Proofs that may run out of steps before giving up.
WRONG = 60    # Guesses that a new state may contradict.
LEAVES = "int", "bool", "Int", "Bool"


def merged(pool, facts, claim, prove, recorder=None):
    """The claim with equal parts made the same, or None.

    prove(fact) returns True if it follows from the facts, a state that breaks
    it but meets them, or None. Such a state joins the samples, where it tells
    many other parts apart as well. A recorder gets each part with what it
    became, first without and then with the help of a proof.
    """
    states = meeting(pool, facts)
    order = parts(claim)
    if order is None:
        return None
    now = {}       # each original part by identity, with what stands for it
    known = {}     # parts by structure
    made = []      # everything that has a value, the operands of each part first
    values = {}    # what each part is worth in every state
    alike = {}     # one part for each list of values
    unsolved = wrong = 0

    def note(term):
        values[id(term)] = row = [worth(term, values, state, i) for i, state in enumerate(states)]
        made.append(term)
        return row

    def stand(term):
        """Let this part represent all that agree with it, unless there is one already."""
        row = values[id(term)]
        if None not in row:
            alike.setdefault((term.ty, *row), term)

    truth = [replay_terms.BoolVal(True), replay_terms.BoolVal(False)]
    for term in truth:
        note(term)
        stand(term)
    for term in order:
        new = rebuilt(term, now)
        key = new.ty, new.op, *(id(arg) if isinstance(arg, Term) else arg for arg in new.args)
        if key in known or id(new) in values:
            now[id(term)] = known.get(key, new)
            if recorder is not None:
                recorder.append(("part", term, new, now[id(term)]))
            continue
        now[id(term)] = known[key] = new
        row = note(new)
        # Two tests that agree help little, but one that is settled removes a choice.
        while new.op not in LEAVES and None not in row and unsolved < TRIES and wrong < WRONG:
            same = alike.get((new.ty, *row))
            if same is None or new.ty == "Bool" and same.op != "bool":
                break
            answer = prove(new == same if new.ty == "Int" else new if same.args[0] else replay_terms.Not(new))
            if answer is True:
                now[id(term)] = known[key] = same
                break
            if answer is None:
                unsolved += 1
                break
            wrong += 1
            states.append(answer)
            pool.mixed.states.append(answer)
            alike.clear()
            for part in made:
                values[id(part)].append(worth(part, values, answer, len(states)-1))
            useless = values[id(new)][-1] == values[id(same)][-1]
            # A recorded search goes on to find every part that it can, so it also needs the earlier ones back.
            if not useless or recorder is not None:
                for part in made[:-1]:
                    stand(part)
            if useless:
                break  # The state left out something that matters here.
        stand(now[id(term)])
        if recorder is not None:
            recorder.append(("part", term, new, now[id(term)]))
    return now[id(claim)]


def meeting(pool, facts):
    """Some states in which all of these facts hold, with other bytes in memory.

    Bytes that are often the same make any two reads look alike.
    """
    if pool.mixed is None:
        pool.mixed = loop_samples.Pool(pool.ops)
    mixed = pool.mixed
    for at in range(pool.copied, len(pool.states)):
        state, rng = pool.states[at], Random(at)
        cells = {name: {i: rng.choice((0, rng.randrange(256))) for i in known} for name, known in state.cells.items()}
        mixed.states.append(loop_samples.State(state.words, cells, state.points))
    pool.copied = len(pool.states)
    left = (1 << len(mixed.states))-1
    for fact in facts:
        left &= mixed.tell(fact)[0]
        if not left:
            return []
    found = [state for i, state in enumerate(mixed.states) if left >> i & 1]
    # The latest ones broke a guess, so they tell the most.
    recent = found[-STATES//2:]
    others = found[:-STATES//2]
    return others[::max(1, len(others)*2//STATES)][:STATES//2] + recent


def parts(claim):
    """Every part of a claim after the ones inside it, or None if it is about a range or a whole array."""
    order, todo, seen = [], [(claim, False)], set()
    while todo:
        term, done = todo.pop()
        if done:
            order.append(term)
        elif id(term) not in seen:
            if term.op in ("forall", "select", "prefix"):
                return None
            seen.add(id(term))
            todo.append((term, True))
            todo.extend((arg, False) for arg in reversed(term.args) if isinstance(arg, Term))
    return order


def rebuilt(term, now):
    """The same operation on what now stands for its operands. Drop tests and choices that are settled."""
    if term.op in LEAVES:
        return term
    args = [now[id(arg)] if isinstance(arg, Term) else arg for arg in term.args]
    if term.op == "if" and args[0].op == "bool":
        return args[1] if args[0].args[0] else args[2]
    if term.op == "if" and args[1] is args[2]:
        return args[1]
    if term.op == "not" and args[0].op == "bool":
        return replay_terms.BoolVal(not args[0].args[0])
    if term.op in ("and", "or"):
        neutral = term.op == "and"
        if any(arg.op == "bool" and arg.args[0] is not neutral for arg in args):
            return replay_terms.BoolVal(not neutral)
        args = [arg for arg in args if arg.op != "bool"]
        if not args:
            return replay_terms.BoolVal(neutral)
        if len(args) == 1:
            return args[0]
    if len(args) == len(term.args) and all(new is old for new, old in zip(args, term.args)):
        return term
    return type(term)(term.ty, term.op, *args)


def flat(terms, recorder=None):
    """Turn a choice inside a choice into one with a longer test, if both can give the same number.

    `if a then 0 else (if b then 1 else 0)` becomes `if not a and b then 1 else 0`.
    Its limits are then plain to see, and so are those of a sum of them.
    """
    now = {}

    def number(term):
        return term.args[0] if term.op == "int" else None

    def simpler(term):
        test, yes, no = term.args
        a, b = number(yes), number(no)
        if a is not None and no.op == "if":
            other, first, second = no.args
            if a == number(first):
                return replay_terms.If(replay_terms.Or(test, other), yes, second)
            if a == number(second):
                return replay_terms.If(replay_terms.And(replay_terms.Not(test), other), first, yes)
        if b is not None and yes.op == "if":
            other, first, second = yes.args
            if b == number(second):
                return replay_terms.If(replay_terms.And(test, other), first, no)
            if b == number(first):
                return replay_terms.If(replay_terms.Or(replay_terms.Not(test), other), no, second)
        return term

    for start in terms:
        order = parts(start)
        if order is None:
            now[id(start)] = start
            continue
        for term in order:
            if id(term) not in now:
                new = rebuilt(term, now)
                now[id(term)] = simpler(new) if new.op == "if" and new.ty == "Int" else new
                if recorder is not None:
                    recorder.append(("part", term, new, now[id(term)]))
    return [now[id(term)] for term in terms]


def worth(term, values, state, i):
    """The value in state i, or None if it does not say."""
    try:
        if term.op in ("int", "bool"):
            return term.args[0]
        if term.op in ("Int", "Bool"):
            return state.words[term.args[0]]
        if term.op == "read":
            name, at = term.args
            return state.cells[name].get(values[id(at)][i], 0)
        return kernel.operation_value(term.op, [values[id(arg)][i] for arg in term.args])
    except (KeyError, ValueError):
        return None
