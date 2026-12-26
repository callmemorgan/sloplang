"""std.linearize against two slow searches that follow the definition, on named cases and random histories."""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import lru_cache
from itertools import count as numbers_from, islice
import math
import os
from pathlib import Path
import random
import re
import shlex
import subprocess
import tempfile
from typing import NamedTuple
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SLOPC = Path(os.environ.get("SLOPC", ROOT / "build/slopc")).absolute()

# Read many histories from stdin, one command per line. "new SERVICE START" begins a history.
PLAYER = """use std.lines.{next_line}
use std.linearize.{History,Model,Outcome,begin,count_calls,describe,explain,finish,key_values,linearize,new_history,register}
use std.option.{Option}

fn word(mut rest:Bytes)->Bytes !{state} = {
  let end=find_byte(rest,0,32)
  let word=rest[0..end]
  rest=if end<rest.len then rest[end+1..rest.len] else ""
  word
}

fn digit(code:u8)->u8 = if code<65 then code-48 else code-55

// %0A is a line break and so on.
fn plain(text:Bytes)->Bytes !{alloc,state} = {
  if find_byte(text,0,37)==text.len { return text }
  let b=buffer()
  let mut skip=0
  for i in 0..text.len {
    if skip>0 { skip=skip-1 } else if text[i]==37 {
      buf_push(b,digit(text[i+1])*16+digit(text[i+2]))
      skip=2
    } else { buf_push(b,text[i]) }
  }
  buf_bytes(b)
}

fn fits(reply:Option[Bytes],good:Bytes)->Bool = match reply {
  Some(text) => text==good,
  None => true
}

// A queue with room for 3 letters: "add X" says ok or full, "take" says X or empty. What comes
// after the letter in "add X2" makes no difference.
fn queue(value call:Bytes,reply:Option[Bytes])->Option[Bytes] !{alloc,state} = {
  let adds=starts_with(call,0,"add ")
  let good=if adds then (if value.len<3 then "ok" else "full") else if value.len>0 then value[0..1] else "empty"
  if !fits(reply,good) { return None }
  if adds { return Some(if value.len<3 then join_bytes(value,call[4..5]) else value) }
  Some(if value.len>0 then value[1..value.len] else value)
}

// "next" and "look" say how many calls of next there were before. This has no largest state, and
// "next 2" does the same as "next".
fn counter(value call:Bytes,reply:Option[Bytes])->Option[Bytes] !{alloc,state} = {
  if !fits(reply,value) { return None }
  Some(if starts_with(call,0,"next") then number_text(parse_num(value)+1) else value)
}

// How many questions the models got since the last time. The test puts this into the C code.
fn questions()->usize = 0

fn tell(outcome:Outcome)->Unit = match outcome {
  Linearizable => print_line("fine"),
  Violation(n) => { print_bytes("violation ")
    print_num(n) },
  Unknown(n) => { print_bytes("unknown ")
    print_num(n) }
}

// The length comes first, because the text can have several lines.
fn tell_text(text:Bytes)->Unit = {
  print_num(text.len)
  print_bytes(text)
}

fn main(in src:[u8])->Unit = {
  let mut rest=src[0..src.len]
  let mut h=new_history()
  let mut model:Model=register
  let mut start=""
  while rest.len>0 decreases rest.len {
    let mut line=next_line(mut rest)
    let what=word(mut line)
    if what=="new" {
      h=new_history()
      let name=word(mut line)
      model=if name=="queue" then queue else if name=="counter" then counter else if name=="map" then key_values else register
      start=plain(line)
    } else if what=="begin" {
      let client=parse_num(word(mut line))
      let key=plain(word(mut line))
      let n=begin(h,client,key,plain(line))
      assert(n+1==count_calls(h),"calls have wrong numbers")
    } else if what=="finish" {
      let n=parse_num(word(mut line))
      finish(h,n,plain(line))
    } else if what=="check" { tell(linearize(h,model,start,parse_num(line)))
    } else if what=="explain" {
      let budget=parse_num(word(mut line))
      tell_text(explain(h,model,start,budget,parse_num(line)))
    } else if what=="describe" { tell_text(describe(h,parse_num(line)))
    } else if what=="count" { print_num(count_calls(h))
    } else if what=="questions" { print_num(questions())
    } else { assert(false,"no such command") }
  }
}
"""

PLENTY = 10**12
MILLION = 10**6


# These give the state after a call or None if the service can't answer that. Without an answer (None), anything goes.
@lru_cache(None)
def register(state, call, reply):
    what, *texts = call.split("\t")
    if what == "get":
        good, after = state, state
    elif what == "put":
        good, after = "ok", texts[0]
    else:
        good, after = ("yes", texts[1]) if state == texts[0] else ("no", state)
    return after if reply in (None, good) else None


@lru_cache(None)
def queue(state, call, reply):
    if call == "take":
        good, after = state[:1] or "empty", state[1:]
    else:
        good, after = ("ok", state + call[4]) if len(state) < 3 else ("full", state)
    return after if reply in (None, good) else None


@lru_cache(None)
def counter(state, call, reply):
    return (str(int(state) + 1) if call.startswith("next") else state) if reply in (None, state) else None


def map_step(state, call):
    """Independent sequential spec. Each operation sees and returns one complete map."""
    fields = iter(state.split("\t") if state else ())
    values = dict(zip(fields, fields, strict=True))
    what, key, *args = call.split("\t")
    if what == "get2":
        return state, values.get(key, "") + "\t" + values.get(args[0], "")
    if what == "get":
        return state, values.get(key, "")
    if what == "cas" and values.get(key, "") != args[0]:
        return state, "no"
    if what == "put2":
        values[key], values[args[1]] = args[0], args[2]
    else:
        values[key] = args[-1]
    result = "\t".join(field for k, v in sorted(values.items()) if v for field in (k, v))
    return result, "yes" if what == "cas" else "ok"


@lru_cache(None)
def key_values(state, call, reply):
    result, right = map_step(state, call)
    return result if reply in (None, right) else None


class Service(NamedTuple):
    model: object
    start: str
    keys: list
    calls: list
    replies: dict  # what a call could say, right or wrong


VALUES = ["", "1", "2"]
SERVICES = {
    "register": Service(register, "", ["x", "y", "z"],
                        ["get"] * 5 + [f"put\t{value}" for value in "123"] + [f"cas\t{old}\t{new}" for old in VALUES for new in VALUES if old != new],
                        {"get": ["", "1", "2", "3"], "put": ["ok", "ok", "ok", "no"], "cas": ["yes", "no"]}),
    "queue": Service(queue, "", [""], ["add a", "add a2", "add b", "add c", "take", "take", "take", "take"], {"add": ["ok", "ok", "full"], "take": ["a", "b", "c", "empty"]}),
    "map": Service(key_values, "", ["map"],
                   ["get\tx", "put\ty\t", "put\tx\ta", "cas\tx\ta\tb", "cas\ty\t\ta", "get2\tx\ty", "get2\ty\tx",
                    "put2\tx\ta\ty\tb", "put2\ty\ta\tx\t", "put2\ty\tb\tz\tc", "get2\tz\tx"],
                   {"get": ["", "a", "b"], "put": ["ok", "no"], "cas": ["yes", "no"], "put2": ["ok", "no"],
                    "get2": ["\t", "\ta", "a\t", "a\tb", "b\tb"]}),
    "counter": Service(counter, "0", [""], ["next", "next 2", "look"], {"next": list("01234"), "look": list("01234")}),
}


class Call(NamedTuple):
    n: int
    client: int
    key: str
    call: str
    start: int
    end: float = math.inf  # the times are the numbers of the events
    reply: str = None


def history(text, service="register"):
    """Read calls such as "1a put 1; 1a = ok; 2b@y get". The number is the client, and a call without @ is about x or the only key."""
    calls, numbers = [], {}
    for time, step in enumerate(text.split("; ")):
        name, _, rest = step.partition(" ")
        name, _, key = name.partition("@")
        if rest.startswith("="):
            calls[numbers[name]] = calls[numbers[name]]._replace(end=time, reply=rest[2:])
        else:
            numbers[name] = len(calls)
            calls.append(Call(len(calls), int(re.match(r"\d+", name)[0]), key or SERVICES[service].keys[0],
                              rest.replace(" ", "\t") if service == "register" else rest, time))
    return calls


def commands(calls, *more, service="register", each=""):
    """What the player needs to build this history, with a command after each answer and some more at the end"""
    events = [(call.start, f"begin {call.client} {call.key} {call.call}") for call in calls]
    events += [(call.end, f"finish {call.n} {call.reply}{each}") for call in calls if call.reply is not None]
    return "\n".join([f"new {service} {SERVICES[service].start}", *(line for _, line in sorted(events)), *more]) + "\n"


def of_key(calls, key):
    return [call for call in calls if call.key == key]


def answered(calls):
    return sorted((call for call in calls if call.reply is not None), key=lambda call: call.end)


