"""Paths and runtime signatures shared by the bootstrap and editing tools."""

from pathlib import Path


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "compiler" / "tokenizer.slop"


def compiler_files():
    # Match the native build's concatenation order.
    first = [SOURCE, SOURCE.with_name("parser.slop")]
    rest = sorted(path for path in SOURCE.parent.glob("*.slop") if path not in first)
    return first + rest


def compiler_source():
    return b"".join(path.read_bytes() for path in compiler_files()).decode("utf-8")


BUILTINS = {
    "contains": (["Bytes", "u8"], "Bool"),
    "starts_with": (["Bytes", "usize", "Bytes"], "Bool"),
    "print_line": (["Bytes"], "Unit"),
    "print_bytes": (["Bytes"], "Unit"),
    "utf8_error": (["Bytes"], "usize"),
    "report_error": (["Bytes", "usize"], "Unit"),
    "print_num": (["usize"], "Unit"),
    "widen": (["u8"], "usize"),
    "mul": (["usize", "usize"], "usize"),
    "div": (["usize", "usize"], "usize"),
    "rem": (["usize", "usize"], "usize"),
}
CURSOR = {
    "at": (["in Parser", "Bytes"], "Bool"),
    "ahead": (["in Parser", "Bytes"], "Bool"),
    "kind": (["in Parser", "Bytes"], "Bool"),
    "line_break": (["in Parser"], "Bool"),
    "wrapped": (["in Parser"], "Bool"),
    "set_wrap": (["mut Parser", "Bool"], "Unit"),
    "last_is": (["in Parser", "Bytes"], "Bool"),
    "remaining": (["in Parser"], "usize"),
    "mark": (["in Parser"], "Mark"),
    "advance": (["mut Parser"], "Unit"),
    "leaf": (["mut Parser", "Bytes"], "Unit"),
    "finish": (["mut Parser", "Mark", "Bytes"], "Unit"),
    "fail": (["mut Parser", "Bytes"], "Unit"),
}
COMPILER = {
    "tag": (["in Compiler", "usize"], "Bytes"),
    "text": (["in Compiler", "usize"], "Bytes"),
    "arity": (["in Compiler", "usize"], "usize"),
    "child": (["in Compiler", "usize", "usize"], "usize"),
    "root": (["in Compiler"], "usize"),
    "note": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "problem": (["mut Compiler", "usize", "Bytes", "Bytes", "Bytes", "Bytes", "Bytes", "usize"], "Unit"),
    "set_receiver": (["mut Compiler", "usize", "Bool"], "Unit"),
    "uses_receiver": (["in Compiler", "usize"], "Bool"),
    "type_of": (["in Compiler", "usize"], "Bytes"),
    "declare": (["mut Compiler", "Bytes", "Bytes", "Bool"], "Unit"),
    "has_self": (["in Compiler", "Bytes"], "Bool"),
    "parameter": (["mut Compiler", "Bytes"], "Unit"),
    "result_type": (["in Compiler", "Bytes"], "Bytes"),
    "arg_count": (["in Compiler", "Bytes"], "usize"),
    "arg_type": (["in Compiler", "Bytes", "usize"], "Bytes"),
    "local_count": (["in Compiler"], "usize"),
    "push_local": (["mut Compiler", "Bytes", "Bytes", "Bool"], "Unit"),
    "rewind_locals": (["mut Compiler", "usize"], "Unit"),
    "local_type": (["in Compiler", "Bytes"], "Bytes"),
    "writable": (["in Compiler", "Bytes"], "Bool"),
    "error_at": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "write": (["mut Compiler", "Bytes"], "Unit"),
    "compiler_mode": (["in Compiler"], "Bool"),
}

# These primitive signatures name their first argument self.
RECEIVERS = {"contains", "starts_with", *CURSOR, *COMPILER}
