"""Write several versions of a C function. The program picks one while it runs."""

import re

from .induction import PROOF_ONLY

# The compiler puts all parameters on the first line of a function.
HEADER = re.compile(rb"\w+ (.*?)\b(slop_\w+)\((.*)\) \{\n")
PARAMETER = re.compile(rb"\b(?:v|slot|ref)_\w+(?=,|$)")
INDEX = re.compile(rb"\b(?:at\(|SL_VEC_AT\(\w+, )(v_\w+)")
CUT = re.compile(rb"^\w+ (v_\w+) = .*\b(?:slop_vec_)?slice\(", re.M)
# A string can hold text that looks like a call.
CALL = re.compile(rb'"(?:[^"\\]|\\.)*"|\b([A-Za-z_]\w*) ?\(')
# The first loop of a function. A test or a measure with several steps gets lines of its own inside the loop.
LOOP = re.compile(rb"^for \(; (\w+) < stop; |^while (.*) \{\nsize_t before = (.*);\n|^before = (.*);\n", re.M)
# Every loop starts on a line of its own.
ANY_LOOP = re.compile(rb"^(?:for|while) .*\{$", re.M)
BRACE = re.compile(rb'"(?:[^"\\]|\\.)*"|[{}]')
# The constructor of a record fits on one line.
BUILDER = re.compile(rb"^SL_LOCAL [^\n]*?\b(sl_\w+)\([^\n]*?\) \{ ([^\n]*) \}$", re.M)
# These only compute. Doing one again changes nothing and takes next to no time.
CHEAP = re.compile(rb"if|for|while|switch|return|sizeof|abort|require|__builtin_expect|U?INT64_C|SL_BYTES|SL_AT_PROVEN|"
                   rb"SL_VEC_AT|SL_VEC_AT_PROVEN|at|slice|slop_slice_proven|slop_vec_slice|slop_vec_slice_proven|"
                   rb"add|sub|sl_mul|sl_div|sl_rem|sl_div_proven|sl_rem_proven|sl_widen|sl_usize_max|slop_int_\w+")
CALL_KINDS = ("call", "implicit_call", "indirect_call")
# A loop with one of these inside cannot use SIMD.
NO_SIMD = ("break", "return", "try", "loop", "range_loop")


def calls(code):
    return [name for name in CALL.findall(code) if name]


def symbol(name):
    """Every version of a function has its own prefix."""
    return name.split(b"_", 2)[2]


def copy(function, prefix, linkage=b"SL_LOCAL"):
    # The name of the result type could contain the name of the function.
    first, last = HEADER.match(function).span(2)
    return linkage + function[len(b"SL_LOCAL"):first] + prefix + symbol(function[first:last]) + function[last:]


def declare(function):
    return function.split(b" {\n", 1)[0] + b";\n"


def begin(function, line):
    start = function.index(b"\n") + 1
    # Entry tests precede the macros that give indirect records their Slop
    # names. Only rewrite complete parameter names in this generated test.
    for param in PARAMETER.findall(HEADER.match(function)[3]):
        if param.startswith(b"ref_"):
            line = re.sub(rb"\bv_" + param[4:] + rb"\b", b"(*" + param + b")", line)
    return function[:start] + line + function[start:]


def enter(version):
    """Continue in another version of the function."""
    result, name, parameters = HEADER.match(version).groups()
    call = b"%s(%s);" % (name, b", ".join(PARAMETER.findall(parameters)))
    return b"{ %s return; }" % call if result == b"void " else b"return " + call


def hand_over(function, version, test):
    """Continue in another version if a C condition holds."""
    # GCC takes a test such as a.len==b.len for unlikely and then saves on SIMD code.
    return begin(function, b"if (__builtin_expect(%s, 1)) %s\n" % (test, enter(version)))


def with_callers(chosen, functions):
    """Add every function that calls one of these, itself or through others. Each function comes with its C."""
    called = {key: set(calls(function)) for key, function in functions}
    found, names = set(), set()
    while chosen:
        found |= chosen
        names |= {b"sl_" + symbol(name) for _, name in chosen}
        chosen = {key for key in called if key not in found and called[key] & names}
    return found


def indexing(functions):
    """Find the functions with an index check that a requires clause could rule out.

    The C compiler can move such a check into the loop of a caller. It already
    knows the length of a slice that the function itself cuts from another one.
    """
    return with_callers({key for key, function in functions
                         if not set(INDEX.findall(function)) <= set(CUT.findall(function))}, functions)


def rely(function, test):
    """Test what every caller has already shown. The C compiler then knows it too and can drop index checks."""
    return begin(function, b'require(%s, "requires clause");\n' % test)


