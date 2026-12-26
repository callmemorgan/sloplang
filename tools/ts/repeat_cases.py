"""Check edits after which a saved state could easily give a stale answer.

    repeat_cases.py GO TOOL LIBS [--only TEXT] [--jobs N] [--in DIR]

testdata/repeat_cases.json has small projects with one or more edits each. An
edit is an object with the new text of some files in src, or null for a file to
delete. "/lib/x.ts" is beside src instead, "tsconfig" has compiler options to
add and "args" has more arguments for every run from there on. After every step
TOOL runs with TS_STATE set and must give the same text and exit status as GO,
which starts from scratch. In most cases the declarations of the changed file
stay the same, or no import leads from that file to the one with the error.

The first run has to save a state, except where "saved" is false. There an error
depends on the order in which files are checked, and TOOL must notice that.

Every case that doesn't set its own kind of modules runs a second time with ES
modules as Node has them. Then a file can take fewer things from another one
without naming them. "savedWithNode" overrides "saved" for that run.
"""
import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import resource
import subprocess
import sys
import tempfile

STACK = resource.getrlimit(resource.RLIMIT_STACK)[1]
OPTIONS = {"target": "ESNext", "module": "Preserve", "moduleResolution": "Bundler", "lib": ["ES2023"], "types": [], "strict": True, "noEmit": True,
           "resolveJsonModule": True}
CASES = json.loads((pathlib.Path(__file__).parent / "testdata/repeat_cases.json").read_text())
A = '''import { v } from "./v";
const list = [1, 2, 3];
function sum(): number { let s = 0; for (const n of list) { s += n; } return s; }
const names = new Map<string, () => string>();
export const K = "k";
export class Box { private items: number[] = []; add(n: number) { this.items.push(n); return this; } get size() { return this.items.length; } }
export function f() { interface Local { a: number } const l: Local = { a: sum() }; return l.a + v; }
export interface Size { w: number }
export function size(): Size { return { w: 1 }; }
'''
FILES = {"v.ts": "export const v = 1;\nexport const w = 2;\n", "a.ts": A, "index.ts": 'export * from "./a";\n', "f.ts": 'import { f } from "./a";\nexport const n: number = f();\n',
         "box.ts": 'import { Box } from "./index";\nexport const box = new Box();\n', "user.ts": 'import { box } from "./box";\nexport const n: number = box.size;\n',
         "all.ts": 'import * as a from "./a";\nexport const n: number = a.f();\n', "size.ts": 'import { size } from "./a";\nexport const n = size();\n'}
# How many files each edit of a.ts needs to check. The first ones are private.
EDITS = [("[1, 2, 3]", "[4, 5]", 1), ("s += n", "s += n * 2", 1), ("let s = 0", "let s = 1; void s", 1), ("function sum", "// why\nfunction sum", 1),
         ("this.items.push(n);", "this.items.push(n, n);", 1), ("a: sum()", "a: list.length", 1), ("<string, ", "<number, ", 1),
         ("const names", "const more = 1;\nconst names", 1), ('{ v } from "./v";', '{ v, w } from "./v";\nvoid w;', 1),
         # The file itself and index.ts always count if a name differs.
         ("export const K", "export const added = 1;\nexport const K", 2), ("return l.a + v", 'return l.a > 0 ? 1 : 2', 4), ("add(n: number)", "add(n: number, m = 1)", 4),
         ("w: number", "w: number; h?: number", 3), ('K = "k"', 'K = "l"', 2)]


