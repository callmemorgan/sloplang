"""Paths and runtime signatures shared by the bootstrap and editing tools."""

import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "compiler" / "tokenizer.slop"


def compiler_path(compiler=None):
    """Resolve a command before changing cwd or clearing PATH in a child."""
    if compiler is None:
        compiler = os.environ.get("SLOPC") or HERE.parent / "build/slopc"
    raw = os.fspath(compiler)
    if not os.path.dirname(raw):
        found = shutil.which(raw)
        if found is None:
            raise FileNotFoundError(f"compiler not found on PATH: {raw}")
        raw = found
    return Path(raw).resolve()


def source_paths(root, pattern):
    """Ignore editor files and hidden directories in source inventories."""
    return sorted(path for path in root.glob(pattern)
                  if not any(p.startswith(".") for p in path.relative_to(root).parts))


def compiler_files(root=HERE.parent):
    # Match the order and dotfile exclusion of compiler/*.slop in Make.
    front = {"tokenizer.slop": 0, "parser.slop": 1}
    return sorted(source_paths(root / "compiler", "*.slop"), key=lambda path: front.get(path.name, 2))


def compiler_source():
    return b"".join(path.read_bytes() for path in compiler_files()).decode("utf-8")


def lower_previous(source, compiler):
    """Build the live parser and syntax adapter with the selected historical compiler."""
    files = [*compiler_files()[:2], HERE / "legacy/lower.slop"]
    adapter = b"".join(path.read_bytes() for path in files)
    with tempfile.TemporaryDirectory() as tmp:
        # Both stages run away from the checkout with no other compiler on PATH.
        env = {"PATH": tmp}
        code = subprocess.check_output([*compiler, "--compiler"], input=adapter,
                                       cwd=tmp, env=env, timeout=30)
        exe = Path(tmp) / "lower"
        subprocess.run([*shlex.split(os.environ.get("CC", "cc")), "-std=c11", "-Ibootstrap",
                        "-pthread", "-x", "c", "-", "-lm", "-o", exe],
                       cwd=HERE.parent, input=code, check=True, timeout=60)
        return subprocess.check_output([exe], input=source, cwd=tmp, env=env, timeout=30)


