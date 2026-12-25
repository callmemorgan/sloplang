"""Write a small program that reads arguments, calls the function under test and prints what it returned.

Values travel as whitespace-separated integers: a sequence is its length and its items, an option is 0 or 1 and
the value, a union is the number of its case and the payload.
"""
import re

INTS = ("u8", "u16", "u32", "u64", "usize", "i8", "i16", "i32", "i64")


class BadTask(Exception):
    pass


def split(text, pairs="([{<"):
    """Split at top-level commas."""
    out, depth, last = [], 0, 0
    for at, c in enumerate(text):
        if c in pairs:
            depth += 1
        elif c in ")]}" or (c == ">" and "<" in pairs and text[at - 1:at] not in ("-", "=")):
            depth -= 1
        elif c == "," and not depth:
            out.append(text[last:at].strip())
            last = at + 1
    return [t for t in [*out, text[last:].strip()] if t]


def shape(text, types):
    """Parse a neutral type into nested tuples."""
    text = text.strip()
    if text in INTS or text == "bool":
        return (text,)
    if text.startswith("[") and text.endswith("]"):
        return ("seq", shape(text[1:-1], types))
    found = re.fullmatch(r"(option|result)<(.*)>", text)
    if found:
        inner = [shape(t, types) for t in split(found[2])]
        if len(inner) != (1 if found[1] == "option" else 2):
            raise BadTask(f"bad type {text}")
        return (found[1], *inner)
    if text in types:
        row = types[text]
        if "record" in row:
            return ("record", text, tuple((n, shape(t, types)) for n, t in row["record"]))
        return ("union", text, tuple((n, shape(t, types) if t else None) for n, t in row["union"]))
    raise BadTask(f"unknown type {text}")


def encode(value, ty):
    kind = ty[0]
    if kind == "bool":
        if not isinstance(value, bool):
            raise BadTask(f"expected a bool, found {value!r}")
        return [int(value)]
    if kind in INTS:
        bits = 64 if kind.endswith("size") else int(kind[1:])
        low, high = (0, 2 ** bits) if kind[0] == "u" else (-2 ** (bits - 1), 2 ** (bits - 1))
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value < high:
            raise BadTask(f"{value!r} doesn't fit {kind}")
        return [value]
    if kind == "seq":
        if isinstance(value, str):
            value = list(value.encode("ascii"))
        return [len(value), *(n for item in value for n in encode(item, ty[1]))]
    if kind == "option":
        return [0] if value is None else [1, *encode(value, ty[1])]
    if kind == "result":
        (name, inner), = value.items()
        return [1, *encode(inner, ty[1])] if name == "ok" else [0, *encode(inner, ty[2])]
    if kind == "record":
        if len(value) != len(ty[2]):
            raise BadTask(f"{ty[1]} has {len(ty[2])} fields")
        return [n for item, (_, t) in zip(value, ty[2]) for n in encode(item, t)]
    names = [n for n, _ in ty[2]]
    at = names.index(value[0])
    payload = ty[2][at][1]
    return [at, *(encode(value[1], payload) if payload else [])]


def decode(numbers, ty, at=0):
    kind = ty[0]
    if kind == "bool":
        return bool(numbers[at]), at + 1
    if kind in INTS:
        return numbers[at], at + 1
    if kind == "seq":
        size, at, out = numbers[at], at + 1, []
        for _ in range(size):
            item, at = decode(numbers, ty[1], at)
            out.append(item)
        return out, at
    if kind == "option":
        return decode(numbers, ty[1], at + 1) if numbers[at] else (None, at + 1)
    if kind == "result":
        value, end = decode(numbers, ty[1 if numbers[at] else 2], at + 1)
        return {"ok" if numbers[at] else "err": value}, end
    if kind == "record":
        out, end = [], at
        for _, t in ty[2]:
            item, end = decode(numbers, t, end)
            out.append(item)
        return out, end
    name, payload = ty[2][numbers[at]]
    if not payload:
        return [name], at + 1
    value, end = decode(numbers, payload, at + 1)
    return [name, value], end


