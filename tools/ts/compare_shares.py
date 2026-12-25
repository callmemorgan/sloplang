"""Check projects whose errors depend on how the files are shared out.

    compare_shares.py GO SLOP LIBS [--keep DIR]

Go gives the files to four checkers. Slop uses eight when the computer has them,
but only if that can't change the errors. In each project here, the errors do
depend on it. The script checks that Go prints something else with another number
of checkers, then runs Slop on one to eight processors. Every run must print what
Go prints by default and write the same JavaScript.
"""
import argparse
import json
import os
import pathlib
import resource
import shutil
import subprocess
import sys
import tempfile

OPTIONS = {"strict": True, "skipLibCheck": True, "module": "esnext", "moduleResolution": "bundler", "target": "es2020",
           "types": [], "lib": ["es2020"], "rootDir": "src", "outDir": "out"}
# Eight checkers don't start for a small project, so each one gets a long file.
FILLER = "".join(f"export const n{i}: number[] = [{i}, {i} + 1];\n" for i in range(9000))


def projects():
    """Give the name, the options and the files of each project."""
    # Which alias becomes any depends on the one that the checker reaches first.
    alias = {"lib.d.ts": "export type A = [B] extends [string] ? C : C;\nexport type B = A;\nexport type C = [B] extends [string] ? 1 : 2;\n"}
    for i in range(9):
        if i < 3:
            alias[f"x{i}.ts"] = f'import {{ A }} from "./lib";\nexport const p{i} = null! as A;\n'
        alias[f"y{i}.ts"] = f'import {{ C }} from "./lib";\nexport const s{i}: string = null! as C;\n'
    yield "aliases in a circle", {}, alias
    # The same for the types that functions return. Without strict there is no
    # error about the circle itself.
    calls = {"m.ts": "export function a(n: number) { return n > 0 ? b(n) : c(n); }\nexport function b(n: number) { return a(n - 1); }\n"
                     "export function c(n: number) { return b(n) ? 1 : 2; }\n"}
    for i in range(10):
        calls[f"x{i}.ts"] = f'import {{ a, c }} from "./m";\na({i});\nexport const s{i}: string = c({i});\n'
        calls[f"y{i}.ts"] = f'import {{ c }} from "./m";\nexport const t{i}: string = c({i});\n'
    yield "functions in a circle", {"strict": False}, calls
    # A checker reports a type that goes too deep once, where it first needs it.
    deep = {"t.ts": 'export type L<T, N extends unknown[] = []> = N["length"] extends 2000 ? N : L<T, [...N, T]>;\n'}
    for i in range(12):
        deep[f"x{i}.ts"] = f'import type {{ L }} from "./t";\nexport const v{i}: L<1> = null!;\nexport const n{i}: number = v{i};\n'
    yield "a type that goes too deep", {}, deep
    # An enum that isn't finished yet has members without a value.
    enums = {"a.ts": 'import { B } from "./b";\nexport enum A { x = 1, z = B.w }\n', "b.ts": 'import { A } from "./a";\nexport enum B { y = A.x, w = 2 }\n'}
    for i in range(10):
        enums[f"x{i}.ts"] = f'import {{ A }} from "./a";\nexport const p{i}: A.z = {i};\n'
        enums[f"y{i}.ts"] = f'import {{ B }} from "./b";\nexport const q{i}: B.y = {i};\n'
    yield "enums in a circle", {}, enums
    # The default that is needed first gets the other one, which then has none.
    default = {"lib.d.ts": "export interface A<T = B> { a: T }\nexport interface B<T = A> { b: T }\n"}
    for i in range(10):
        default[f"x{i}.ts"] = f'import type {{ A }} from "./lib";\nexport const a{i}: 1 = null! as A;\n'
        default[f"y{i}.ts"] = f'import type {{ B }} from "./lib";\nexport const b{i}: 1 = null! as B;\n'
    yield "defaults in a circle", {}, default
    # Which way T0<A> and T1<A> can be assigned depends on the one that is first.
    variance = {"t.ts": 'import type { T0 } from "./u";\nexport interface T1<A> { m0: A; m7?: (T0<(x: A) => void>) | undefined }\n',
                "u.ts": 'import type { T1 } from "./t";\nexport interface T0<A> { m00: T1<A> }\n'}
    for i in range(8):
        variance[f"x{i}.ts"] = f'import type {{ T0 }} from "./u";\nexport const x{i}: T0<never> = null! as T0<"a">;\n'
        variance[f"y{i}.ts"] = f'import type {{ T1 }} from "./t";\nexport const y{i}: T1<unknown> = null! as T1<"a">;\n'
    yield "variances in a circle", {}, variance
    # A private member counts as used if the same checker saw another file use it.
    private = {}
    for i in range(16):
        private[f"a{i}.ts"] = f'import "./b{i}";\nexport class A{i} {{ private secret = 1; }}\n'
        private[f"b{i}.ts"] = f'import {{ A{i} }} from "./a{i}";\nexport const n{i}: number = new A{i}()["secret"];\n'
    yield "a private member that another file reads", {"noUnusedLocals": True}, private
    # Checking one script can find an error in another one before its own check.
    early = {}
    for i in range(12):
        early[f"a{i}.ts"] = f"function f{i}() {{ return shared{i}; }}\n"
        early[f"b{i}.ts"] = f"var shared{i};\nshared{i} = 1;\n"
    yield "an error in another file", {}, early
    # Go gives up on the flow of a file like this one and of all files after it.
    flow = {"a.ts": "let x = Math.random(), y = 0;\n" + "if (x === 1) { y++ }\n" * 2500 + "export {};\n"}
    for i in range(12):
        flow[f"b{i}.ts"] = f'export {{}};\nlet s: string | number = Math.random() > 1 ? "a" : 1;\nif (typeof s === "string") {{ const n{i}: number = s; }}\n'
    yield "a flow that is too long", {}, flow


