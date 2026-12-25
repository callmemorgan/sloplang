"""Write a second version of a C function and let the first one hand over to it."""

import re

# The compiler puts all parameters on the first line of a function.
HEADER = re.compile(rb"SL_LOCAL (.*?)\b(slop_\w+)\((.*)\) \{\n")
PARAMETER = re.compile(rb"\bv_\w+(?=,|$)")
INDEX = re.compile(rb"\b(?:at\(|SL_VEC_AT\(\w+, )(v_\w+)")


def symbol(name):
    """Every version of a function has its own prefix."""
    return name.split(b"_", 2)[2]


def copy(function, prefix):
    # The name of the result type could contain the name of the function.
    first, last = HEADER.match(function).span(2)
    return function[:first] + prefix + symbol(function[first:last]) + function[last:]


def declare(function):
    return function.split(b" {\n", 1)[0] + b";\n"


def begin(function, line):
    start = function.index(b"\n") + 1
    return function[:start] + line + function[start:]


def hand_over(function, version, test):
    """Continue in another version if a C condition holds."""
    result, name, parameters = HEADER.match(version).groups()
    call = b"%s(%s);" % (name, b", ".join(PARAMETER.findall(parameters)))
    call = b"{ %s return; }" % call if result == b"void " else b"return " + call
    # GCC takes a test such as a.len==b.len for unlikely and then saves on SIMD code.
    return begin(function, b"if (__builtin_expect(%s, 1)) %s\n" % (test, call))


def indexes_parameter(function):
    """Could a clause about the parameters rule out an index check in this function?"""
    return not set(INDEX.findall(function)).isdisjoint(PARAMETER.findall(HEADER.match(function)[3]))


def rely(function, test):
    """Test what every caller has already shown. The C compiler then knows it too and can drop index checks."""
    return begin(function, b'require(%s, "requires clause");\n' % test)
