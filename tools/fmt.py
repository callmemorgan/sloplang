"""Format Slop files in place, or report what would change."""

import argparse
import contextlib
import difflib
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if os.name == "nt":
    from lab import win_files
    from lab.win32 import native
    FORMATTER = native("slop-fmt")
else:
    FORMATTER = ROOT / "build/slop-fmt"


class Failed(Exception):
    """A problem with one file. The others can still be formatted."""


class Stopped(Exception):
    """A problem that affects every file."""


def layout(source, name):
    """The formatter reads and writes bytes. It never sees a path."""
    try:
        result = subprocess.run([FORMATTER], input=source, capture_output=True, check=False)
    except FileNotFoundError:
        raise Stopped(f"cannot find {FORMATTER}. Run make check.") from None
    except OSError as error:
        raise Stopped(f"cannot run {FORMATTER}: {error.strerror}") from None
    if result.returncode:
        reason = result.stderr.decode(errors="replace").strip() or f"the formatter exited with {result.returncode}"
        raise Failed(name + (":" if re.match(r"\d+:\d+: ", reason) else ": ") + reason)
    return result.stdout


def files(paths, report):
    """Yield each file once. Search directories without following links."""
    seen = set()
    for path in paths:
        if os.name == "nt":
            try:
                win_files.unlinked(path)
            except OSError as error:
                report(path, error)
                continue
        found = [path]
        if os.path.isdir(path):
            found = []
            for folder, inner, names in os.walk(path, onerror=lambda error: report(error.filename, error)):
                inner[:] = sorted(name for name in inner if not name.startswith(".")
                                  and not (os.name == "nt" and win_files.reparse(os.path.join(folder, name))))
                entries = [os.path.join(folder, name) for name in sorted(names)
                           if name.endswith(".slop") and not name.startswith(".")]
                # Reading a file that cannot even be examined reports the reason.
                found += [entry for entry in entries if not os.path.islink(entry) and not (os.name == "nt" and win_files.reparse(entry))
                          and (os.path.isfile(entry) or not os.path.exists(entry))]
        for item in found:
            key = os.path.realpath(item)
            if key not in seen:
                seen.add(key)
                yield item


def stage(path, after, prefix=".slop-fmt-"):
    """Write the new contents beside a file, with the same owner and permissions."""
    if os.name == "nt":
        win_files.unlinked(path)
    target = os.path.realpath(path)
    old = os.stat(target)
    if not stat.S_ISREG(old.st_mode):
        raise Failed(f"{path}: not a regular file")
    if not os.access(target, os.W_OK):
        raise Failed(f"{path}: the file is read-only")
    descriptor, staged = tempfile.mkstemp(prefix=prefix, dir=os.path.dirname(target))
    try:
        with open(descriptor, "wb") as out:
            out.write(after)
            out.flush()
            if os.name != "nt":
                new = os.fstat(out.fileno())
                if (new.st_uid, new.st_gid) != (old.st_uid, old.st_gid):
                    os.fchown(out.fileno(), old.st_uid, old.st_gid)
                os.fchmod(out.fileno(), stat.S_IMODE(old.st_mode))
                # On Linux an access control list is one of these attributes.
                for key in os.listxattr(target) if hasattr(os, "listxattr") else ():
                    os.setxattr(out.fileno(), key, os.getxattr(target, key))
            os.fsync(out.fileno())
    except BaseException:
        discard(staged)
        raise
    return staged


def discard(staged):
    with contextlib.suppress(FileNotFoundError):
        os.unlink(staged)


def replace(path, before, after):
    """Swap in the whole file at once, unless someone else changed it."""
    staged = stage(path, after)
    try:
        current = win_files.read(path) if os.name == "nt" else Path(path).read_bytes()
        if current != before:
            raise Failed(f"{path}: the file changed while it was being formatted")
        if os.name == "nt":
            win_files.replace(staged, path)
        else:
            os.replace(staged, os.path.realpath(path))
    except BaseException:
        discard(staged)
        raise


def patch(before, after, name):
    old, new = (re.findall(rb"[^\n]*\n|[^\n]+", text) for text in (before, after))
    # A tab ends a name that has a space in it, as in the output of diff -u.
    label = os.fsencode(name) + (b"\t" if " " in name else b"")
    for line in difflib.diff_bytes(difflib.unified_diff, old, new, label, label):
        yield line if line.endswith(b"\n") else line + b"\n\\ No newline at end of file\n"


def path_name(text):
    if not text:
        raise argparse.ArgumentTypeError("a path cannot be empty")
    return text


def main():
    parser = argparse.ArgumentParser(prog="slop fmt", description=__doc__,
                                     epilog="Without a path, format standard input to standard output.")
    parser.add_argument("paths", metavar="PATH", nargs="*", type=path_name, help="a file, or a directory to search for .slop files")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="list files that need formatting and exit with status 1")
    mode.add_argument("--diff", action="store_true", help="print the changes and exit with status 1")
    args = parser.parse_args()
    if sys.stdout is None or sys.stdin is None:
        raise Stopped("standard input and output must be open")
    watch = args.check or args.diff
    out, changed, failed = sys.stdout.buffer, False, False

    def report(name, problem):
        nonlocal failed
        failed = True
        text = f"{os.fsdecode(name)}: {problem.strerror}" if isinstance(problem, OSError) else str(problem)
        sys.stderr.buffer.write(os.fsencode(text) + b"\n")
        sys.stderr.flush()

    for path in files(args.paths, report) if args.paths else [None]:
        name = "<stdin>" if path is None else path
        try:
            if path is None:
                before = sys.stdin.buffer.read()
            else:
                before = win_files.read(path) if os.name == "nt" else Path(path).read_bytes()
            after = layout(before, name)
            if path is not None and before != after and not watch:
                replace(path, before, after)
        except (Failed, OSError) as error:
            report(name, error)
            continue
        if path is None and not watch:
            out.write(after)
        elif before != after:
            changed = True
            if args.diff:
                out.writelines(patch(before, after, name))
            else:
                out.write((b"" if args.check else b"formatted ") + os.fsencode(name) + b"\n")
            # A run that is stopped early has still said what it did.
            out.flush()
    out.flush()
    return 2 if failed else int(changed and watch)


if __name__ == "__main__":
    # An ordinary request to stop also removes the file being staged.
    for number in (signal.SIGTERM, signal.SIGBREAK if os.name == "nt" else signal.SIGHUP):
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, lambda number, frame: sys.exit(128 + number))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:
        # Nothing reads the output any more, as in "slop fmt --diff . | head".
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.exit(141)
    except (Stopped, OSError) as error:
        text = str(error) if isinstance(error, Stopped) else f"cannot write the output: {error.strerror}"
        sys.stderr.write(f"slop fmt: {text}\n")
        # Do not try to flush the same output again on the way out.
        with contextlib.suppress(OSError, AttributeError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.exit(2)