def previous_source(compiler=None):
    """Match make build/previous for cross-checks with the earlier C host."""
    if compiler is None:
        compiler = [compiler_path()]
    parts = [path for path in compiler_files()
             if path.name != "templates.slop" and not path.name.startswith("host_")]
    source = b"".join(path.read_bytes() for path in [*parts, HERE / "legacy/lookups.slop"])
    return lower_previous(source, compiler)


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
SYSTEM = {
    "stdin_chunk": (["usize"], "Bytes"),
    "unix_seconds": ([], "usize"),
    "tree_mtime": (["PathTree", "usize"], "usize"),
    "tree_mtime_ns": (["PathTree", "usize"], "usize"),
    "stat_path": (["Bytes", "Words"], "usize"),
    "state_open": (["WordHeap", "WordMap"], "usize"),
    "state_save": (["WordHeap", "WordMap", "Bytes", "Bool", "Bytes", "usize"], "Bool"),
    "state_wanted": ([], "Bool"),
    "state_changes": ([], "Bytes"),
    "state_restart": ([], "Unit"),
    "state_hash": (["Bytes"], "Bytes"),
    "real_path": (["Bytes"], "Bytes"),
    "try_mapping": (["Bytes"], "FileMapping"),
    "mapping_bytes": (["FileMapping"], "Bytes"),
    "mapping_error": (["FileMapping"], "usize"),
    "open_input": (["Bytes"], "Input"),
    "input_reopen": (["Input", "Bytes"], "Unit"),
    "input_error": (["Input"], "usize"),
    "input_chunk": (["Input", "usize"], "Bytes"),
    "input_close": (["Input"], "Unit"),
    "strings": ([], "Strings"),
    "text_set": (["Strings", "usize", "Bytes"], "Unit"),
    "text_get": (["Strings", "usize"], "Bytes"),
    "text_append": (["Buffer", "Strings", "usize"], "Unit"),
    "text_length": (["Strings", "usize"], "usize"),
    "buf_take_bytes": (["Buffer"], "Bytes"),
    "count_byte": (["Bytes", "u8"], "usize"),
    "scan_tree_limited": (["Bytes", "usize", "usize", "usize"], "PathTree"),
    "scan_tree_rules": (["Bytes", "usize", "usize", "usize", "usize", "Bytes"], "PathTree"),
    "byte_vec": ([], "ByteVec"),
    "vec_len": (["ByteVec"], "usize"),
    "vec_push": (["mut ByteVec", "u8"], "Unit"),
    "vec_extend": (["mut ByteVec", "Bytes"], "Unit"),
    "vec_clear": (["mut ByteVec"], "Unit"),
    "vec_bytes": (["ByteVec"], "Bytes"),
    "vec_view": (["ByteVec"], "ByteView"),
    "view_bytes": (["ByteView"], "Bytes"),
    "print_view": (["ByteView"], "Unit"),
    "usize_max": ([], "usize"),
    "map_file": (["Bytes"], "Bytes"),
    "map_add": (["WordMap", "Bytes", "usize"], "Unit"),
    "read_prefix": (["Bytes", "usize"], "Bytes"),
    "argc": ([], "usize"),
    "arg": (["usize"], "Bytes"),
    "read_file": (["Bytes"], "Bytes"),
    "read_into": (["Buffer", "Bytes"], "usize"),
    "err_line": (["Bytes"], "Unit"),
    "err_bytes": (["Bytes"], "Unit"),
    "write_num": (["usize"], "Unit"),
    "write_byte": (["u8"], "Unit"),
    "narrow": (["usize"], "u8"),
    "number_text": (["usize"], "Bytes"),
    "find_byte": (["Bytes", "usize", "u8"], "usize"),
    "find_bytes": (["Bytes", "usize", "Bytes"], "usize"),
    "find_any": (["Bytes", "usize", "Bytes"], "usize"),
    "skip_any": (["Bytes", "usize", "Bytes"], "usize"),
    "skip_range": (["Bytes", "usize", "u8", "u8"], "usize"),
    "mark_byte": (["Bytes", "usize", "u8"], "u64"),
    "mark_any": (["Bytes", "usize", "Bytes"], "u64"),
    "trailing_zeros": (["u64"], "usize"),
    "ascii_eq": (["Bytes", "Bytes"], "Bool"),
    "compare_bytes": (["Bytes", "Bytes"], "usize"),
    "join_bytes": (["Bytes", "Bytes"], "Bytes"),
    "parse_num": (["Bytes"], "usize"),
    "real": (["usize"], "f64"),
    "real_uint": (["f64"], "usize"),
    "real_fits": (["f64"], "Bool"),
    "real_finite": (["f64"], "Bool"),
    "real_trunc": (["f64"], "f64"),
    "real_pow": (["f64", "f64"], "f64"),
    "real_rem": (["f64", "f64"], "f64"),
    "real_lo": (["f64"], "usize"),
    "real_hi": (["f64"], "usize"),
    "real_bits": (["usize", "usize"], "f64"),
    "real_end": (["Bytes"], "usize"),
    "parse_real": (["Bytes"], "f64"),
    "real_text": (["f64"], "Bytes"),
    "real_format": (["f64", "Bytes", "usize"], "Bytes"),
    "pcre_available": ([], "Bool"),
    "assert": (["Bool", "Bytes"], "Unit"),
    "is_ascii": (["Bytes"], "Bool"),
    "find_non_ascii": (["Bytes", "usize"], "usize"),
    "find_ascii_fold": (["Bytes", "usize", "Bytes"], "usize"),
    "regex_compile": (["Bytes", "Bool"], "Pattern"),
    "regex_test": (["Pattern", "Bytes"], "Bool"),
    "regex_start": (["Pattern", "Bytes", "usize"], "usize"),
    "regex_end": (["Pattern", "Bytes", "usize"], "usize"),
    "glob_test": (["Bytes", "Bytes", "Bool"], "Bool"),
    "buffer": ([], "Buffer"),
    "buf_push": (["Buffer", "u8"], "Unit"),
    "buf_truncate": (["Buffer", "usize"], "Unit"),
    "buf_append": (["Buffer", "Bytes"], "Unit"),
    "buf_clear": (["Buffer"], "Unit"),
    "buf_size": (["Buffer"], "usize"),
    "buf_bytes": (["Buffer"], "Bytes"),
    "buf_write": (["Buffer"], "Unit"),
    "words": (["usize"], "Words"),
    "word_len": (["Words"], "usize"),
    "word_get": (["Words", "usize"], "usize"),
    "word_set": (["Words", "usize", "usize"], "Unit"),
    "word_push": (["Words", "usize"], "Unit"),
    "word_pop": (["Words"], "usize"),
    "word_heap": (["usize"], "WordHeap"),
    "heap_len": (["WordHeap"], "usize"),
    "heap_get": (["WordHeap", "usize"], "usize"),
    "heap_set": (["WordHeap", "usize", "usize"], "Unit"),
    "heap_share": (["WordHeap", "WordMap", "usize"], "Bool"),
    "heap_part": (["WordHeap", "usize"], "usize"),
    "heap_add": (["WordHeap", "usize", "usize"], "usize"),
    "heap_wait": (["WordHeap", "usize", "usize"], "usize"),
    "heap_swap": (["WordHeap", "usize", "usize", "usize"], "Bool"),
    "word_map": ([], "WordMap"),
    "map_len": (["WordMap"], "usize"),
    "map_get": (["WordMap", "Bytes"], "usize"),
    "map_number": (["WordMap", "Bytes"], "usize"),
    "map_has": (["WordMap", "Bytes"], "Bool"),
    "map_put": (["WordMap", "Bytes", "usize"], "Unit"),
    "map_key": (["WordMap", "usize"], "Bytes"),
    "scan_tree": (["Bytes", "usize", "usize"], "PathTree"),
    "tree_len": (["PathTree"], "usize"),
    "tree_kind": (["PathTree", "usize"], "usize"),
    "tree_path": (["PathTree", "usize"], "Bytes"),
    "tree_name": (["PathTree", "usize"], "Bytes"),
    "tree_parent": (["PathTree", "usize"], "usize"),
    "tree_depth": (["PathTree", "usize"], "usize"),
    "tree_error": (["PathTree", "usize"], "usize"),
    "tree_size": (["PathTree", "usize"], "usize"),
    "tree_blocks": (["PathTree", "usize"], "usize"),
    "tree_dev": (["PathTree", "usize"], "usize"),
    "tree_inode": (["PathTree", "usize"], "usize"),
    "tree_links": (["PathTree", "usize"], "usize"),
    "tree_mode": (["PathTree", "usize"], "usize"),
    "tree_bytes": (["PathTree", "usize"], "Bytes"),
    "rfind_byte": (["Bytes", "usize", "u8"], "usize"),
    "stdin_is_pipe": ([], "Bool"),
    "stdout_is_tty": ([], "Bool"),
    "flush_stdout": ([], "Unit"),
    "stdout_bytes": ([], "usize"),
    "env_value": (["Bytes"], "Bytes"),
    "unpack": (["Bytes"], "Bytes"),
    "working_dir": ([], "Bytes"),
    "monotonic_ms": ([], "usize"),
    "error_text": (["usize"], "Bytes"),
    "tree_empty": (["PathTree", "usize"], "Bool"),
    "find_control": (["Bytes", "usize", "u8", "u8"], "usize"),
    "regex_found": (["Pattern", "Bytes", "usize"], "Bool"),
    "pcre_compile": (["Bytes", "Bool"], "Pattern"),
    "regex_error": (["Bytes", "Bool"], "Bytes"),
    "pcre_error": (["Bytes", "Bool"], "Bytes"),
    "pcre_bytes_compile": (["Bytes", "Bool"], "Pattern"),
    "pcre_bytes_error": (["Bytes", "Bool"], "Bytes"),
    "regex_capture_start": (["Pattern", "Bytes", "usize", "usize"], "usize"),
    "regex_capture_end": (["Pattern", "Bytes", "usize", "usize"], "usize"),
    "word_truncate": (["Words", "usize"], "Unit"),
}
# The private ABI is checked separately. Application code only sees the
# public functions in the owning modules, including in Focus queries.
NATIVE_ONLY = {
    "history_stamp": ([], "usize"),
    "crew_start": (["usize", "usize", "Bool"], "usize"),
    "crew_owner": ([], "0Vusize"),
    "crew_reserve": (["usize"], "0Vusize"),
    "crew_capacity": (["usize"], "usize"),
    "crew_available": (["usize"], "usize"),
    "crew_pending": (["usize"], "usize"),
    "crew_storage": (["usize"], "usize"),
    "crew_push": (["usize", "usize", "u32", "usize"], "Bool"),
    "crew_room": (["usize", "usize"], "usize"),
    "crew_send": (["usize", "usize"], "usize"),
    "crew_wait": (["usize", "usize"], "usize"),
    "crew_field": (["usize"], "usize"),
    "crew_cancel": (["usize", "usize"], "Bool"),
    "crew_stop": (["usize"], "Unit"),
    "crew_receive": ([], "Bytes"),
    "crew_number": ([], "usize"),
    "crew_reply": (["Bool", "usize"], "Unit"),
    "crew_mark": (["usize", "Bool"], "Unit"),
    "crew_rows": (["usize"], "Bytes"),
    "crew_hit": (["usize"], "Bool"),
    "crew_count": (["Bytes"], "usize"),
    "crew_tag": (["Bytes", "usize"], "u32"),
    "crew_value": (["Bytes", "usize"], "usize"),
    "inspect_regular": (["Bytes", "Words"], "Input"),
    "inspect_link": (["Bytes", "Words"], "Bytes"),
    "file_stage": (["Bytes"], "FileSink"),
    "file_stage_error": (["FileSink"], "usize"),
    "file_stage_write": (["FileSink", "Bytes"], "usize"),
    "file_stage_finish": (["FileSink", "Bool"], "usize"),
    "file_replace_sync": (["Bytes", "Bytes"], "usize"),
    "file_walk_status": (["Words"], "Bytes"),
    "directory_create": (["Bytes"], "usize"),
    "proc_batch": (["Strings", "Words", "Strings", "usize", "Words", "Strings", "Strings"], "usize"),
    "proc_batch_in": (["Strings", "Words", "Strings", "Words", "Strings", "usize",
                       "Words", "Strings", "Strings"], "usize"),
    "proc_capture_for": (["Strings", "usize", "Bytes", "Buffer", "Buffer", "usize"], "usize"),
    "proc_capture_in": (["Bytes", "Strings", "usize", "Bytes", "Buffer", "Buffer", "usize"], "usize"),
    "proc_capture": (["Strings", "usize", "Bytes", "Buffer", "Buffer"], "usize"),
    "proc_pool_open": (["Words", "usize"], "usize"),
    "proc_pool_submit": (["Words", "usize", "Strings", "usize", "Bytes", "usize"], "usize"),
    "proc_pool_wait": (["Words", "usize", "Bool", "Words", "Buffer", "Buffer"], "usize"),
    "proc_pool_cancel": (["Words", "usize"], "usize"),
    "proc_pool_close": (["Words"], "usize"),
}
BUILTINS.update(SYSTEM)