class Signature:
    def __init__(self, task):
        types = task.get("types") or {}
        self.name = task["function"]
        self.params = [(p["name"], shape(p["type"], types), p.get("mode", "in") == "inout") for p in task["params"]]
        self.result = shape(task["result"], types) if task.get("result") else None
        self.after = [ty for _, ty, inout in self.params if inout]

    def arguments(self, test):
        if len(test["args"]) != len(self.params):
            raise BadTask(f"{self.name} takes {len(self.params)} arguments")
        return [n for value, (_, ty, _) in zip(test["args"], self.params) for n in encode(value, ty)]

    def expected(self, test):
        out = encode(test["result"], self.result) if self.result else []
        if self.after:
            for value, ty in zip(test["after"], self.after, strict=True):
                out += encode(value, ty)
        return out

    def read(self, numbers):
        """Turn printed numbers back into a value for people to read."""
        at, out = 0, []
        for ty in ([self.result] if self.result else []) + self.after:
            value, at = decode(numbers, ty, at)
            out.append(value)
        if at != len(numbers):
            raise ValueError("extra output")
        return out


def header(contract, language, name):
    """Find the declared type of each parameter and of the result."""
    text = re.sub(r"//[^\n]*", "", contract)
    key = {"slop": r"\bfn\s+", "verus": r"\bfn\s+", "dafny": r"\b(?:method|function|predicate)\s+(?:\{:[^}]*\}\s*)*"}[language]
    found = re.search(key + re.escape(name) + r"\s*\(", text)
    if not found:
        raise BadTask(f"no function {name} in the {language} contract")
    depth, at = 1, found.end()
    while depth:
        depth += {"(": 1, ")": -1}.get(text[at], 0)
        at += 1
    inside, rest = text[found.end():at - 1], text[at:]
    params = []
    if language == "slop":
        for part in split(inside, "([{"):
            names, _, ty = part.partition(":")
            words = names.split()
            mode = words.pop(0) if words[0] in ("in", "mut") else ""
            params += [(n, ty.strip(), mode) for n in words]
        result = re.match(r"\s*->\s*(.*?)\s*(?:!\{|\brequires\b|\bensures\b|\bdecreases\b|=|\n)", rest, re.S)
        return params, result[1] if result else "Unit"
    for part in split(inside):
        n, _, ty = part.partition(":")
        params.append((n.split()[-1], ty.strip(), ""))
    if language == "verus":
        result = re.match(r"\s*->\s*\(?\s*(?:\w+\s*:)?\s*(.*?)\s*\)?\s*(?:\brequires\b|\bensures\b|\bdecreases\b|\{)", rest, re.S)
    else:
        result = re.match(r"\s*(?:returns\s*\(\s*\w+\s*:\s*(.*?)\)\s*(?:requires|ensures|modifies|decreases|\{)"
                          r"|:\s*\(?\s*(?:\w+\s*:)?\s*(.*?)\)?\s*(?:requires|ensures|reads|decreases|\{))", rest, re.S)
        return params, (result[1] or result[2]).strip() if result else None
    return params, result[1] if result else None


# Slop

SLOP_START = """fn drive_skip(src:Bytes,at:usize)->usize = {
  let mut i=at
  while i<src.len && (src[i]==32 || src[i]==10) decreases src.len-i { i=i+1 }
  i
}
fn drive_unsigned(src:Bytes,mut at:usize)->u64 = {
  let mut n:u64=0
  at=drive_skip(src,at)
  while at<src.len && src[at]>=48 && src[at]<=57 decreases src.len-at {
    n=n*10+u64(src[at]-48)
    at=at+1
  }
  n
}
fn drive_signed(src:Bytes,mut at:usize)->i64 = {
  let mut n:i64=0
  at=drive_skip(src,at)
  let minus=at<src.len && src[at]==45
  if minus { at=at+1 }
  while at<src.len && src[at]>=48 && src[at]<=57 decreases src.len-at {
    n=if minus then n*10-i64(src[at]-48) else n*10+i64(src[at]-48)
    at=at+1
  }
  n
}
"""