def explained(calls, model, start, cut):
    """Is there an order of these calls of one key that explains all answers up to the cut?

    Try every order in which a call never goes before one that had its answer when it started. After the cut,
    nobody knows the answers, so those calls can also be left out."""
    calls = [call for call in calls if call.start <= cut]
    needed = sum(1 << i for i, call in enumerate(calls) if call.end <= cut)
    before = [sum(1 << i for i, other in enumerate(calls) if other.end < call.start) for call in calls]
    seen = set()

    def search(done, state):
        if needed & ~done == 0:
            return True
        if (done, state) in seen:
            return False
        seen.add((done, state))
        for i, call in enumerate(calls):
            if not done >> i & 1 and not before[i] & ~done:
                after = model(state, call.call, call.reply if call.end <= cut else None)
                if after is not None and search(done | 1 << i, after):
                    return True
        return False

    return search(0, start)


def first_violation(calls, model, start):
    """Cut the history of one key off after each answer in turn, up to the first cut without an explanation."""
    return next((call for call in answered(calls) if not explained(calls, model, start, call.end)), None)


def truth(calls, model, start):
    """What linearize should say with enough budget"""
    wrong = [first_violation(of_key(calls, key), model, start) for key in {call.key for call in calls}]
    wrong = min(filter(None, wrong), key=lambda call: call.end, default=None)
    return f"violation {wrong.n}" if wrong else "fine"


def travel(calls, model, start, cut, often=()):
    """Everything that can be true up to this time: the number of events so far, the state, and the open calls that took effect, each with whether its answer will be right.

    This goes through the events one by one and only throws out a wrong answer when it comes. A call in often can take effect again and again without a trace.
    For each of these, the result has all that can be true just before it."""
    events = sorted(((time, call) for call in calls for time in (call.start, call.end) if time < cut), key=lambda event: event[0])
    now = {(0, start, frozenset()): []}
    everything, open_calls = dict(now), {}
    for i in range(len(events) + 1):
        fresh = list(now)
        while fresh:
            moment = fresh.pop()
            _, state, effects = moment
            done = {n for n, _ in effects}
            for n, one in open_calls.items():
                # A counter has no end of states, but no answer in the histories here is this large.
                if n not in done and not (n in often and state.isdigit() and int(state) > 30):
                    right = one.end > cut or model(state, one.call, one.reply) is not None
                    step = i, model(state, one.call, None), effects if n in often else effects | {(n, right)}
                    if step not in now:
                        now[step] = everything[step] = []
                        fresh.append(step)
                    everything[step].append(moment)
        if i < len(events):
            time, call = events[i]
            before, now = now, {}
            for moment in before:
                _, state, effects = moment
                if time == call.start or (call.n, True) in effects:
                    now.setdefault((i + 1, state, effects - {(call.n, True)}), []).append(moment)
            everything.update(now)
            open_calls.pop(call.n, None)
            if time == call.start:
                open_calls[call.n] = call
    return everything, now


def still_wrong(calls, model, start, wrong, loose=(), once=False):
    """Is there no explanation for this answer, even if these calls do what they like? They can take effect at any time, and as often as they like unless once is true."""
    fixed = [call for call in calls if call not in loose]
    free = [call._replace(start=-1, end=math.inf) for call in (loose if once else {call.call: call for call in loose}.values())]
    # Look a little further than this answer.
    return not travel([*free, *fixed], model, start, wrong.end + 0.5, () if once else {call.n for call in free})[1]


def possible(calls, model, start, wrong):
    """All states during this call that allow the other answers through its end."""
    others = [call for call in calls if call != wrong]
    # That's how many events there are before the start of this call.
    first = sum((call.start < wrong.start) + (call.end < wrong.start) for call in others)

    def leading(everything, good):
        """All that can lead to one of these"""
        good, fresh = set(good), list(good)
        while fresh:
            more = [moment for moment in everything[fresh.pop()] if moment not in good]
            good.update(more)
            fresh += more
        return good

    everything, last = travel(others, model, start, wrong.end)
    return {state for i, state, _ in leading(everything, last) if i >= first}


def right_answer(service, state, call):
    if service.model is key_values:
        return map_step(state, call)[1]
    return next(reply for reply in [state, state[:1], "ok", "no", "yes", "full", "empty"] if service.model(state, call, reply) is not None)


def change_answers(rng, name, calls, count):
    done = answered(calls)
    for call in rng.sample(done, min(count, len(done))):
        calls[call.n] = call._replace(reply=rng.choice(SERVICES[name].replies[re.match("[a-z]+[0-9]*", call.call)[0]]))


def random_history(rng, name="register", most=9, clients=4, keys=3, changes=(0, 0, 1, 1, 2, 99)):
    """A few clients call a simulated service. They can give up on a call, which may still take effect and get an answer.

    Then some of the answers change. The second result says that none did."""
    service = SERVICES[name]
    calls, states, waits, lost, effects, clock = [], {}, {}, [], {}, numbers_from()
    keys = rng.sample(service.keys, rng.randint(1, min(keys, len(service.keys))))
    clients, count = rng.randint(1, clients), rng.randint(1, most) * len(keys)
    patience, speed = rng.choice((1, 0.9, 0.7)), rng.choice((0.2, 0.5, 0.8))
    for _ in range(count * 40):
        client = rng.randrange(clients)
        if client not in waits:
            free = [key for key in keys if sum(call.key == key for call in calls) < most] if len(calls) < count else []
            if free:
                waits[client] = len(calls)
                calls.append(Call(len(calls), client, rng.choice(free), rng.choice(service.calls), next(clock)))
            elif rng.random() < 0.2:
                break
        elif rng.random() > patience:
            lost.append(waits.pop(client))
        for n in [waits.get(client), *lost]:
            if n is None or rng.random() > speed:
                continue
            call = calls[n]
            if n not in effects:
                state = states.get(call.key, service.start)
                states[call.key] = service.model(state, call.call, None)
                effects[n] = right_answer(service, state, call.call)
            elif n in waits.values() or rng.random() < 0.1:
                calls[n] = call._replace(end=next(clock), reply=effects[n])
                if n in lost:
                    lost.remove(n)
                else:
                    del waits[client]
    changes = rng.choice(changes)
    change_answers(rng, name, calls, changes)
    return calls, not changes


def long_history(rng, name, count, clients, values=50):
    """Clients that never rest and a service that works. The result also has the last state and the next time."""
    service, clock = SERVICES[name], numbers_from()
    calls, state, waits = [], service.start, {}
    while len(calls) < count or waits:
        client = rng.randrange(clients)
        if client in waits:
            n, reply = waits[client]
            if reply is None:
                waits[client][1] = right_answer(service, state, calls[n].call)
                state = service.model(state, calls[n].call, None)
            else:
                calls[n] = calls[n]._replace(end=next(clock), reply=reply)
                del waits[client]
        elif len(calls) < count:
            n = len(calls)
            call = rng.choice(["get", "get", f"put\t{n % values}", f"cas\t{rng.randrange(values)}\t{n % values}", f"cas\t{state}\t{n % values}"]) if name == "register" else rng.choice(service.calls)
            waits[client] = [n, None]
            calls.append(Call(n, client, service.keys[0], call, next(clock)))
    return calls, state, next(clock)


def play(player, text):
    """What the player prints. It must not stop with an error."""
    run = subprocess.run([player], input=text.encode(), capture_output=True, timeout=100)
    if run.returncode or run.stderr:
        raise AssertionError(f"{run.stderr.decode()}after {run.stdout.decode(errors='replace')[-300:]}")
    return run.stdout


def texts(output):
    """The texts of describe or explain"""
    while output:
        size, _, output = output.partition(b"\n")
        yield output[:int(size)].decode(errors="surrogateescape")
        output = output[int(size):]


def compare(job):
    """Check random histories. The result counts the cases and the violations and has the shortest history with a wrong outcome."""
    player, name, seed, count, most, grows = job
    rng = random.Random(f"{name} {seed}")
    service = SERVICES[name]
    cases, wants, violations = [], [], 0
    for _ in range(count):
        calls, honest = random_history(rng, name, most)
        want = truth(calls, service.model, service.start)
        assert want == "fine" or not honest, commands(calls, service=name)
        violations += want != "fine"
        if grows:
            # Check it after each answer too. From the wrong one on, all checks should say the same.
            ends = [call.end for call in answered(calls)]
            fine = ends.index(calls[int(want.split()[1])].end) if want != "fine" else len(ends)
            cases.append(commands(calls, f"check {PLENTY}", service=name, each=f"\ncheck {PLENTY}"))
            wants.append(["fine"] * fine + [want] * (len(ends) + 1 - fine))
        else:
            cases.append(commands(calls, f"check {PLENTY}", service=name))
            wants.append([want])
    found = iter(play(player, "".join(cases)).decode().splitlines())
    found = [list(islice(found, len(want))) for want in wants]
    wrong = [(len(case), f"{case}linearize says {got} and not {want}") for case, got, want in zip(cases, found, wants, strict=True) if got != want]
    return len(cases), violations, len(wrong), min(wrong, default=(0, ""))[1]


