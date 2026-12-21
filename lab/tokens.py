"""Compare one spelling change at a time on the same four source files."""

from pathlib import Path
import re
import tiktoken


def ungroup(text):
    def expand(m):
        mode, a, b = m.groups()
        return f"{mode}{a}:u32,{mode}{b}:u32"

    return re.sub(r"\((mut |)(\w+) (\w+):u32", lambda m: "(" + expand(m), text)


def short(text):
    # Consume line comments and quoted strings whole, including escaped quotes.
    tokens = r'//[^\r\n]*|"(?:\\[^\r\n]|[^"\\\r\n])*"?|\b(?:requires|ensures)\b'
    names = {"requires": "req", "ensures": "ens"}
    return re.sub(tokens, lambda match: names.get(match[0], match[0]), text)


def braces(text):
    return re.sub(r" then ([\w+-]+) else ([\w+-]+)", r" {\1} else {\2}", text)


def spaces(text):
    return re.sub(r"([+*/]|-(?!>))", r" \1 ", text)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent.parent / "examples"
    files = [(folder / f"{name}.slop").read_text(encoding="utf-8")
             for name in ("mid", "advance", "gap", "transfer")]
    encodings = [tiktoken.get_encoding(n) for n in ("o200k_base", "cl100k_base")]
    print("spelling                ", *(e.name for e in encodings))
    for label, change in [
        ("as written", lambda s: s),
        ("repeat parameter types", ungroup),
        ("req and ens", short),
        ("braced branches", braces),
        ("space arithmetic", spaces),
        ("all changes", lambda s: spaces(braces(short(ungroup(s))))),
    ]:
        print(f"{label:24}", *(sum(len(e.encode(change(s))) for s in files) for e in encodings))