class SlopDriver:
    def __init__(self, sig, contract):
        self.sig, self.out, self.known, self.names = sig, [], {}, set()
        self.params, self.result = header(contract, "slop", sig.name)
        self.contract = contract

    def native(self, ty):
        kind = ty[0]
        if kind == "bool":
            return "Bool"
        if kind in INTS:
            return kind
        if kind == "seq":
            return f"Vec[{self.native(ty[1])}]"
        if kind in ("option", "result"):
            if kind == "option":
                self.names.add("Option")
            return f"{kind.title()}[{','.join(map(self.native, ty[1:]))}]"
        self.names.add(ty[1])
        return ty[1]

    def reader(self, ty):
        key = ("read", ty)
        if key in self.known:
            return self.known[key]
        name = self.known[key] = f"drive_read{len(self.known)}"
        kind, native = ty[0], self.native(ty)
        if kind == "bool":
            body = "drive_unsigned(src,mut at)!=0"
        elif kind in INTS:
            body = f"{kind}(drive_{'un' if kind[0] == 'u' else ''}signed(src,mut at))"
        elif kind == "seq":
            item = self.reader(ty[1])
            body = (f"{{\n  let mut v={native}()\n  let n=usize(drive_unsigned(src,mut at))\n"
                    f"  for i in 0..n {{ v.push({item}(src,mut at)) }}\n  move(v)\n}}")
        elif kind == "option":
            body = f"if drive_unsigned(src,mut at)==0 then None else Some({self.reader(ty[1])}(src,mut at))"
        elif kind == "result":
            body = (f"if drive_unsigned(src,mut at)==0 then Err({self.reader(ty[2])}(src,mut at)) "
                    f"else Ok({self.reader(ty[1])}(src,mut at))")
        elif kind == "record":
            lines = [f"  let f{i}={self.reader(t)}(src,mut at)" for i, (_, t) in enumerate(ty[2])]
            body = "{\n" + "\n".join(lines) + f"\n  {ty[1]}({','.join(f'f{i}' for i in range(len(ty[2])))})\n}}"
        else:
            made = [n if not t else f"{n}({self.reader(t)}(src,mut at))" for n, t in ty[2]]
            body = "{\n  let k=drive_unsigned(src,mut at)\n  " + "".join(
                f"if k=={i} then {m} else " for i, m in enumerate(made[:-1])) + made[-1] + "\n}"
        self.out.append(f"fn {name}(src:Bytes,mut at:usize)->{native} = {body}\n")
        return name

    def shower(self, ty, native=None):
        native = native or self.native(ty)
        key = ("show", ty, native)
        if key in self.known:
            return self.known[key]
        name = self.known[key] = f"drive_show{len(self.known)}"
        kind = ty[0]
        mode = "in " if kind == "seq" and native != "Bytes" else ""
        if kind == "bool":
            body = "print_num(if x then 1 else 0)"
        elif kind in INTS:
            body = "print_num(x)"
        elif kind == "seq":
            body = (f"{self.shower(ty, 'Bytes')}(vec_bytes(x))" if native == "ByteVec" else
                    f"{{\n  print_num(x.len)\n  for i in 0..x.len {{ {self.shower(ty[1])}(x[i]) }}\n}}")
        elif kind == "option":
            body = f"match x {{\n  None => print_num(0),\n  Some(v) => {{\n    print_num(1)\n    {self.shower(ty[1])}(v)\n  }}\n}}"
        elif kind == "result":
            body = (f"match x {{\n  Ok(v) => {{\n    print_num(1)\n    {self.shower(ty[1])}(v)\n  }},\n"
                    f"  Err(e) => {{\n    print_num(0)\n    {self.shower(ty[2])}(e)\n  }}\n}}")
        elif kind == "record":
            body = "{\n" + "\n".join(f"  {self.shower(t)}(x.{n})" for n, t in ty[2]) + "\n}"
        else:
            rows = [f"  {n} => print_num({i})" if not t else
                    f"  {n}(v) => {{\n    print_num({i})\n    {self.shower(t)}(v)\n  }}" for i, (n, t) in enumerate(ty[2])]
            body = "match x {\n" + ",\n".join(rows) + "\n}"
        self.out.append(f"fn {name}({mode}x:{native})->Unit = {body}\n")
        return name

    def source(self):
        lines, passed = ["  let mut at=0"], []
        for i, ((_, ty, inout), (_, native, _)) in enumerate(zip(self.sig.params, self.params, strict=True)):
            var = f"a{i}"
            flat = native.replace(" ", "")
            if ty == ("seq", ("u8",)) and flat in ("[u8]", "Bytes"):
                lines += [f"  let mut b{i}=byte_vec()", f"  let n{i}=usize(drive_unsigned(src,mut at))",
                          f"  for i in 0..n{i} {{ vec_push(mut b{i},{self.reader(('u8',))}(src,mut at)) }}",
                          f"  let {var}=vec_bytes(b{i})"]
            else:
                lines.append(f"  let {'mut ' if inout else ''}{var}={self.reader(ty)}(src,mut at)")
            passed.append(f"mut {var}" if inout else var)
        call = f"{self.sig.name}({','.join(passed)})"
        if self.sig.result:
            flat = self.result.replace(" ", "")
            native = flat if flat in ("Bytes", "ByteVec") else None
            lines += [f"  let r={call}", f"  {self.shower(self.sig.result, native)}(r)"]
        else:
            lines.append(f"  {call}")
        for i, (_, ty, inout) in enumerate(self.sig.params):
            if inout:
                lines.append(f"  {self.shower(ty)}(a{i})")
        names = ",".join([self.sig.name, *sorted(self.names)])
        return (f"use submission.{{{names}}}\n{SLOP_START}{''.join(self.out)}"
                "fn main(in src:[u8])->Unit = {\n" + "\n".join(lines) + "\n}\n")