def compare_budgets(job):
    """Try all budgets up to one that is enough. The result counts the histories that need a budget, has the budgets that found a violation but not the first one, and then the first other problem."""
    player, name, seed, count, most = job
    rng = random.Random(f"budgets {name} {seed}")
    service, needy, limit, late = SERVICES[name], 0, 120, []
    for _ in range(count):
        calls, _ = random_history(rng, name, most)
        keys = sorted({call.key for call in calls})
        first = {key: first_violation(of_key(calls, key), service.model, service.start) for key in keys}
        budgets = [f"check {budget}" for budget in [*range(limit), PLENTY]]
        # The checks of each key on its own must agree with those of the whole history.
        parts = [calls, *(of_key(calls, key) for key in keys)]
        found = play(player, "".join(commands([call._replace(n=n) for n, call in enumerate(part)], *budgets, service=name) for part in parts)).decode().splitlines()
        needy += found[1].startswith("unknown")
        for i in range(1, len(parts)):
            # How far did it get with each budget?
            ends = [parts[i][int(said.split()[1])].end if said.startswith("unknown") else math.inf for said in found[i * (limit + 1):(i + 1) * (limit + 1)]]
            if ends != sorted(ends):
                return needy, late, f"{commands(calls, service=name)}a larger budget is worse for {keys[i - 1]}"
        for budget in range(limit + 1):
            results = []
            for part, said in zip(parts, found[budget::limit + 1], strict=True):
                what, _, n = said.partition(" ")
                call = part[int(n)] if n else None
                bad = call and first[call.key]
                if what == "fine":
                    good = not any(first[one.key] for one in part)
                elif what == "violation":
                    good = bad and call.end >= bad.end
                    if good and call != bad:
                        late.append(budget)
                else:
                    # All answers before this one are fine, and the largest budget is always enough.
                    good = call.reply is not None and (not bad or call.end <= bad.end) and budget < limit
                if not good:
                    return needy, late, f"{commands(calls, budgets[budget], service=name)}linearize says {said} about {part}, and the first violations are {first}"
                results.append((what, call))
            (whole, call), *alone = results
            kinds = [what for what, _ in alone]
            # A violation on any key counts more than Unknown on others, and the first call with Unknown counts more than later ones.
            if whole != next((what for what in ("violation", "unknown") if what in kinds), "fine"):
                return needy, late, f"{commands(calls, budgets[budget], service=name)}linearize says {whole}, but for each key alone {kinds}"
            if whole == "unknown" and call.end != min(one.end for what, one in alone if what == whole):
                return needy, late, f"{commands(calls, budgets[budget], service=name)}linearize says unknown {call.n}, but it can't judge an earlier answer of another key"
    return needy, late, ""


def show(text):
    """How a call, an answer or a key looks in a line"""
    return " ".join(part or '""' for part in re.sub(r"[\0-\x08\n-\x1f\x7f]", " ", text).split("\t"))


def short(text):
    return text if len(text) <= 40 else text[:40] + "..."


def draw(calls, until):
    """The diagram of these calls. Every start and every answer has a column."""
    times = sorted(time for call in calls for time in (call.start, call.end) if time <= until)
    digits = max(len(str(call.client)) for call in calls)
    names = [f"client {call.client:<{digits}}  {short(show(call.call))}" for call in calls]
    left, lines = max(map(len, names)) + 2, []
    for call, name in zip(calls, names):
        start = left + 3 * times.index(call.start)
        end = left + 3 * (times.index(call.end) if call.end <= until else len(times))
        if call.end > until:
            lines.append(name.ljust(start) + "|" + "-" * (end - start - 3) + "  no answer yet")
        else:
            lines.append((name.ljust(start) + "|" + "-" * (end - start - 1) + "|").ljust(left + 3 * len(times)) + short(show(call.reply)))
    return lines


def describe(call):
    return f"client {call.client} called {show(call.call)} on {show(call.key) if call.key else 'the service'} and got {show(call.reply)}"


def check_states(listed, calls, wrong, service):
    """Compare a list of states such as "1, 2 or 3" with the slow search. An empty one means that the list is missing.

    If the answer is right in one of these states, "another" is there instead of the list."""
    exact = possible(calls, service.model, service.start, wrong)
    fits = [state for state in exact if service.model(state, wrong.call, wrong.reply) is not None]
    assert (listed == "another") == bool(fits), f"the states are {exact}"
    if fits:
        return
    *names, last = re.split(", | or ", listed) if listed else [None]
    others = re.fullmatch(r"one of (\d+) others", last or "")
    names += [last] if last and not others else []
    count = len(names) + int(others[1] if others else 0)
    assert len(set(names)) == len(names) and count == len(exact), f"the states are {exact}"
    assert set(names) <= {show(short(state)) for state in exact}, f"the states are {exact}"
    assert len(names) == (4 if count > 5 else count), "this list has the wrong length"


def check_explanation(text, calls, wrong, service, small_budget=False):
    """Check all that an explanation says. Each call must have a client of its own. The result is the number of calls in the diagram and whether there is a list of states."""
    model, start = service.model, service.start
    calls = [call for call in of_key(calls, wrong.key) if call.start < wrong.end]
    head, gap, *lines = text.split("\n")
    name = show(wrong.key) if wrong.key else "the service"
    listed = re.fullmatch(re.escape(describe(wrong)) + f"(?:, but {re.escape(name)} could only be (.+)|, but then (another) answer would be wrong)?\\.", head)
    assert listed and not gap, head
    if listed[1] or listed[2] or not small_budget:
        check_states(listed[1] or listed[2], calls, wrong, service)
    # Nothing in the diagram may be missing or in the wrong place.
    clients = [int(line.split()[1]) for line in lines if line.startswith("client ")]
    shown = [call for call in calls if call.client in clients]
    others = [call for call in calls if call.client not in clients]
    unsure = "Some of the calls above may not matter either. The budget was too small to find out."
    want = draw(shown, wrong.end)
    if others or unsure in lines:
        want += ["", *([f"{len(others)} other calls on {name} don't explain this answer, no matter when they took effect."] if len(others) > 1 else
                       [f"1 other call on {name} doesn't explain this answer, no matter when it took effect."] if others else [])]
    assert lines == [*want, *([unsure] if unsure in lines and small_budget else []), ""], "\n".join(["the diagram should be", *want])
    # The calls in it are enough. If others can lead to any number of states or the budget is small, each of them may count only once.
    endless = [call for call in others if call.call.startswith("next")]
    assert wrong in shown and still_wrong(calls, model, start, wrong, others, bool(endless or small_budget)), "these calls allow an explanation"
    if unsure not in lines:
        first = first_violation(calls, model, start) == wrong
        for call in shown:
            if call != wrong or first:
                assert not still_wrong(calls, model, start, wrong, [*others, call], call.call.startswith("next") and not small_budget), f"the call of client {call.client} doesn't matter"
    return len(shown), listed[1] is not None


def compare_explanations(job):
    """Check the explanations of random answers. The result has what check_explanation says about each one and the shortest history with a problem."""
    player, name, seed, count, most, budget = job
    rng = random.Random(f"explain {name} {seed}")
    service, cases = SERVICES[name], []
    while len(cases) < count:
        if most < 10:
            calls = random_history(rng, name, most, keys=2)[0]
        else:
            # Longer ones need more calls to explain an answer.
            calls = long_history(rng, name, rng.randrange(10, most), 3, 3)[0]
            change_answers(rng, name, calls, 1)
        # Each call has its own client here, with one to three digits.
        calls = [call._replace(client=10 ** (call.n % 3) + call.n) for call in calls]
        want = truth(calls, service.model, service.start)
        bad = None if want == "fine" else calls[int(want.split()[1])]
        if not bad:
            continue
        # Many of these answers are always wrong. Take more of those that are only wrong because of others.
        some = of_key(calls, bad.key)
        if rng.random() < 0.1 or not still_wrong(some, service.model, service.start, bad, [call for call in some if call != bad]):
            # Sometimes ask about a different answer.
            cases.append((calls, rng.choice(answered(calls)) if rng.random() < 0.1 else bad))
    counts, wrong = [], []

    def ask(some):
        return play(player, "".join(commands(calls, f"explain {budget or PLENTY} {bad.n}", service=name) for calls, bad in some))

    try:
        found = list(texts(ask(cases)))
    except AssertionError:
        # One of these stops the player. Find the shortest.
        for case in sorted(cases, key=lambda case: len(case[0])):
            try:
                ask([case])
            except AssertionError as error:
                return counts, f"{commands(case[0], f'explain {budget or PLENTY} {case[1].n}', service=name)}{error}"
        raise
    for (calls, bad), text in zip(cases, found, strict=True):
        if budget and text == describe(bad) + ", and the budget is too small to explain this.\n":
            continue
        try:
            if not still_wrong(of_key(calls, bad.key), service.model, service.start, bad):
                assert text == describe(bad) + ", and nothing is wrong up to there.\n", text
            else:
                counts.append(check_explanation(text, calls, bad, service, bool(budget)))
        except (AssertionError, IndexError, ValueError) as error:
            wrong.append((len(calls), f"{commands(calls, f'explain {budget or PLENTY} {bad.n}', service=name)}{text}{error!r}"))
    return counts, min(wrong, default=(0, ""))[1]


class LinearizeTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.work = Path(cls.enterClassContext(tempfile.TemporaryDirectory(prefix="slop linearize "))).resolve()
        cls.player, source = cls.work / "player", cls.work / "player.slop"
        source.write_text(PLAYER)
        run = subprocess.run([SLOPC, "--no-verify", "--file", source, "--root", cls.work, "--std-root", ROOT / "std"], capture_output=True, text=True)
        if run.returncode:
            raise AssertionError(run.stderr)
        # A model can't count its questions, so do this in the C code.
        code, models = re.subn(r"(\nSL_LOCAL \w+ slop_body_\d+_(?:register|queue|counter|key_values)\(.*\) \{\n)", r"\1asked++;\n", run.stdout)
        code, answers = re.subn(r"(\nSL_LOCAL \w+ slop_body_\d+_questions\(.*\) \{\n)", r"\1size_t before = asked;\nasked = 0;\nreturn before;\n", code)
        if (models, answers) != (len(SERVICES), 1):
            raise AssertionError("the C code of a function looks different now")
        source.with_suffix(".c").write_text(code.replace("\nSL_LOCAL", "\nstatic size_t asked;\nSL_LOCAL", 1))
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-O2", "-pthread", "-I", ROOT / "bootstrap", source.with_suffix(".c"), "-lm", "-o", cls.player], check=True)
        cls.pool = cls.enterClassContext(ProcessPoolExecutor(4))
        cls.threads = cls.enterClassContext(ThreadPoolExecutor(4))

    def outcome(self, calls, budget=PLENTY, **options):
        return play(self.player, commands(calls, f"check {budget}", **options)).decode().rstrip("\n")

    def expect(self, text, wrong=None, service="register"):
        """Compare the checker and the search with what this history should give: the call that is wrong, or None."""
        calls = history(text, service)
        names = list(dict.fromkeys(re.findall(r"(?:^|; )(\w+)", text)))
        want = "fine" if wrong is None else f"violation {names.index(wrong)}"
        with self.subTest(text):
            self.assertEqual(truth(calls, SERVICES[service].model, SERVICES[service].start), want, "this is the slow search")
            self.assertEqual(self.outcome(calls, service=service), want)

    def stops(self, message, *lines):
        run = subprocess.run([self.player], input="\n".join(lines).encode() + b"\n", capture_output=True, timeout=30)
        with self.subTest(lines):
            self.assertEqual((run.returncode, run.stderr.decode()), (2, f"Slop runtime error: {message}\n"))

    def explanation(self, text, wrong, service="register", budget=PLENTY):
        text, = texts(play(self.player, commands(history(text, service), f"explain {budget} {wrong}", service=service)))
        return text

    def test_the_slow_searches_agree(self):
        """Both read the definition in their own way, one with orders and the other with states."""
        rng, seen = random.Random("both"), {True: 0, False: 0}
        for _ in range(1500):
            name = rng.choice(list(SERVICES))
            service = SERVICES[name]
            calls = random_history(rng, name, 6, keys=1)[0]
            for call in answered(calls):
                fine = explained(calls, service.model, service.start, call.end)
                self.assertEqual(fine, not still_wrong(calls, service.model, service.start, call), commands(calls, service=name))
                seen[fine] += 1
                if not fine:
                    break
        self.assertGreater(min(seen.values()), 400)

        def wrong(text, last, *loose, once=False, service="register"):
            calls = history(text, service)
            return still_wrong(calls, SERVICES[service].model, SERVICES[service].start, calls[last], [calls[i] for i in loose], once)

        # The one with states also knows calls that take effect whenever they like. Without the order of these writes, the last read is fine.
        text = "1a put 1; 1a = ok; 2b put 2; 1c get; 1c = 1; 2b = ok; 1d get; 1d = 1"
        self.assertEqual([wrong(text, 3, *loose) for loose in ((), (0,), (1,), (2,), (3,), (0, 2))], [True, False, False, True, False, False])
        # This needs the first write twice.
        text = "1a put 1; 1a = ok; 1b get; 1b = 1; 1c put 2; 1c = ok; 1d get; 1d = 2; 1e get; 1e = 1"
        self.assertEqual([wrong(text, 4, 0, once=once) for once in (False, True)], [False, True])
        # Someone who guesses the last answer can see all of these, but only the last one is there after an answer that depends on it.
        calls = history("1a put 1; 2b put 2; 1a = ok; 2b = ok; 3c get; 4d get; 4d = 2; 3c = 9")
        self.assertEqual(possible(calls, register, "", calls[2]), {"2"})
        calls = history("1a put 1; 2b get; 1a = ok; 1c put 2; 1c = ok; 1d put 3; 2b = 9; 1d = ok; 1e put 4")
        self.assertEqual(possible(calls, register, "", calls[1]), {"", "1", "2", "3"})
        # To show up again after the 2, the first write would have to take effect twice.
        calls = history("1a put 1; 2b get; 2b = 1; 2c put 2; 3d get; 2c = ok; 2e get; 2e = 2; 2f put 3; 2f = ok; 3d = 9")
        self.assertEqual(possible(calls, register, "", calls[3]), {"1", "2", "3"})

    def test_known_cases(self):
        # A stale read
        self.expect("1a put 1; 1a = ok; 2b get; 2b = ", "2b")
        self.expect("1a put 1; 1a = ok; 2b get; 2b = 1")
        # Two readers see a write and then the text before it.
        self.expect("1a put 1; 2b get; 2b = 1; 3c get; 3c = ; 1a = ok", "3c")
        self.expect("1a put 1; 2b get; 2b = ; 3c get; 3c = 1; 1a = ok")
        self.expect("1a put 1; 2b get; 3c get; 2b = 1; 3c = ; 1a = ok")
        # Each client alone sees nothing wrong, so this is sequentially consistent.
        self.expect("1a put 1; 1a = ok; 2b put 2; 2b = ok; 1c get; 1c = 1", "1c")
        # Two clients change the same text, and one update is lost.
        self.expect("1a cas  1; 2b cas  2; 1a = yes; 2b = yes", "2b")
        self.expect("1a cas  1; 2b cas  2; 1a = yes; 2b = no")
        self.expect("1a cas  1; 2b cas 1 2; 1a = yes; 2b = yes")
        # The text is A again, so cas can't know that it was B.
        self.expect("1a put A; 1a = ok; 1b cas A C; 2c put B; 2c = ok; 2d put A; 2d = ok; 1b = yes; 2e get; 2e = C")
        self.expect("1a cas A C; 2b put A; 2b = ok; 2c put B; 2c = ok; 2d put A; 2d = ok; 2e get; 2e = A; 1a = yes")
        # A cas that should have worked
        self.expect("1a put 1; 1a = ok; 2b cas 1 2; 2b = no", "2b")
        self.expect("1a put 1; 2b cas 1 2; 1a = ok; 2b = no")
        self.expect("1a cas  ; 1a = no", "1a")
        # A write without an answer can show up much later or never.
        late = "1a put 1; 2b get; 2b = ; 2c put 2; 2c = ok; 2d get; 2d = 2; 2e get; 2e = 1"
        self.expect(late)
        self.expect(late.replace("2e = 1", "2e = 2"))
        # It can't come, go and come back.
        self.expect(late + "; 2f put 3; 2f = ok; 2g get; 2g = 1", "2g")
        self.expect(late + "; 2f get; 2f = 2", "2f")
        self.expect("1a put 1; 2b get; 2b = 1; 2c get; 2c = ", "2c")
        # A text from the future
        self.expect("1a get; 1a = 1; 2b put 1; 2b = ok", "1a")
        self.expect("1a get; 2b put 1; 1a = 1; 2b = ok")
        # Two calls at the same time can go either way, but only one way.
        both = "1a put 1; 2b put 2; 1a = ok; 2b = ok; 3c get; 3c = "
        self.expect(both + "1")
        self.expect(both + "2")
        self.expect(both + "1; 3d get; 3d = 2", "3d")
        self.expect(both, "3c")
        # A service that does one write twice
        self.expect("1a put 1; 2b get; 2b = 1; 2c put 2; 2c = ok; 3d get; 3d = 1; 1a = ok", "3d")
        self.expect("1a put 1; 1b put 1; 2b get; 2b = 1; 2c put 2; 2c = ok; 3d get; 3d = 1; 1a = ok; 1b = ok")
        self.expect("1a put 1; 2b get; 2b = 1; 2c put 2; 2c = ok; 1b put 1; 3d get; 3d = 1; 1a = ok; 1b = ok")
        # Equal writes without an answer can each show up once.
        twice = "1z put 9; 1a put 1; 1b put 1; 2b get; 2b = 1; 2c put 2; 2c = ok; 3d get; 3d = 1"
        self.expect(twice)
        self.expect(twice + "; 2e put 2; 2e = ok; 3f get; 3f = 1", "3f")
        # Two ways lead to the first 1. Only one of them keeps the call that the last read needs.
        for other, value in (("cas  1", 1), ("put 2", 2)):
            for lost in (f"1a put 1; 2b {other}", f"2b {other}; 1a put 1"):
                self.expect(f"{lost}; 3c get; 3c = 1; 3d put 3; 3d = ok; 3e get; 3e = {value}")

    def test_an_answer_that_contradicts_an_earlier_one(self):
        """Up to the answer of 2b, all is fine. So the later answer has no explanation, even though 2b saw the call before that."""
        self.expect("1a cas  1; 2b get; 2b = 1", None)
        self.expect("1a cas  1; 2b get; 2b = 1; 1a = yes", None)
        self.expect("1a cas  1; 2b get; 2b = 1; 1a = no", "1a")
        self.expect("1a put 1; 2b get; 2b = 1; 1a = no", "1a")
        self.expect("1a add a; 2b take; 2b = a; 3c take; 3c = empty; 1a = full", "1a", "queue")
        # The same with a lot of other calls before and after that
        before, after = ("; ".join(f"3{name}{i} put {i}; 3{name}{i} = ok" for i in range(1000)) for name in "cd")
        self.assertEqual(self.outcome(history(f"{before}; 1a put z; 2b get; 2b = z; 1a = no; {after}")), "violation 1000")

    def test_keys(self):
        self.expect("1a@x put 1; 1a = ok; 2b@y get; 2b = ; 2c@x get; 2c = 1")
        # The first answer that is wrong counts, whichever call began first.
        self.expect("1a@x get; 2b@y get; 2b = 1; 1a = 1", "2b")
        self.expect("1a@x get; 2b@y get; 1a = 1; 2b = 1", "1a")
        # A call without an answer on one key doesn't matter for the others.
        self.expect("1a@x put 1; 1b@y put 1; 1b = ok; 1c@y get; 1c = ", "1c")
        # A key with a violation counts more than one that needs a larger budget, even if that one comes first.
        crowd = "; ".join(f"{i}a@x put {i}" for i in range(1, 9)) + "; 9b@x get; 9b = 9"
        calls = history(crowd + "; 1c@y get; 1c = 1; 2d@z get; 2d = 1")
        self.assertEqual([self.outcome(calls, budget) for budget in (0, 10, PLENTY)], ["unknown 8", "violation 9", "violation 8"])

    def test_atomic_swaps_in_a_map(self):
        """Two swaps compete on x. The snapshot still has to see the unrelated y."""
        for a, b, value, want in (("yes", "yes", "B", "violation 2"), ("no", "no", "A", "violation 2"),
                                  ("no", "yes", "C", "fine"), ("yes", "no", "B", "fine"),
                                  ("yes", "no", "C", "violation 3"), (None, "no", "B", "fine")):
            calls = [Call(0, 0, "map", "put2\tx\tA\ty\tY", 0, 1, "ok"),
                     Call(1, 1, "map", "cas\tx\tA\tB", 2, 4 if a else math.inf, a),
                     Call(2, 2, "map", "cas\tx\tA\tC", 3, 5, b),
                     Call(3, 3, "map", "get2\ty\tx", 6, 7, f"Y\t{value}")]
            self.assertEqual(truth(calls, key_values, ""), want)
            self.assertEqual(self.outcome(calls, service="map"), want)

    def test_a_pair_has_one_order(self):
        # Either complete state is possible. A mixture would put the read both before and after the write.
        for result in ("a\tb", "c\td", "a\td", "c\tb", "a", "a\tb\t"):
            calls = [Call(0, 1, "map", "put2\ty\tb\tx\ta", 0, 1, "ok"), Call(1, 1, "map", "put2\tx\tc\ty\td", 2, 4, "ok"),
                     Call(2, 2, "map", "get2\tx\ty", 3, 5, result)]
            want = "fine" if result in ("a\tb", "c\td") else "violation 2"
            self.assertEqual(self.outcome(calls, service="map"), want)
            self.assertEqual(self.outcome(calls, budget=0, service="map"), "unknown 0")
            if want != "fine":
                report, = texts(play(self.player, commands(calls, "explain 10000 2", service="map")))
                self.assertIn("but map could only be x a y b or x c y d.", report)
        # An unanswered write can take effect once. A successful swap may then delete just one key.
        commands_in_order = ["begin 0 map put2\tz\t3\tx\t1", "begin 1 map get2\tx\tz", "finish 1 1\t3",
                             "begin 2 map cas\tx\t1\t", "finish 2 yes", "begin 1 map get2\tz\tx", "finish 3 3\t",
                             "check 1000", "begin 1 map get\tx", "finish 4 1", "check 1000"]
        self.assertEqual(play(self.player, "new map\n" + "\n".join(commands_in_order) + "\n"), b"fine\nviolation 4\n")
        for op in ("put2\tx\ta\tx\tb", "get2\tx\tx", "get2\tx\t"):
            self.stops("expected two different keys", "new map", f"begin 1 map {op}", "finish 0 ok", "check 10")
        for op in ("put2\tx\ta\ty", "get2\tx", "get\t", "put\tx\ta\tb", "cas\tx\tb"):
            self.stops("invalid key-value call", "new map", f"begin 1 map {op}", "finish 0 ok", "check 10")

    def compare_all(self, jobs):
        """Run these jobs side by side and add up what they counted."""
        cases = violations = wrong = 0
        shortest = []
        for more, bad, failed, text in self.pool.map(compare, jobs):
            cases, violations, wrong = cases + more, violations + bad, wrong + failed
            shortest += [text] if text else []
        self.assertFalse(wrong, f"{wrong} of {cases} are wrong. This is the shortest:\n{min(shortest, key=len, default='')}")
        return cases, violations

    def test_random_histories(self):
        cases, violations = self.compare_all([(self.player, "register", seed, 1000, 9, False) for seed in range(20)])
        self.assertEqual(cases, 20000)
        self.assertTrue(cases * 0.25 < violations < cases * 0.75, violations)

    def test_histories_that_grow(self):
        cases, violations = self.compare_all([(self.player, name, seed, 400, 7, True) for name in SERVICES for seed in range(4)])
        self.assertTrue(cases * 0.25 < violations < cases * 0.75, violations)

    def test_other_services(self):
        """Any function from a state to the next one will do."""
        for name in ("queue", "counter", "map"):
            cases, violations = self.compare_all([(self.player, name, seed, 750, 8, False) for seed in range(4)])
            self.assertTrue(cases * 0.25 < violations < cases * 0.75, violations)
        self.expect("1a add a; 1a = ok; 1b add b; 2c take; 1b = ok; 2c = a; 2d take; 2d = b; 2e take; 2e = empty", None, "queue")
        self.expect("1a add a; 1a = ok; 1b add b; 1b = ok; 2c take; 2c = b", "2c", "queue")
        self.expect("1a add a; 2b take; 3c take; 2b = a; 3c = a; 1a = ok", "3c", "queue")
        self.expect("1a next; 2b next; 1a = 1; 2b = 0; 1c look; 1c = 2", None, "counter")
        self.expect("1a next; 2b next; 1a = 1; 2b = 1", "2b", "counter")
        # This next with a 10 is not the same as next1 with a 0.
        self.expect("1a next; 2b next1; " + "; ".join(f"3c{i} next; 3c{i} = {i}" for i in range(1, 10)) + "; 1a = 10; 2b = 0", None, "counter")

    def test_budgets(self):
        """With a budget that is too small, the answer is Unknown, and what it says about the calls before that is true."""
        needy, late = 0, []
        for some, more, wrong in self.pool.map(compare_budgets, [(self.player, name, seed, 40, 7) for name in SERVICES for seed in range(4)]):
            self.assertEqual(wrong, "")
            needy += some
            late += more
        self.assertGreater(needy, 300)
        # Without other calls at the same time, each call needs one step. Each key has a budget of its own.
        for key in ("x", "y"):
            calls = history(f"1a put 1; 1a = ok; 2b@{key} put 1; 2b = ok; 1c cas 1 2; 1c = yes; 2d@{key} get; 2d = {'2' if key == 'x' else '1'}")
            want = ["unknown 0", "unknown 1", "unknown 2", "unknown 3", "fine"] if key == "x" else ["unknown 0", "unknown 2", "fine", "fine", "fine"]
            self.assertEqual([self.outcome(calls, budget) for budget in range(5)], want)
        # A budget can be just enough to find a violation, but not the first one.
        self.assertIn(max(late), range(3, 120))
        # Two overlapping increments cannot both see 1. Two steps suffice to find which answer conflicts.
        calls = history("0a next; 2b look; 1c next; 1c = 1; 0a = 1; 2b = 1", "counter")
        self.assertEqual(self.outcome(calls, 2, service="counter"), "violation 0")

    def test_questions(self):
        """Each question to the model is a step, so there are never more than the budget allows. The search for the first wrong answer looks at the history up to 7 times."""
        rng, cases, budgets = random.Random("questions"), [], (0, 1, 2, 3, 5, 10, 20, 50, 100, 1000)
        for i in range(1000):
            name = list(SERVICES)[i % len(SERVICES)]
            cases.append(commands(random_history(rng, name, keys=1)[0], *(f"check {budget}\nquestions" for budget in budgets), service=name))
        found = play(self.player, "".join(cases)).decode().splitlines()
        many = {"fine": [], "unknown": [], "violation": []}
        for i, (said, count) in enumerate(zip(found[::2], found[1::2], strict=True)):
            budget = budgets[i % len(budgets)]
            what = said.split()[0]
            many[what].append((int(count) - budget * (8 if what == "violation" else 1), f"{cases[i // len(budgets)].partition('check')[0]}check {budget}\nlinearize says {said} after {count} questions"))
        for what, counts in many.items():
            with self.subTest(what):
                self.assertGreater(len(counts), 1000)
                over = [text for more, text in counts if more > 0]
                self.assertFalse(len(over), f"{len(over)} of {len(counts)} are over the budget. This is the shortest:\n{min(over, key=len, default='')}")

    def test_explanations(self):
        """The calls in the diagram are enough for a violation, all of them matter and the text around it is true."""
        jobs = [("register", 300, 8, 0)] * 5 + [("queue", 150, 6, 0)] * 4 + [("map", 100, 6, 0)] * 2 + [("counter", 50, 7, 0)] * 2
        jobs += [("register", 100, 28, 0), ("queue", 100, 28, 0), ("counter", 10, 16, 0)]
        # With a small budget, it can have more calls than it needs.
        jobs += [("register", 200, 8, 30 << i) for i in range(4)] + [("queue", 100, 7, 50 << i) for i in range(3)] + [("counter", 50, 7, 50 << 3 * i) for i in range(3)]
        found = []
        for some, wrong in self.pool.map(compare_explanations, [(self.player, name, seed, *more) for seed, (name, *more) in enumerate(jobs)]):
            self.assertEqual(wrong, "")
            found += some
        self.assertGreater(len(found), 2700)
        self.assertGreater(sum(size > 2 for size, _ in found), 300)
        self.assertGreater(sum(size > 5 for size, _ in found), 10)
        self.assertGreater(sum(listed for _, listed in found), 2200)

    def test_whole_explanations(self):
        self.assertEqual(self.explanation("1a put 1; 1a = ok; 2b put 2; 1c get; 1c = 1; 2b = ok; 1d get; 1d = 1", 3), """\
client 1 called get on x and got 1, but x could only be 2.

client 1  put 1  |--|              ok
client 2  put 2        |--|        ok
client 1  get                |--|  1

1 other call on x doesn't explain this answer, no matter when it took effect.
""")
        # The call without an answer can take effect once, but not twice. Its answer comes too late to be in here.
        text = "1a put 1; 2b put 2; 2b = ok; 1c get; 1c = 1; 2d put 3; 2d = ok; 11e get; 11e = 1; 5f put 7; 5f = ok; 1a = ok"
        self.assertEqual(self.explanation(text, 4), """\
client 11 called get on x and got 1, but x could only be 3.

client 1   put 1  |------------------  no answer yet
client 1   get       |--|              1
client 2   put 3           |--|        ok
client 11  get                   |--|  1

1 other call on x doesn't explain this answer, no matter when it took effect.
""")
        self.assertEqual(self.explanation(text, 3), "client 2 called put 3 on x and got ok, and nothing is wrong up to there.\n")
        self.assertEqual(self.explanation(text, 4, budget=3), "client 11 called get on x and got 1, and the budget is too small to explain this.\n")
        self.assertEqual(self.explanation("1a@y get; 1b@x put 1; 1a = 1", 0), """\
client 1 called get on y and got 1, but y could only be "".

client 1  get  |--|  1
""")
        # All of the others can be right only if the first call has an effect.
        self.assertEqual(self.explanation("1a cas  1; 2b get; 2b = 1; 1a = no", 0), """\
client 1 called cas "" 1 on x and got no.

client 1  cas "" 1  |--|  no

1 other call on x doesn't explain this answer, no matter when it took effect.
""")
        # Either of these answers is right without the other one.
        self.assertEqual(self.explanation("1a next; 2b next; 1a = 0; 2b = 0", 1, "counter"), """\
client 2 called next on the service and got 0, but then another answer would be wrong.

client 1  next  |-----|     0
client 2  next     |-----|  0
""")
        # Without the first call, next could give any number.
        for budget in (2, 1000, PLENTY):
            self.assertEqual(self.explanation("1a next; 1a = 0; 2b next; 2b = 0", 1, "counter", budget), """\
client 2 called next on the service and got 0, but the service could only be 1.

client 1  next  |--|        0
client 2  next        |--|  0
""")
        self.assertEqual(self.explanation("1a next; 1a = 0; 2b next; 2b = 0", 1, "counter", 1), "client 2 called next on the service and got 0, and the budget is too small to explain this.\n")
        # This budget can't tell whether the first call matters.
        self.assertEqual(self.explanation("1a next; 1a = 0; 2b look; 2b = 2", 1, "counter", 2), """\
client 2 called look on the service and got 2, but the service could only be 1.

client 1  next  |--|        0
client 2  look        |--|  2

Some of the calls above may not matter either. The budget was too small to find out.
""")
        # It can be too small for a try with both other calls, as long as it is enough for each of them.
        self.assertNotIn("Some of the calls", self.explanation("1a add a; 1a = ok; 1b add b; 2c add a; 2c = full; 1b = ok", 2, "queue", 10))
        self.assertEqual(self.explanation("1a next; 2b next 2; 2b = 0; 1a = 2", 0, "counter", 1000), """\
client 1 called next on the service and got 2, but the service could only be 0 or 1.

client 1  next  |--|  2

1 other call on the service doesn't explain this answer, no matter when it took effect.
""")

    def states(self, text, wrong, **options):
        """The states that an explanation lists"""
        head = self.explanation(text, wrong, **options).split("\n")[0]
        return head.partition(" could only be ")[2]

    def test_possible_states(self):
        """The list has all states during the call that agree with the other answers."""
        # A write that ends or starts during the wrong call
        self.assertEqual(self.states("1a put 1; 2b get; 1a = ok; 1c put 2; 1c = ok; 2b = 9", 1), '"", 1 or 2.')
        self.assertEqual(self.states("1a put 1; 1a = ok; 2b get; 1c put 2; 2b = 9; 1c = ok; 1d put 3", 1), "1 or 2.")
        # Another answer rules out one order of the two writes, whether it comes before the wrong call or during it.
        both = "1a put 1; 2b put 2; 1a = ok; 2b = ok; "
        self.assertEqual(set(re.split(r" or |\.", self.states(both + "3c get; 3c = 9", 2))), {"1", "2", ""})
        self.assertEqual(self.states(both + "4d get; 4d = 1; 3c get; 3c = 9", 3), "1.")
        self.assertEqual(self.states(both + "3c get; 4d get; 4d = 2; 3c = 9", 2), "2.")
        # This doesn't count anymore.
        self.assertEqual(set(re.split(r" or |\.", self.states(both + "3c get; 4d get; 3c = 9; 4d = 2", 2))), {"1", "2", ""})
        # Many orders of these calls lead to the same states.
        text = "5a add a; 0b add a; 5a = ok; 2c take; 3d take; 2e take; 4f add a; 4g add c; 0h take; 2e = empty; 4g = z"
        self.assertEqual(set(re.split(r", | or |\.", self.states(text, 6, service="queue"))), {"a", "aa", '""', "aaa", ""})
        # Only one call adds a. In bca or cba, the other take would need a second a.
        text = "0a take; 3b add b; 2c add a; 1d take; 2e add c; 0f take; 1d = a; 0a = z"
        calls = history(text, "queue")
        self.assertEqual(len(possible(calls, queue, "", calls[0])), 14)
        check_states(self.states(text, 0, service="queue").removesuffix("."), calls, calls[0], SERVICES["queue"])
        # Both swaps need the one pending write of 1. The read cannot see 2.
        text = "0a get; 1b put 1; 2c cas 1 2; 2d cas 2 ; 3e cas 1 3; 3e = yes; 0a = 2"
        self.assertEqual(set(re.split(r", | or ", self.states(text, 0).removesuffix("."))), {'""', "1", "3"})
        # Enough steps to prove a conflict, too few to list the states.
        text = "0a get; 1b put 1; 2b put 2; 3b put 3; 4c get; 4c = 1; 0a = 9"
        self.assertEqual(self.explanation(text, 0, budget=35).splitlines()[0], "client 0 called get on x and got 9.")
        # A list of many states has an end.
        for count, states in ((4, '"", 1, 2, 3 or 4.'), (5, '"", 1, 2, 3 or one of 2 others.'), (12, '"", 1, 2, 3 or one of 9 others.')):
            crowd = "; ".join(f"{i}a put {i}" for i in range(1, count + 1)) + "; 20b get; 20b = z"
            self.assertEqual(self.states(crowd, count), states)

    def test_a_history_without_calls(self):
        self.assertEqual(play(self.player, "new register\ncount\ncheck 0\ncheck 9\n"), b"0\nfine\nfine\n")
        # Without an answer, nothing can be wrong.
        self.assertEqual(self.outcome(history("1a get; 2b put 1; 3c@y cas 1 2"), 0), "fine")

    def test_many_calls_without_an_answer(self):
        """Any of these writes can still show up, but only once. The slow searches can't do this."""
        for count in (63, 64, 65, 130):
            crowd = "; ".join(f"{i}a put {i}" for i in range(count))
            text = f"{crowd}; 200b get; 200b = {count - 1}; 200c get; 200c = 3; 200d get; 200d = 5"
            self.assertEqual(self.outcome(history(text)), "fine")
            text += f"; 200e get; 200e = {count - 1}"
            self.assertEqual(self.outcome(history(text)), f"violation {count + 3}")
            *head, last = self.explanation(text, count + 3).splitlines()
            # One read of another text is enough to show that the first one was gone.
            self.assertEqual(last, f"{count} other calls on x don't explain this answer, no matter when they took effect.")
            self.assertEqual([re.split("  +", line)[:2] for line in head[2:-1]], [[f"client {count - 1}", f"put {count - 1}"], *[["client 200", "get"]] * 3])

    def test_always_the_same(self):
        rng = random.Random("same")
        text = "".join(commands(random_history(rng)[0], "check 9", "check 99", "describe 0", "count") for _ in range(500))
        first = play(self.player, text)
        self.assertEqual(play(self.player, text), first)
        # Earlier histories in the same program don't matter either.
        self.assertEqual(play(self.player, text + text), first + first)

    def test_odd_texts(self):
        lines = ["new register %01", "begin 1 a%0Ab%1Bc%00 put\t%0D%7F\u00e9 %25", "describe 0", "finish 0 a%0A%08b", "describe 0", "begin 2 a%0Ab%1Bc%00 cas\t\t", "describe 1", f"explain {PLENTY} 0",
                 "begin 3  put\t", "finish 2 ", "describe 2", "begin 4 a%09 get", "finish 3 %09%09x", "describe 3"]
        found = list(texts(play(self.player, "\n".join(lines) + "\n")))
        self.assertEqual(found, [
            "client 1 called put   \u00e9 % on a b c  and got no answer",
            "client 1 called put   \u00e9 % on a b c  and got a  b",
            'client 2 called cas "" "" on a b c  and got no answer',
            "client 1 called put   \u00e9 % on a b c  and got a  b, but a b c  could only be  .\n\nclient 1  put   \u00e9 %  |--|  a  b\n",
            'client 3 called put "" on the service and got ""',
            'client 4 called get on a "" and got "" "" x',
        ])
        # All bytes, one at a time. A tab would make a different call.
        lines = [f"begin 1 k%{code:02X} put\t%{code if code != 9 else 1:02X}\nfinish {code} %{code:02X}\ndescribe {code}\nexplain {PLENTY} {code}\n" for code in range(256)]
        found = play(self.player, "new register\n" + "".join(lines))
        self.assertEqual(set(found) & {*range(32), 127}, {10})
        self.assertEqual([text.count("\n") for text in texts(found)], [0, 3] * 256)

    def test_long_texts(self):
        """40 letters are the limit in a diagram, however many bytes they have. The line about a call has all of them."""
        for size in (35, 36, 37, 40, 41):
            old, new = (letters * 11 for letters in ("\u00e4\u20ac\U0001f600b", "\U0001f600b\u00e4\u20ac"))
            calls = history(f"1a put {old[:size]}; 1a = ok; 20b put {new[:size]}; 20b = ok; 300c get; 300c = {old[:size]}")
            text, = texts(play(self.player, commands(calls, f"explain {PLENTY} 2")))
            self.assertEqual(check_explanation(text, calls, calls[2], SERVICES["register"]), (3, True))
            head, _, first, *_ = text.split("\n")
            self.assertEqual(head, f"client 300 called get on x and got {old[:size]}, but x could only be {new[:40]}{'...' * (size > 40)}." if size > 39 else
                             f"client 300 called get on x and got {old[:size]}, but x could only be {new[:size]}.")
            self.assertTrue(first.startswith(f"client 1    put {old[:min(size, 36)]}{'...' * (size > 36)}  |--|  "), first)
        # The quotes of an empty part count too.
        text = self.explanation(f"1a cas  {'n' * 34}; 1a = \t{'z' * 38}", 0)
        self.assertEqual(text.split("\n")[2:], [f'client 1  cas "" {"n" * 33}...  |--|  "" {"z" * 37}...', ""])

    def test_many_calls_that_matter(self):
        """Only the last 30 are in the diagram."""
        def cycles(count):
            return "; ".join(f"3p{i} put a; 3p{i} = ok; 4c{i} cas a c; 4c{i} = yes" for i in range(count))

        # The first call never got an answer. It could write the z after any of the puts if just one of them came last.
        for count in (28, 30, 45):
            calls = history(f"1w cas a z; {cycles(count)}; 2g get; 2g = z")
            shown = [call for call in calls if call.client in (2, 3) or call.n == 2 * count]
            left = count + 2 - 30
            text, = texts(play(self.player, commands(calls, f"explain {PLENTY} {calls[-1].n}")))
            self.assertEqual(text.split("\n"), [
                "client 2 called get on x and got z, but x could only be c.", "", *draw(shown[-30:], math.inf), "",
                *([f"{left} earlier calls also matter, but there is no room for them."] if left else []),
                f"{count} other calls on x don't explain this answer, no matter when they took effect.", ""])
        with self.subTest("one call has no room"):
            self.assertIn("\n1 earlier call also matters, but there is no room for it.\n", self.explanation(f"1w cas a z; {cycles(29)}; 2g get; 2g = z", 59))
        # Here the wrong answer belongs to a call that began before all the others that matter.
        with self.subTest("the call with the wrong answer has room"):
            for count, left in ((14, ""), (15, "1 earlier call also matters"), (20, "11 earlier calls also matter")):
                text = self.explanation(f"1w cas a z; 2g get; {cycles(count)}; 2g = z", 1)
                self.assertRegex(text, r"\n\nclient 2  get +\|-+\|  z\n")
                self.assertEqual(text.count("\nclient "), min(2 * count + 1, 30))
                self.assertIn(f"\n{left}", text)
                self.assertEqual("earlier" in text, bool(left))

    def test_wrong_use(self):
        get = ["new register", "begin 1 x get"]
        self.stops("this call doesn't wait for an answer", *get, "finish 0 1", "finish 0 1")
        self.stops("this call doesn't wait for an answer", *get, "finish 1 1")
        self.stops("this call doesn't wait for an answer", "new register", "finish 0 1")
        for n in (0, 1, 10**12):
            # There is only call 0, and it has no answer yet.
            self.stops("this call has no answer to explain", *get, f"explain 99 {n}")
        for call in ("zap", "", "put", "cas\t1", "get\t1", "getx", "GET", "get\t", "put\t1\t", "cas\t1\t2\t3", "\tget", "cas"):
            self.stops("a register only has get, put and cas, with tabs between the parts", "new register", f"begin 1 x {call}", "finish 0 ok", "check 9")
        run = subprocess.run([self.player], input="\n".join([*get, "describe 1", ""]).encode(), capture_output=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout), (2, b""))
        self.assertRegex(run.stderr, rb"^Slop runtime error: .+\n$")

    def test_explain_other_answers(self):
        """Only the first wrong answer needs an explanation, but asking about any other does no harm."""
        calls = history("1a get; 1a = ; 2b get; 2b = 1; 3c get; 3c = ; 4d put 1; 4d = no; 5e@y get; 5e = ")
        found = list(texts(play(self.player, commands(calls, *(f"explain {PLENTY} {n}" for n in range(5))))))
        self.assertEqual([found[0], found[4]], ['client 1 called get on x and got "", and nothing is wrong up to there.\n', 'client 5 called get on y and got "", and nothing is wrong up to there.\n'])
        self.assertEqual(found[3].split("\n")[0], "client 4 called put 1 on x and got no.")

    def limited(self, calls, *more, service="register", seconds=10, megabytes=100):
        """What the player prints with little memory and some seconds on the processor. Most of these need less than one."""
        memory = "" if sys.platform == "darwin" else f"ulimit -v {megabytes * 1024}; "
        command = f'ulimit -t {seconds}; {memory}exec "$0"'
        run = subprocess.run(["sh", "-c", command, self.player], input=commands(calls, *more, service=service).encode(), capture_output=True, timeout=100)
        self.assertEqual((run.returncode, run.stderr.decode()), (0, ""))
        return run.stdout.decode()

    def test_speed(self):
        def fine(calls):
            self.assertEqual(self.limited(calls, f"check {MILLION}"), "fine\n")

        def wrong(reply):
            calls, value, time = long_history(random.Random("wrong"), "register", 2000, 5)
            reply = reply or str((int(value) + 25) % 50)
            found = self.limited([*calls, Call(2000, 9, "x", "get", time, time + 1, reply)], f"check {MILLION}", f"explain {MILLION} 2000").split("\n", 2)
            self.assertEqual(found[0], "violation 2000")
            self.assertTrue(found[2].startswith(f"client 9 called get on x and got {reply}, but x could only be {value}.\n\n"), found[2])

        # Clients that send one call after the other, and one of 100 calls never gets an answer
        rng, calls, value = random.Random("speed"), [], ""
        for n in range(20000):
            put = rng.random() < 0.5
            lost = put and rng.random() < 0.02
            calls.append(Call(n, n % 5, "x", f"put\t{n}" if put else "get", 2 * n, *([] if lost else [2 * n + 1, "ok" if put else value])))
            value = str(n) if put and not lost else value
        self.assertGreater(len(calls) - len(answered(calls)), 150)
        runs = [self.threads.submit(fine, calls), self.threads.submit(fine, long_history(rng, "register", 10000, 5)[0]), *(self.threads.submit(wrong, reply) for reply in ("never", ""))]
        for run in runs:
            run.result()

    def test_long_explanations(self):
        """Each of 2,000 writes has a text of its own."""
        calls = [Call(n, n % 5, "x", "get" if n % 2 else f"put\t{n}", 2 * n, 2 * n + 1, str(n - 1) if n % 2 else "ok") for n in range(4000)]

        def ask(reply, budget=PLENTY):
            return self.limited([*calls, Call(4000, 9, "x", "get", 8000, 8001, reply)], f"explain {budget} 4000").split("\n")

        never, large, small = self.threads.map(ask, ("never", "3996", "3996"), (PLENTY, PLENTY, 100000))
        head = "client 9 called get on x and got {}, but x could only be 3998."
        others = "{} other calls on x don't explain this answer, no matter when they took effect."
        self.assertEqual(never[1:], [head.format("never"), "", "client 9  get  |--|  never", "", others.format(4000), ""])
        # The last write or a read after it is enough to show that the one before it is gone.
        self.assertEqual(large[1:3] + large[6:], [head.format("3996"), "", "", others.format(3998), ""])
        self.assertRegex("\n".join(large[3:6]), r"^client 1  put 3996 .*\nclient (3  put 3998|4  get     ) .*\nclient 9  get .*  3996$")
        # With a small budget, it doesn't take much longer and says what it didn't find out.
        self.assertEqual(small[1], head.format("3996"))
        self.assertEqual(small[-2:], ["Some of the calls above may not matter either. The budget was too small to find out.", ""])

    def test_crowds(self):
        """Many calls that wait at the same time"""
        def crowd(count, call, answer=None):
            return [Call(n, n, "x", call(n), n, *([] if answer is None else [count + 10 + n, answer(n)])) for n in range(count)]

        def last(count, call, reply, key="x"):
            return Call(count, count, key, call, count + 1, count + 2, reply)

        self.assertEqual(self.limited(crowd(2000, lambda n: "get", lambda n: ""), f"check {MILLION}"), "fine\n")
        self.assertEqual(self.limited(crowd(2000, lambda n: f"put\t{n}", lambda n: "ok"), f"check {MILLION}"), "fine\n")
        calls = [*crowd(2000, lambda n: f"put\t{n}", lambda n: "ok"), last(2000, "get", "1999")]
        self.assertEqual(self.limited(calls, f"check {MILLION}"), "fine\n")
        # Each of these needs the one before it, but the last one gets its answer first.
        calls = [Call(n, n, "x", f"cas\t{n or ''}\t{n + 1}", n, 4000 - n, "yes") for n in range(2000)]
        self.assertEqual(self.limited(calls, f"check {MILLION}"), "fine\n")
        # Which of the equal reads came first makes no difference.
        want = 'client 24 called get on x and got z, but x could only be "".\n\nclient 24  get  |--|  z\n\n24 other calls on x don\'t explain this answer, no matter when they took effect.\n'
        for ends in (range(57, 33, -1), range(34, 58)):
            calls = [*(call._replace(end=end) for call, end in zip(crowd(24, lambda n: "get", lambda n: ""), ends)), last(24, "get", "z")]
            self.assertEqual(self.limited(calls, f"check {MILLION}", f"explain {MILLION} 24"), f"violation 24\n{len(want)}\n{want}")
        calls = [Call(0, 30, "x", "put\ta", -1, 200, "ok"), *(call._replace(n=call.n + 1, reply="a" if call.n % 2 else "") for call in calls[:-1]), calls[-1]._replace(n=25)]
        self.assertTrue(self.limited(calls, f"check {MILLION}", f"explain {MILLION} 25").endswith("\n\n25 other calls on x don't explain this answer, no matter when they took effect.\n"))
        # After each key, its memory is free again.
        hard = [*crowd(18, lambda n: f"put\t{n}", lambda n: "ok"), last(18, "get", "z")]
        calls = [call._replace(n=19 * key + call.n, key=str(key), start=99 * key + call.start, end=99 * key + call.end) for key in range(20) for call in hard]
        self.assertEqual(self.limited(calls, f"check {MILLION // 4}", megabytes=40), "unknown 18\n")
        # These have the same effect but different texts, and none of them ever got an answer.
        for service, call, ask, replies in (("counter", "next", "look", {"0": "fine", "60": "fine", "61": "unknown 60"}), ("queue", "add a", "take", {"a": "fine", "b": "unknown 60"})):
            for reply, want in replies.items():
                calls = [one._replace(key="") for one in [*crowd(60, lambda n: f"{call} {n}"), last(60, ask, reply)]]
                found = self.limited(calls, f"check {MILLION}", f"explain {MILLION} 60", service=service).splitlines()
                self.assertEqual(found[0], want)
                self.assertTrue(found[2].endswith(", and nothing is wrong up to there." if want == "fine" else ", and the budget is too small to explain this."), found[2])

    def test_explain_without_an_end_of_states(self):
        """A counter goes on forever if its calls can take effect any number of times. This must not take all memory."""
        def ask(job):
            name, count, wrong, *budgets = job
            calls, state, time = long_history(random.Random(f"endless {name}"), name, count, 4)
            call = "look" if name == "counter" else "take"
            for _ in range(3):
                # After these, the queue is empty.
                calls.append(Call(len(calls), 9, "", call, time, time + 1, right_answer(SERVICES[name], state, call)))
                state, time = SERVICES[name].model(state, call, None), time + 2
            count = len(calls)
            reply = {"counter": "0", "queue": "a"}[name] if wrong == "near" else wrong
            begin = f"client 9 called {call} on the service and got {reply}, "
            asked = [*calls, Call(count, 9, "", call, time, time + 1, reply)]
            for budget, text in zip(budgets, texts(self.limited(asked, *(f"explain {budget} {count}" for budget in budgets), service=name).encode()), strict=True):
                if budget < 10000 and text == begin + "and the budget is too small to explain this.\n":
                    continue
                self.assertTrue(text.startswith(begin + "but the service could only be "), text)
                self.assertRegex(text, rf"\nclient 9  {call} +\|--\|  {reply}\n")
            if budget == PLENTY:
                # One earlier answer is enough to show that the counter was larger than 0.
                self.assertTrue(text.endswith(f"\n\n{count - (wrong == 'near')} other calls on the service don't explain this answer, no matter when they took effect.\n"), text)

        budgets = 3000, 100000, MILLION
        list(self.threads.map(ask, [("counter", 400, "never", *budgets, PLENTY), ("counter", 400, "near", *budgets, PLENTY), ("counter", 2000, "near", *budgets),
                                    ("queue", 2000, "never", *budgets, PLENTY), ("queue", 1000, "near", *budgets)]))

    def test_clients_that_give_up(self):
        """With a million steps, this can judge almost all histories with a lot of calls that never get an answer."""
        rng = random.Random("give up")
        for name in SERVICES:
            cases = [commands(random_history(rng, name, 40, 6, 1, (0,))[0], f"check {MILLION}", service=name) for _ in range(400)]
            found = play(self.player, "".join(cases)).decode().splitlines()
            self.assertEqual(len(found), len(cases))
            self.assertGreaterEqual(found.count("fine"), len(cases) - 4)
            self.assertFalse([case for case, said in zip(cases, found) if said.startswith("violation")])


if __name__ == "__main__":
    unittest.main()