# The portable standard library builds below the ordinary program prelude.
# Its own exported functions cannot silently resolve to a previous header.
CORE = {name: BUILTINS[name] for name in (
    "find_non_ascii", "usize_max", "widen", "narrow",
    "byte_vec", "vec_push", "vec_extend", "vec_bytes",
)}
CORE["core_require"] = (["Bool", "Bytes"], "Unit")
CURSOR = {
    "at": (["in Parser", "Bytes"], "Bool"),
    "ahead": (["in Parser", "Bytes"], "Bool"),
    "after_brackets": (["in Parser", "Bytes"], "Bool"),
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
    "generic_count": (["in Compiler"], "usize"),
    "copied_pattern": (["in Compiler"], "usize"),
    "copy_pattern": (["mut Compiler", "usize", "usize"], "Unit"),
    "generic_at": (["in Compiler", "usize"], "usize"),
    "template_of": (["in Compiler", "usize"], "usize"),
    "enclosing": (["in Compiler", "usize"], "usize"),
    "instance": (["in Compiler", "usize"], "usize"),
    "type_arg": (["in Compiler", "usize", "usize"], "Bytes"),
    "detach_template": (["mut Compiler", "usize"], "Unit"),
    "instantiate": (["mut Compiler", "usize"], "Unit"),
    "begin_types": (["mut Compiler", "usize", "usize"], "Unit"),
    "assign_type": (["mut Compiler", "usize", "usize", "Bytes"], "Unit"),
    "rename_node": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "begin_reuse": (["mut Compiler"], "Unit"),
    "cached": (["in Compiler", "usize"], "Bytes"),
    "write_real": (["mut Compiler", "usize"], "Unit"),
    "via": (["mut Compiler", "Bytes"], "Unit"),
    "local_name": (["in Compiler", "usize"], "Bytes"),
    "specialize": (["mut Compiler", "usize"], "Unit"),
    "section": (["mut Compiler", "usize"], "Unit"),
    "relative_id": (["in Compiler", "usize"], "usize"),
    "wasm_mode": (["in Compiler"], "Bool"),
    "index_mode": (["in Compiler"], "Bool"),
    "record_limit": (["in Compiler"], "usize"),
    "number_of": (["in Compiler", "usize"], "usize"),
    "note_number": (["mut Compiler", "usize", "usize"], "Unit"),
    "module_count": (["in Compiler"], "usize"),
    "module_root": (["in Compiler", "usize"], "usize"),
    "module_of": (["in Compiler", "usize"], "usize"),
    "use_target": (["in Compiler", "usize"], "usize"),
    "is_public": (["in Compiler", "usize"], "Bool"),
    "source_start": (["in Compiler", "usize"], "usize"),
    "source_end": (["in Compiler", "usize"], "usize"),
    "original": (["in Compiler", "usize"], "Bytes"),
    "lookup": (["in Compiler", "usize", "Bytes", "Bool"], "usize"),
    "add_binding": (["mut Compiler", "usize", "Bytes", "Bool", "usize"], "Unit"),
    "qualify": (["mut Compiler", "usize", "usize"], "Unit"),
    "tag": (["in Compiler", "usize"], "Bytes"),
    "text": (["in Compiler", "usize"], "Bytes"),
    "arity": (["in Compiler", "usize"], "usize"),
    "child": (["in Compiler", "usize", "usize"], "usize"),
    "root": (["in Compiler"], "usize"),
    "note": (["mut Compiler", "usize", "Bytes"], "Unit"),
    "problem": (["mut Compiler", "usize", "usize", "usize", "Bytes", "Bytes", "Bytes",
                 "Bytes", "Bytes", "usize"], "Unit"),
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

# The live compiler defines the old CURSOR and COMPILER operations in Slop.
# Keep the older dictionaries above only for the frozen first-build checks.
COMPILER_SERVICES = {"compiler_image": ([], "Bytes")}
HOST = {
    "ensure": (["Bool", "Bytes"], "Unit"),
    "reject": ([], "Unit"),
    "stop_usage": ([], "Unit"),
    "word_limit": ([], "usize"),
    "read_octet": ([], "usize"),
    "input_bytes": ([], "Bytes"),
    "utf8_bad_end": (["Bytes"], "usize"),
    "hex_real": (["Bytes"], "Bytes"),
    "is_directory": (["Bytes"], "Bool"),
    "checked_read": (["Bytes", "Bool"], "SourceRead"),
    "token_tag": (["Token"], "Bytes"),
    "token_end": (["Token"], "usize"),
    "make_mark": (["usize", "usize"], "Mark"),
    "mark_start": (["Mark"], "usize"),
    "mark_count": (["Mark"], "usize"),
    "baseline": ([], "in Compiler"),
    "parse_input": (["mut Compiler"], "Unit"),
    "scan_into_tree": (["mut Parser", "Bytes", "usize", "usize", "usize"], "Unit"),
    "token_failure": (["mut Parser", "Bytes", "usize", "usize", "Bytes"], "Unit"),
}
HOST_RECEIVERS = {"contains", "starts_with", "parse_input", "scan_into_tree", "token_failure"}
