"""What a verified submission may not do. The rules look at tokens, never at comments or strings."""
import re

from lexer import LexError, blank_comments, code, normalize, tokens


class Refused(Exception):
    pass


OPEN, CLOSE = "([{", ")]}"

# Each of these either skips a proof or takes a fact on trust, or it would
# hide code from these rules. Attributes have their own lists below.
BANNED = {
    "slop": (),
    # A trait of the model's own could take over a method that the contract calls, such as the view behind `@`.
    "verus": ("admit", "axiom", "external_body", "unsafe", "extern", "macro_rules", "mod", "trait"),
    "dafny": ("assume", "expect", "include", "import", "module", "export", "refines", "provides", "reveals"),
}
MACROS = ("include", "include_str", "include_bytes", "env", "option_env", "asm", "global_asm", "concat_idents")

RUST_ATTRIBUTES = {"trigger", "auto", "all_triggers", "via_fn", "inline", "derive", "must_use", "allow",
                   "loop_isolation", "spinoff_prover", "rlimit", "opaque", "nonlinear", "truncate",
                   "memoize", "decreases_by"}
DAFNY_ATTRIBUTES = {"trigger", "induction", "inductionTrigger", "fuel", "opaque", "split_here", "focus",
                    "isolate_assertions", "rlimit", "resource_limit", "timeLimit", "timeLimitMultiplier",
                    "vcs_split_on_every_assert", "vcs_max_cost", "vcs_max_splits", "subsumption", "nowarn",
                    "tailrecursion", "error", "contradiction", "nativeType", "autoReq", "transparent",
                    "warnShorterCircuit", "disableNonlinearArithmetic", "autoRevealDependencies"}
DAFNY_AT = {"Fuel", "Induction", "IsolateAssertions", "ResourceLimit", "TimeLimit", "TimeLimitMultiplier",
            "TailRecursion", "AutoRequires", "Transparent", "DisableNonlinearArithmetic"}

DECLARES = {
    "slop": {"fn", "type"},
    "verus": {"fn", "struct", "enum", "union", "type", "trait", "const", "static", "broadcast", "group"},
    "dafny": {"method", "function", "predicate", "lemma", "datatype", "codatatype", "newtype", "type", "const",
              "class", "trait", "iterator"},
}
PLAIN = {"usize", "isize", "Bool", "Bytes", "Unit", "static", "fn", "private", "opaque",
         *(f"{sign}{bits}" for sign in "iu" for bits in (8, 16, 32, 64))}
DANGLING = {"dafny": {"ghost", "static", "opaque", "twostate", "least", "greatest", "abstract", "protected"},
            "verus": {"pub", "proof", "spec", "exec", "open", "closed", "broadcast", "tracked", "ghost", "const",
                      "async", "uninterp"},
            "slop": {"pub"}}


def balanced(parts, what):
    stack = []
    for part in parts:
        if part.kind != "op":
            continue
        if part.text in OPEN:
            stack.append(part)
        elif part.text in CLOSE:
            if not stack or OPEN.index(stack[-1].text) != CLOSE.index(part.text):
                raise Refused(f"The {what} close a bracket that they didn't open: `{part.text}` on line {part.line} of "
                              f"the {what}. Send only the code that replaces the marker.")
            stack.pop()
    if stack:
        raise Refused(f"The {what} never close the `{stack[-1].text}` on line {stack[-1].line} of the {what}.")


def refuse_word(word, line, what):
    raise Refused(f"`{word}` on line {line} of the {what} is not allowed here. The proof must stand without it.")


def rust_attribute(parts, at, what):
    """`#[...]` or `#![...]`. Allow only those that can't weaken a proof."""
    line = parts[at].line
    at += 1
    if at < len(parts) and parts[at].text == "!":
        at += 1
    if at >= len(parts) or parts[at].text != "[":
        raise Refused(f"unexpected `#` on line {line} of the {what}")
    at += 1
    names = []
    while at < len(parts) and parts[at].kind == "word":
        names.append(parts[at].text)
        if at + 2 < len(parts) and parts[at + 1].text == ":" and parts[at + 2].text == ":":
            at += 3
        else:
            break
    if len(names) == 2 and names[0] == "verifier":
        names = names[1:]
    elif names == ["verifier"] and at + 2 < len(parts) and parts[at + 1].text == "(":
        names = [parts[at + 2].text]
    if len(names) != 1 or names[0] not in RUST_ATTRIBUTES:
        raise Refused(f"The attribute `{'::'.join(names) or '#[...]'}` on line {line} of the {what} is not allowed here.")


def check_slop(parts, what):
    for at, part in enumerate(parts):
        if part.text != "use" or part.kind != "word":
            continue
        if what == "body":
            raise Refused("`use` belongs in the helpers, before any function.")
        if at + 2 >= len(parts) or parts[at + 1].text != "std" or parts[at + 2].text != ".":
            raise Refused(f"`use` on line {part.line} of the helpers can only import `std` modules.")


def check_verus(parts, what):
    for at, part in enumerate(parts):
        if part.text == "#" and part.kind == "op":
            rust_attribute(parts, at, what)
        if part.kind == "word" and at + 1 < len(parts) and parts[at + 1].text == "!" and (
                part.text in MACROS or part.text.startswith("verus")):
            refuse_word(part.text + "!", part.line, what)
        if part.text == "use" and part.kind == "word" and (at == 0 or parts[at - 1].text != "broadcast"):
            root = at + 1
            while root < len(parts) and parts[root].text == ":":
                root += 1
            if root >= len(parts) or parts[root].text not in ("vstd", "std", "core", "alloc"):
                raise Refused(f"`use` on line {part.line} of the {what} can only import from `vstd` or `std`.")