# Rust

RUST_START = """
mod trial_driver {
    use super::*;
    fn word<'a>(it: &mut dyn Iterator<Item = &'a str>) -> &'a str { it.next().unwrap() }
    fn num<T: std::str::FromStr>(it: &mut dyn Iterator<Item = &str>) -> T {
        match word(it).parse() { Ok(n) => n, Err(_) => panic!("bad number") }
    }
"""


class RustDriver:
    def __init__(self, sig, contract):
        self.sig = sig
        self.params, _ = header(contract, "verus", sig.name)

    def read(self, ty):
        kind = ty[0]
        if kind == "bool":
            return "(num::<u8>(it) != 0)"
        if kind in INTS:
            return f"num::<{kind}>(it)"
        if kind == "seq":
            return f"{{ let n: usize = num(it); let mut v = Vec::new(); for _ in 0..n {{ v.push({self.read(ty[1])}); }} v }}"
        if kind == "option":
            return f"if num::<u8>(it) == 0 {{ None }} else {{ Some({self.read(ty[1])}) }}"
        if kind == "result":
            return f"if num::<u8>(it) == 0 {{ Err({self.read(ty[2])}) }} else {{ Ok({self.read(ty[1])}) }}"
        if kind == "record":
            return f"{ty[1]} {{ {', '.join(f'{n}: {self.read(t)}' for n, t in ty[2])} }}"
        rows = [f"{i} => {ty[1]}::{n}{f'({self.read(t)})' if t else ''}" for i, (n, t) in enumerate(ty[2])]
        return f"match num::<u32>(it) {{ {', '.join(rows)}, _ => panic!() }}"

    def show(self, ty, x):
        """`x` is a place expression."""
        kind = ty[0]
        if kind == "bool":
            return f'println!("{{}}", ({x}) as u8);'
        if kind in INTS:
            return f'println!("{{}}", {x});'
        if kind == "seq":
            return f'println!("{{}}", ({x}).len()); for e in ({x}).iter() {{ {self.show(ty[1], "*e")} }}'
        if kind == "option":
            return f'match &({x}) {{ None => println!("0"), Some(e) => {{ println!("1"); {self.show(ty[1], "*e")} }} }}'
        if kind == "result":
            return (f'match &({x}) {{ Ok(e) => {{ println!("1"); {self.show(ty[1], "*e")} }}, '
                    f'Err(e) => {{ println!("0"); {self.show(ty[2], "*e")} }} }}')
        if kind == "record":
            return " ".join(self.show(t, f"({x}).{n}") for n, t in ty[2])
        rows = [f'{ty[1]}::{n}{"(e)" if t else ""} => {{ println!("{i}"); {self.show(t, "*e") if t else ""} }}'
                for i, (n, t) in enumerate(ty[2])]
        return f"match &({x}) {{ {', '.join(rows)} }}"

    def source(self):
        lines, passed, after = [], [], []
        for i, ((_, ty, inout), (_, native, _)) in enumerate(zip(self.sig.params, self.params, strict=True)):
            lines.append(f"let mut a{i} = {self.read(ty)};")
            prefix = "&mut " if native.startswith("&mut") else "&" if native.startswith("&") else ""
            passed.append(f"{prefix}a{i}")
            if inout:
                after.append(self.show(ty, f"a{i}"))
        call = f"{self.sig.name}({', '.join(passed)})"
        lines += [f"let r = {call};", self.show(self.sig.result, "r")] if self.sig.result else [f"{call};"]
        return (RUST_START + "    pub fn run() {\n        let mut s = String::new();\n"
                "        std::io::Read::read_to_string(&mut std::io::stdin(), &mut s).unwrap();\n"
                "        let it = &mut s.split_ascii_whitespace();\n        " + "\n        ".join(lines + after) +
                "\n    }\n}\nfn main() { trial_driver::run() }\n")