def as_modules(steps):
    """Change a case to ES modules as in Node, or return None if it has modules of its own."""
    if "/package.json" in steps[0] or any({"module", "moduleResolution"} & set(files.get("tsconfig", {})) for files in steps):
        return None

    def named(found):
        path = found[2]
        whole = path in ("./", "../") or re.search(r"\.([cm]?[jt]sx?|json|css|html|txt|node)$", path)
        return found[0] if whole else f"{found[1]}{path}.js{found[1]}"

    modules = {"module": "NodeNext", "moduleResolution": "NodeNext"}
    out = []
    for files in steps:
        files = {name: re.sub(r"""(["'])(\.\.?/[^"'\n\s]*)\1""", named, text) if isinstance(text, str) and re.search(r"\.[cm]?[jt]sx?$", name) else text
                 for name, text in files.items()}
        if "tsconfig" in files:
            files["tsconfig"] = {**modules, **files["tsconfig"]}
        out.append(files)
    if "savedWithNode" in out[0]:
        out[0]["saved"] = out[0].pop("savedWithNode")
    return [{"/package.json": '{"type": "module"}', "tsconfig": modules, **out[0]}, *out[1:]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("go"); parser.add_argument("tool"); parser.add_argument("libs", type=pathlib.Path)
    parser.add_argument("--only", default=""); parser.add_argument("--jobs", type=int, default=2); parser.add_argument("--in", dest="folder")
    args = parser.parse_args()
    args.go, args.tool = (str(pathlib.Path(name).resolve()) for name in (args.go, args.tool))
    env = {**os.environ, "TS_LIBS": str(args.libs.resolve())}
    env.pop("TS_STATE", None)

    def run(tool, root, *extra, **more):
        ran = subprocess.run([tool, "-p", ".", "--noEmit", *extra], cwd=root, env={**env, "PWD": str(root), **more}, capture_output=True,
                             preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_STACK, (STACK, STACK)))
        notes = [line for line in ran.stderr.decode().splitlines() if line.startswith("state: ")]
        return (ran.returncode, ran.stdout.decode(), "".join(line + "\n" for line in ran.stderr.decode().splitlines() if line not in notes)), notes

    def case(name, steps, counts=()):
        """Run one case, and return what is wrong with it."""
        with tempfile.TemporaryDirectory(dir=args.folder) as work:
            root, state = pathlib.Path(work, "project"), pathlib.Path(work, "state")
            (root / "src").mkdir(parents=True)
            (root / "tsconfig.json").write_text(json.dumps({"compilerOptions": OPTIONS, "include": ["src"]}))
            wrong, results, extra = [], set(), []
            for number, files in enumerate(steps):
                for file, text in files.items():
                    if file in ("saved", "savedWithNode"):
                        continue
                    if file == "args":
                        extra = text
                        continue
                    if file == "tsconfig":
                        file, text = "/tsconfig.json", json.dumps({"compilerOptions": {**OPTIONS, **text}, "include": ["src"]})
                    path = root / (file[1:] if file.startswith("/") else "src/" + file)
                    if text is None or path.is_symlink():
                        path.unlink()
                    if text is None:
                        continue
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if isinstance(text, dict):
                        path.symlink_to(text["link"])
                    else:
                        path.write_text(text)
                want, _ = run(args.go, root, *extra)
                got, notes = run(args.tool, root, *extra, TS_STATE=str(state), SLOP_STATE_WHY="1")
                results.add(want)
                if want != got:
                    wrong.append(f"after step {number} Go says\n{want[1]}and the saved state gives\n{got[1]}{got[2]}")
                sources = any(re.search(r"\.[cm]?[jt]sx?$", path.name) for path in (root / "src").rglob("*"))
                if number == 0 and any(state.glob("*.seal")) != (should := files.get("saved", sources)):
                    wrong.append(("the first run saved nothing: " if should else "the first run shouldn't save: ") + " ".join(notes))
                if counts and number and not any(note.startswith(f"state: checked {counts[number - 1]} of") for note in notes):
                    wrong.append(f"edit {number} should check {counts[number - 1]} files: " + " ".join(notes))
            # A case can depend on the first kind of modules.
            if counts == () and len(results) == 1:
                wrong.append("no edit changes the errors")
            return wrong

    todo = [(name, steps) for name, steps in CASES.items() if args.only in name]
    todo += [(name + ", with modules as in Node", changed, None) for name, steps in todo if (changed := as_modules(steps))]
    text, edits = A, [FILES]
    for old, new, _ in EDITS:
        assert old in text, old
        text = text.replace(old, new)
        edits.append({"a.ts": text})
    if args.only in "files to check":
        todo.append(("files to check", edits, [count for _, _, count in EDITS]))
    if args.only in "wider parameter and undo":
        narrow = "export function ok(v: string): boolean { return !!v; }\n"
        wide = narrow.replace("v: string", "v: string | null")
        user = 'import { ok } from "./a";\nexport const good = ok(value);\n'
        todo.append(("wider parameter and undo",
                     [{"a.ts": narrow, "b.ts": 'const value = "x";\n' + user}, {"a.ts": wide},
                      {"a.ts": narrow}, {"a.ts": wide}, {"b.ts": "const value = null;\n" + user},
                      {"a.ts": narrow}, {"a.ts": wide}], [1, 1, 1, 1, 2, 2]))
    if args.only in "undo a widely used type":
        number = "export interface Box { x: number }\n"
        string = number.replace("number", "string")
        user = 'import { Box } from "./a";\nexport const b: Box = { x: 1 };\n'
        initial = {"a.ts": number, **{f"b{i}.ts": user for i in range(20)}}
        # Undo and redo must restore the diagnostics as well as the declarations.
        # Changing one user makes the previous project a different one.
        todo.append(("undo a widely used type",
                     [initial, {"a.ts": string}, {"a.ts": number}, {"a.ts": string},
                      {"b0.ts": user.replace("x: 1", 'x: "ok"')}, {"a.ts": number},
                      {"a.ts": string}, {"a.ts": number, "b0.ts": user}],
                     [21, 0, 0, 1, 21, 0, 21]))
    if args.only in "trailing comments on a file with errors":
        source = "export const n: string = 1;\n"
        fixed = 'export const n: string = "a";\n'
        # Neither a skipped comment nor its removal should mask the next edit.
        todo.append(("trailing comments on a file with errors",
                     [{"a.ts": text} for text in (
                         source, source + "// notes\n", source + "// later\n", source,
                         source + "// @ts-expect-error\n", fixed, fixed + "// notes\n", source,
                         source + "// " + "x" * 100 + "\n", source + "// notes\rnewName;\n")],
                     [0, 0, 0, 1, 1, 0, 1, 1, 1]))
    bad = 0
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for (name, steps, *_), wrong in zip(todo, pool.map(lambda c: case(*c), todo)):
            bad += len(wrong) > 0
            print(f"{name}: {len(steps)} runs, " + ("; ".join(wrong) if wrong else "the same as Go"), flush=True)
    print(f"{len(todo) - bad} of {len(todo)} are right")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