# The compiler writes a node as [kind, start, end, type, text, *children]. The children
# of a function are its name, parameters, result, clauses and body.
def walk(node, skip=()):
    """Every part of an exported tree. A long chain of else can nest deeper than Python's stack."""
    stack = [node]
    while stack:
        node = stack.pop()
        if node[0] not in skip:
            yield node
            stack.extend(node[5:])


def counts(loop):
    """Does this loop step through i<n by one, whatever it finds in the data?"""
    if loop[0] == "range_loop":
        return True
    test, *rest = loop[5:]
    if test[0] != "compare" or test[5][0] != "variable" or any(part[0] in ("index", *CALL_KINDS) for part in walk(test)):
        return False
    index = test[5][5][4]
    steps = [part for child in rest for part in walk(child, PROOF_ONLY) if part[0] == "assign" and part[5][4] == index]
    # A step inside an if would not always run.
    return (len(steps) == 1 and steps[0] in rest and steps[0][6][0] != "sub"
            and {part[4] for part in walk(steps[0][6])} - {"", "+%"} == {index, "1"})


def loop_bodies(function):
    """Return the C of each loop. The order is the one in the source, except for a loop inside an endpoint."""
    for loop in ANY_LOOP.finditer(function):
        depth = 0
        for brace in BRACE.finditer(function, loop.start()):
            depth += {b"{": 1, b"}": -1}.get(brace[0], 0)
            if not depth and brace[0] == b"}":
                yield function[loop.start():brace.end()]
                break


def loops(definitions):
    """Find the functions with loops. For each loop in the source, say if it could use SIMD.

    Only a function without effects can start over in another version. A wrong
    answer about SIMD would only cost speed.
    """
    def simple(loop):
        return counts(loop) and not any(part[0] in NO_SIMD for child in loop[5:] for part in walk(child, PROOF_ONLY))

    found = {}
    for item in definitions:
        kind, *_, body = item["node"]
        if kind == "function" and not item["effects"]:
            inside = [part for part in walk(body, PROOF_ONLY) if part[0] in ("loop", "range_loop")]
            if inside:
                inside.sort(key=lambda loop: loop[1])
                found[item["file"], f"slop_body_{item['node'][5][4]}".encode()] = list(map(simple, inside))
    return found


def cheap(code, functions):
    """Name the functions that take next to no time. They have no loop or recursion and need no cleaning up."""
    rest = {name: calls(body) for name, body in BUILDER.findall(code)}
    rest.update((b"sl_" + symbol(name), calls(function.split(b"\n", 1)[1])) for (_, name), function in functions
                if not ANY_LOOP.search(function))
    found = set()
    while more := {name for name, called in rest.items()
                   if name not in found and all(other in found or CHEAP.fullmatch(other) for other in called)}:
        found |= more
    return found


def for_avx2(function, quick, *, original=None):
    """Return the function and a copy of it for processors with AVX2.

    A function without effects can always start over. Before a long loop, it
    does so in the copy if the code up to there and the test of the loop only
    call functions in `quick`. Any other function decides when it starts.
    """
    wide = copy(function, b"slop_avx2_", b"SLOP_AVX2")
    start = function.index(b"\n") + 1
    first_any = ANY_LOOP.search(function)
    loop = LOOP.search(function)
    if (original is not None and first_any and first_any[0].startswith(b"while ")
            and (loop is None or first_any.start() < loop.start())):
        orig = LOOP.search(original)
        if orig and orig.group(2):
            passes, measure = orig.group(2), orig.group(3)
            if first_any[0] == b"while " + passes + b" {":
                if all(name in quick or CHEAP.fullmatch(name)
                       for name in calls(function[start:first_any.end()]) + calls(measure)):
                    test = passes + b" && " + (b"SLOP_LONG_LOOP(%s)" % measure)
                    pos = first_any.start()
                    return function[:pos] + when_avx2(b"if (%s) %s\n" % (test, enter(wide))) + function[pos:], wide
                return function[:start] + when_avx2(b"if (slop_avx2) %s\n" % enter(wide)) + function[start:], wide
    test = b"slop_avx2"
    if loop and all(name in quick or CHEAP.fullmatch(name) for name in calls(function[start:loop.end()])):
        i, passes, measure, inner = loop.groups()
        # GCC can't use SIMD for a loop that could leave for the copy, so ask before the loop if possible.
        start = loop.end() if inner else loop.start()
        test = b"SLOP_LONG_LOOP(%s)" % (inner or measure or b"%s < stop ? stop - %s : 0" % (i, i))
        if passes:
            # Only a pass may read the measure.
            test = passes + b" && " + test
    return function[:start] + when_avx2(b"if (%s) %s\n" % (test, enter(wide))) + function[start:], wide


def when_avx2(code):
    return b"#ifdef SLOP_AVX2\n%s#endif\n" % code