def deep_stack():
    hard = resource.getrlimit(resource.RLIMIT_STACK)[1]
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))


def run(tool, where, libs, options=(), processors=None):
    def start():
        deep_stack()
        if processors:
            os.sched_setaffinity(0, processors)
    out = pathlib.Path(where, "out")
    shutil.rmtree(out, ignore_errors=True)
    done = subprocess.run([tool, *options], cwd=where, capture_output=True, timeout=300,
                          env={**os.environ, "TS_LIBS": libs}, preexec_fn=start)
    return done.returncode, done.stdout, done.stderr, {f.name: f.read_bytes() for f in out.glob("*.js")}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("go")
    parser.add_argument("slop")
    parser.add_argument("libs")
    parser.add_argument("--only", default="", help="only projects with this in their name")
    parser.add_argument("--keep", help="leave the projects in this directory")
    args = parser.parse_args()
    go, slop, libs = (str(pathlib.Path(p).resolve()) for p in (args.go, args.slop, args.libs))
    mine = sorted(os.sched_getaffinity(0))
    counts = [n for n in (1, 2, 4, 7, 8) if n <= len(mine)]
    if counts[-1] < 8:
        sys.exit("this check needs eight processors")
    bad = 0
    with tempfile.TemporaryDirectory() as temp:
        for name, options, files in projects():
            if args.only not in name:
                continue
            where = pathlib.Path(args.keep or temp, name.replace(" ", "-"))
            (where / "src").mkdir(parents=True, exist_ok=True)
            (where / "tsconfig.json").write_text(json.dumps({"compilerOptions": {**OPTIONS, **options}, "include": ["src"]}))
            for file, text in {**files, "filler.ts": FILLER}.items():
                (where / "src" / file).write_text(text)
            want = run(go, where, libs)
            check = run(go, where, libs, ("--noEmit",)) == run(slop, where, libs, ("--noEmit",))
            others = [n for n in (1, 2, 3, 6, 8) if run(go, where, libs, ("--checkers", str(n))) != want]
            wrong = [n for n in counts if run(slop, where, libs, processors=set(mine[:n])) != want]
            bad += not others or bool(wrong) or not check or len(want[3]) < len(files) - 1
            print(f"{name}: {want[1].count(b': error TS')} errors, other errors from Go with {others or 'no other number of'} checkers, "
                  + ("SLOP DIFFERS with --noEmit" if not check else f"SLOP DIFFERS on {wrong} processors" if wrong else f"Slop is the same on {counts} processors"), flush=True)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