def check_dafny(parts, what):
    for at, part in enumerate(parts):
        if part.kind == "op" and part.text == "{" and at + 1 < len(parts) and parts[at + 1].text == ":":
            name = parts[at + 2].text if at + 2 < len(parts) else ""
            if name not in DAFNY_ATTRIBUTES:
                raise Refused(f"The attribute `{{:{name}}}` on line {part.line} of the {what} is not allowed here.")
        if part.kind == "op" and part.text == "@":
            if at and parts[at - 1].text in ("old", "unchanged", "fresh", "allocated"):
                continue
            name = parts[at + 1].text if at + 1 < len(parts) else ""
            if name not in DAFNY_AT:
                raise Refused(f"The attribute `@{name}` on line {part.line} of the {what} is not allowed here.")


def declared(parts, language):
    """Names that the helpers introduce at the top level, with their lines."""
    out, depth, cases = [], 0, False
    keys = DECLARES[language]
    for at, part in enumerate(parts):
        if part.kind == "op" and part.text in OPEN:
            depth += 1
        elif part.kind == "op" and part.text in CLOSE:
            depth -= 1
        if part.kind != "word" or depth:
            continue
        if part.text in keys or part.text in ("use", "pub", "ghost") and parts[at - 1:at] and parts[at - 1].text not in "=|":
            cases = part.text in ("datatype", "codatatype") or language == "slop" and part.text == "type"
        elif cases and at and parts[at - 1].text in ("=", "|", "}", "ghost") and part.text not in PLAIN:
            # The cases of a union are names at the top level too.
            out.append((part.text, part.line))
        if part.text in keys:
            after = at + 1
            # Dafny puts attributes between the keyword and the name.
            while after + 1 < len(parts) and parts[after].text == "{" and parts[after + 1].text == ":":
                while after < len(parts) and parts[after].text != "}":
                    after += 1
                after += 1
            if after < len(parts) and parts[after].kind == "word":
                out.append((parts[after].text, parts[after].line))
        if part.text == "use":
            end = at
            while end < len(parts) and parts[end].text != ";" and (language != "slop" or parts[end].text != "}"):
                end += 1
            names = parts[at + 1:end]
            for i, p in enumerate(names):
                last = i + 1 == len(names) or names[i + 1].text in (",", "}")
                if p.kind == "word" and last:
                    out.append((p.text, p.line))
    return out


def borrowed_methods(parts, contract, used):
    """A method that the helpers add to a type of the contract may not take over one that the contract calls."""
    types = {contract[i + 1].text for i, p in enumerate(contract[:-1]) if p.text in ("struct", "enum", "type", "union")}
    for at, part in enumerate(parts):
        if part.text != "impl" or part.kind != "word":
            continue
        start = next((i for i in range(at, len(parts)) if parts[i].text == "{"), len(parts))
        if not types & {p.text for p in parts[at:start]}:
            continue
        depth = 0
        for i in range(start, len(parts)):
            depth += (parts[i].text in OPEN) - (parts[i].text in CLOSE) if parts[i].kind == "op" else 0
            if not depth:
                break
            if parts[i].text == "fn" and (parts[i + 1].text in used or "view" in parts[i + 1].text
                                          or parts[i + 1].text.startswith("spec_")):
                raise Refused(f"The helpers can't add a method `{parts[i + 1].text}` (line {parts[i].line}) to a type of "
                              "the contract. Pick another name.")


def review(helpers, body, contract, language, extra=()):
    """Return the two parts without comments, or raise Refused."""
    try:
        helpers, body, contract = (normalize(t) for t in (helpers, body, contract))
        lexed = {"helpers": tokens(helpers, language), "body": tokens(body, language)}
        fixed = code(tokens(contract, language))
    except LexError as error:
        raise Refused(f"The code can't be read: {error}.") from None
    texts = {"helpers": helpers, "body": body}
    for what, parts in lexed.items():
        real = code(parts)
        balanced(real, what)
        for part in real:
            if part.kind == "word" and (part.text in BANNED[language] or
                                        language == "verus" and part.text.startswith("assume")):
                refuse_word(part.text, part.line, what)
        {"slop": check_slop, "verus": check_verus, "dafny": check_dafny}[language](real, what)
    helper = code(lexed["helpers"])
    if helper and helper[-1].text in DANGLING[language]:
        raise Refused(f"The helpers end with a loose `{helper[-1].text}`.")
    used = {p.text for p in fixed if p.kind == "word"} | set(extra)
    same = set()
    if language != "dafny":
        # The same import twice doesn't change what a name means.
        lines = {re.sub(r"\s+", "", line) for line in contract.splitlines() if line.strip().startswith("use ")}
        for line in helpers.splitlines():
            if re.sub(r"\s+", "", line) in lines:
                same |= {n for n, _ in declared(code(tokens(line, language)), language)}
    vstd = language == "verus"
    if vstd:
        borrowed_methods(helper, fixed, used)
    for name, line in declared(helper, language):
        if name in used and name not in same:
            if vstd and imported(helper, name):
                continue
            raise Refused(f"The helpers can't define `{name}` (line {line}), because the contract or the test driver "
                          "uses that name. Pick another name.")
    return blank_comments(helpers, lexed["helpers"]), blank_comments(body, lexed["body"])


def imported(parts, name):
    """A plain Rust import keeps the library's meaning. A renamed one or a new item doesn't."""
    for at, part in enumerate(parts):
        if part.text == name and part.kind == "word" and at and parts[at - 1].text in ("as", *DECLARES["verus"]):
            return False
    return True