# Dafny

DAFNY_START = """
method DriveNum(args: seq<string>, at: nat) returns (r: int, next: nat) decreases * {
  var s := args[at];
  r := 0;
  var i := 0;
  if s[0] == '-' { i := 1; }
  while i < |s| decreases * { r := r * 10 + (s[i] as int - '0' as int); i := i + 1; }
  if s[0] == '-' { r := -r; }
  next := at + 1;
}
"""


class DafnyDriver:
    """Take the exact Dafny types from the contract, because an i32 there can be an int or a newtype."""

    def __init__(self, sig, contract):
        self.sig, self.out, self.known = sig, [], {}
        self.params, self.result = header(contract, "dafny", sig.name)
        self.contract = re.sub(r"//[^\n]*", "", contract)

    def inner(self, native):
        """The type arguments of a native type, following one synonym."""
        found = re.search(rf"\btype\s+{re.escape(native)}\s*=\s*([^\n|]+)\n", self.contract)
        if found and "<" in found[1] and ":" not in found[1]:
            native = found[1].strip()
        name, _, rest = native.partition("<")
        return name.strip(), split(rest.rstrip()[:-1]) if rest else []

    def cases(self, name, args):
        found = re.search(rf"\bdatatype\s+(?:\{{:[^}}]*\}}\s*)*{re.escape(name)}\s*(?:<([^>]*)>)?\s*=\s*", self.contract)
        if not found:
            raise BadTask(f"no datatype {name} in the Dafny contract")
        given = dict(zip([re.sub(r"\(.*?\)|^[+\-*!]", "", a).strip() for a in split(found[1] or "")], args))
        text, at, out = self.contract, found.end(), {}
        while True:
            case = re.compile(r"\s*\|?\s*(\w+)\s*").match(text, at)
            at, fields = case.end(), []
            if text[at:at + 1] == "(":
                end = at + 1
                depth = 1
                while depth:
                    depth += {"(": 1, ")": -1}.get(text[end], 0)
                    end += 1
                fields = [f.rpartition(":")[2].strip() for f in split(text[at + 1:end - 1])]
                at = end
            out[case[1]] = [given.get(f, f) for f in fields]
            if not re.compile(r"\s*\|").match(text, at):
                return out

    def reader(self, ty, native):
        key = ("read", ty, native)
        if key in self.known:
            return self.known[key]
        name = self.known[key] = f"DriveRead{len(self.known)}"
        kind = ty[0]
        base, args = self.inner(native)
        call = lambda t, n, to: f"{to}, next := {self.reader(t, n)}(args, next);"
        if kind == "bool":
            body = "var v: int; v, next := DriveNum(args, next); r := v != 0;"
        elif kind in INTS:
            body = f"var v: int; v, next := DriveNum(args, next); r := v as {native};"
        elif kind == "seq":
            body = (f"var n: int; n, next := DriveNum(args, next); var i := 0; var s: seq<{args[0]}> := [];\n"
                    f"  while i < n decreases * {{ var v: {args[0]}; {call(ty[1], args[0], 'v')} s := s + [v]; i := i + 1; }}\n")
            body += (f"  r := new {args[0]}[|s|](j requires 0 <= j < |s| => s[j]);" if base.startswith("array") else "  r := s;")
        else:
            cases = self.cases(base, args)
            if kind == "option":
                rows = [("None", []), ("Some", [ty[1]])]
            elif kind == "result":
                rows = [("Err", [ty[2]]), ("Ok", [ty[1]])]
            elif kind == "record":
                rows = [(ty[1], [t for _, t in ty[2]])]
            else:
                rows = [(n, [t] if t else []) for n, t in ty[2]]
            body = "var k := 0;" if kind == "record" else "var k: int; k, next := DriveNum(args, next);"
            for i, (case, fields) in enumerate(rows):
                own = cases[case]
                parts = [f"var f{j}: {n}; {call(t, n, f'f{j}')}" for j, (t, n) in enumerate(zip(fields, own, strict=True))]
                made = f"{base}.{case}" + (f"({', '.join(f'f{j}' for j in range(len(own)))})" if own else "")
                body += f"\n  if k == {i} {{ {' '.join(parts)} r := {made}; }}"
        self.out.append(f"method {name}(args: seq<string>, at: nat) returns (r: {native}, next: nat) decreases * {{\n"
                        f"  next := at; {body}\n}}\n")
        return name

    def show(self, ty, native, x, depth=0):
        kind = ty[0]
        if kind == "bool":
            return f'print if {x} then 1 else 0, "\\n";'
        if kind in INTS:
            return f'print {x}, "\\n";'
        base, args = self.inner(native)
        if kind == "seq":
            size, i = (f"{x}.Length" if base.startswith("array") else f"|{x}|"), f"i{depth}"
            return (f'print {size}, "\\n"; for {i} := 0 to {size} {{ {self.show(ty[1], args[0], f"{x}[{i}]", depth + 1)} }}')
        cases = self.cases(base, args)
        if kind == "record":
            v = [f"v{depth}_{j}" for j in range(len(ty[2]))]
            rows = " ".join(self.show(t, n, v[j], depth + 1) for j, ((_, t), n) in enumerate(zip(ty[2], cases[ty[1]])))
            return f"match {x} {{ case {ty[1]}({', '.join(v)}) => {rows} }}"
        named = {"option": [("None", None), ("Some", ty[1])],
                 "result": [("Err", ty[-1]), ("Ok", ty[1])]}.get(kind) or list(ty[2])
        rows = []
        for i, (case, t) in enumerate(named):
            inside = f" {self.show(t, cases[case][0], f'v{depth}', depth + 1)}" if t else ""
            rows.append(f'case {case}{f"(v{depth})" if t else ""} => print {i}, "\\n";{inside}')
        return f"match {x} {{ {' '.join(rows)} }}"

    def source(self):
        lines, passed, after = ["var next: nat := 1;"], [], []
        for i, ((_, ty, inout), (_, native, _)) in enumerate(zip(self.sig.params, self.params, strict=True)):
            lines.append(f"var a{i}: {native}; a{i}, next := {self.reader(ty, native)}(args, next);")
            passed.append(f"a{i}")
            if inout:
                after.append(self.show(ty, native, f"a{i}"))
        call = f"{self.sig.name}({', '.join(passed)})"
        lines += [f"var r := {call};", self.show(self.sig.result, self.result, "r")] if self.sig.result else [f"{call};"]
        return (DAFNY_START + "".join(self.out) + "method Main(args: seq<string>) decreases * {\n  " +
                "\n  ".join(lines + after) + "\n}\n")


DRIVERS = {"slop": SlopDriver, "verus": RustDriver, "dafny": DafnyDriver}
# Helpers can't use these names, because the driver does.
RESERVED = {"slop": {"main", "submission"}, "verus": {"main", "trial_driver", "vstd"}, "dafny": {"Main", "DriveNum"}}


def driver(task, contract, language):
    return DRIVERS[language](Signature(task), contract).source()
