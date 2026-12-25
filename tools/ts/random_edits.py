"""Check a saved state over a long series of random edits.

    random_edits.py GO TOOL LIBS PROJECT [--edits N] [--seed S] [--in DIR] [--kinds K,K] [--race]
                   [--arg=ARG]...

PROJECT is a directory. The script copies it, with links to its node_modules,
and edits the copy again and again. After every edit TOOL runs with TS_STATE set
and must give the same text and exit status as GO, which starts from scratch.
With --race, one or two other runs are under way during each edit, and sometimes
one of them is killed.
"""
import argparse
import collections
import os
import pathlib
import random
import re
import resource
import shutil
import struct
import subprocess
import sys
import time

STACK = resource.getrlimit(resource.RLIMIT_STACK)[1]
SWAPS = [("string", "number"), ("number", "string"), ("true", "false"), ("false", "true"), ("readonly ", ""), ("export ", ""), ("const ", "let "),
         ("private ", ""), ("?:", ":"), (": ", ": any & "), ("=> ", "=> void "), ("return ", "return void "), ("await ", ""), ("async ", ""), ("&&", "||"),
         ("===", "=="), ("null", "undefined"), ("[]", ""), ("Schema.String", "Schema.Number"), ("Effect.succeed", "Effect.fail"), ("interface ", "type "),
         ("import type", "import"), ("import ", "// import ")]

# Only the first and the third end the flow where they are called.
FLOW = ["export const stop: (x: unknown) => never = (x: unknown): never => { throw x; };", "export const stop = (x: unknown): never => { throw x; };",
        "export const stop: (x: unknown) => asserts x = (x: unknown): asserts x => { if (!x) throw x; };",
        "export const stop = (x: unknown): asserts x => { if (!x) throw x; };"]

# How often to make each kind of edit.
KINDS = {"private": 12, "export": 9, "swap": 18, "line": 6, "comment": 4, "import": 6, "syntax": 3, "back": 10, "all back": 3, "new": 3,
         "delete": 2, "rename": 2, "shadow": 2, "touch": 3, "sly": 4, "nothing": 5, "two": 4, "augment": 2, "class": 4, "folder": 1,
         "config": 1, "package": 1, "readme": 2, "global": 2, "types": 5, "json": 2,
         "flow": 5, "inside": 4, "member": 4, "namespace": 2}


class Project:
    def __init__(self, root, rng, kinds):
        self.root, self.rng, self.kinds, self.count = root, rng, kinds, 0
        self.first = {}
        for path in [*self.files(), *root.glob("src/**/*.json")]:
            self.first[path] = path.read_bytes()

    def files(self):
        out = []
        for folder, dirs, names in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if d != "node_modules" and not d.startswith("."))
            out += [pathlib.Path(folder, n) for n in sorted(names) if n.endswith((".ts", ".tsx")) and not pathlib.Path(folder, n).is_symlink()]
        return out

    def pick(self):
        # Prefer a few files, so that edits meet each other.
        files = self.files()
        return self.rng.choice(files if self.rng.random() < .5 else files[:: max(1, len(files) // 7)])

    def edit(self, stuck=False):
        """Change something. Returns a short description."""
        rng = self.rng
        self.count += 1
        n = self.count
        path = self.pick()
        name = path.relative_to(self.root)
        text = path.read_text(errors="surrogateescape")
        lines = text.split("\n")
        kind = rng.choices(list(self.kinds), self.kinds.values())[0]
        if stuck:
            kind = "all back"

        def write(new, at=path):
            at.write_text(new, errors="surrogateescape")

        if kind == "private":
            write(text + f"\nconst private_{n}: {rng.choice(['string', 'number'])} = {rng.choice(['1', repr('a')])};\n")
        elif kind == "export":
            write(text + f"\nexport const shared_{n} = {rng.choice(['1', '[1, 2]', '{ a: 1 }', '(x: number) => x'])};\n")
        elif kind == "types":
            # Change the type of something that others use.
            found = [m for m in re.finditer(r"export (?:const|function|interface|class|type) [A-Za-z]\w*", text)]
            if not found:
                return "nothing to change"
            at = rng.choice(found).end()
            many = [(a, b) for a, b in SWAPS[:2] if a in text[at:at + 600]]
            if not many:
                return "nothing to change"
            a, b = rng.choice(many)
            write(text[:at] + text[at:].replace(a, b, 1))
        elif kind == "swap":
            a, b = rng.choice(SWAPS)
            places = [m.start() for m in re.finditer(re.escape(a), text)]
            if not places:
                return f"no {a!r}"
            at = rng.choice(places)
            write(text[:at] + b + text[at + len(a):])
        elif kind == "line":
            i = rng.randrange(len(lines))
            if rng.random() < .5:
                del lines[i]
            else:
                j = rng.randrange(len(lines))
                lines[i], lines[j] = lines[j], lines[i]
            write("\n".join(lines))
        elif kind == "comment":
            write(f"// comment {n}\n" + text)
        elif kind == "import":
            other = self.pick()
            to = os.path.relpath(other, path.parent)
            to = to if to.startswith(".") else "./" + to
            write(rng.choice([f'import * as imported_{n} from "{to}";\n', f'export * from "{to}";\n', f'import "{to}";\n',
                              f'import {{ missing_{n} }} from "{to}";\n', f'import * as gone_{n} from "./gone_{n % 5}.ts";\n']) + text)
        elif kind == "syntax":
            i = rng.randrange(len(lines))
            lines[i] += rng.choice([" {", " )", " `", " ="])
            write("\n".join(lines))
        elif kind == "back":
            changed = [p for p in self.first if not p.exists() or p.read_bytes() != self.first[p]]
            if not changed:
                return "nothing to put back"
            name = rng.choice(changed)
            name.parent.mkdir(parents=True, exist_ok=True)
            name.write_bytes(self.first[name])
            name = name.relative_to(self.root)
        elif kind == "all back":
            for p in self.files():
                if p not in self.first:
                    p.unlink()
            for p, data in self.first.items():
                if not p.exists() or p.read_bytes() != data:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(data)
        elif kind == "new":
            write(rng.choice(["export const made = 1;\n", "declare global { interface Array<T> { made?: T } }\nexport {};\n", "const made = 1;\n"]),
                  path.parent / rng.choice([f"gone_{n % 5}.ts", f"new_{n}.ts", f"new_{n}.tsx"]))
        elif kind == "delete":
            path.unlink()
        elif kind == "rename":
            path.rename(path.with_name(f"renamed_{n}{path.suffix}"))
        elif kind == "shadow":
            write("export const shadow = 1;\n", path.with_suffix(".ts" if path.suffix == ".tsx" else ".d.ts"))
        elif kind == "touch":
            os.utime(path)
        elif kind == "sly":
            # The same size and time as before, as some tools leave them.
            before = path.stat()
            digits = [m.start() for m in re.finditer(r"\d", text)]
            if not digits:
                return "no digit"
            at = rng.choice(digits)
            write(text[:at] + str((int(text[at]) + 1) % 10) + text[at + 1:])
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        elif kind == "two":
            for p in {self.pick() for _ in range(rng.choice([2, 3, 9]))}:
                write(p.read_text(errors="surrogateescape") + f"\nexport const both_{n} = {n};\nconst hidden_{n} = '';\n", p)
        elif kind == "augment":
            other = os.path.relpath(self.pick(), path.parent)
            write(text + f'\ndeclare module "{other if other.startswith(".") else "./" + other}" {{ export interface Added_{n} {{ a: 1 }} }}\n')
        elif kind == "flow":
            # Move a type that ends or narrows the flow from the name to the function and back.
            found = [(a, b) for a, b in zip(FLOW, FLOW[1:] + FLOW[:1]) if a in text]
            if found:
                write(text.replace(*rng.choice(found), 1))
            else:
                users = [p for p in self.files() if p.suffix in (".ts", ".tsx") and not p.name.endswith(".d.ts") and p != path]
                if not users or path.name.endswith(".d.ts"):
                    return "nothing to end"
                user = rng.choice(users)
                to = os.path.relpath(path, user.parent)
                write(text + "\n" + rng.choice(FLOW) + "\n")
                write(f'import {{ stop }} from "{to if to.startswith(".") else "./" + to}";\n' + user.read_text(errors="surrogateescape")
                      + f"\nexport function flow_{n}(x: string | undefined): string {{ if (!x) stop(x); return x; }}\n", user)
        elif kind == "inside":
            # Change a type inside a function whose value others use.
            found = [m for m in re.finditer(r"interface Inner \{ value: (\w+)", text)]
            if found:
                at = rng.choice(found)
                write(text[:at.start(1)] + ("string" if at.group(1) == "number" else "number") + text[at.end(1):])
            else:
                users = [p for p in self.files() if not p.name.endswith(".d.ts") and p != path]
                if not users or path.name.endswith(".d.ts"):
                    return "nothing to use it"
                user = rng.choice(users)
                to = os.path.relpath(path, user.parent)
                write(text + f"\nexport function make_{n}() {{ interface Inner {{ value: number }} return null! as Inner; }}\n")
                write(f'import {{ make_{n} }} from "{to if to.startswith(".") else "./" + to}";\n' + user.read_text(errors="surrogateescape")
                      + f"\nexport const made_{n}: number = make_{n}().value;\n", user)
        elif kind == "member":
            # Make a member that this file adds to another module required or optional.
            found = [m for m in re.finditer(r"member_\d+(\??):", text)]
            if found:
                at = rng.choice(found)
                write(text[:at.start(1)] + ("" if at.group(1) else "?") + text[at.end(1):])
            else:
                user = self.pick()
                if user == path or user.name.endswith(".d.ts") or path.name.endswith(".d.ts"):
                    return "nothing to add to"
                to = os.path.relpath(user, path.parent)
                to = to if to.startswith(".") else "./" + to
                write(f'import "{to}";\n' + text + f'\ndeclare module "{to}" {{ interface Open_{n} {{ member_{n}?: number }} }}\n')
                write(user.read_text(errors="surrogateescape") + f"\nexport interface Open_{n} {{ first?: number }}\nexport const open_{n}: Open_{n} = {{}};\n", user)
        elif kind == "namespace":
            where = path.parent / "outside.d.ts"
            if where.exists():
                write(where.read_text().replace(*rng.choice([("Outside;", "Other;"), ("Other;", "Outside;"), ("string", "number"), ("number", "string")]), 1), where)
            elif path.name.endswith(".d.ts"):
                return "nothing to use it"
            else:
                write("export as namespace Outside;\nexport type Name = string;\n", where)
                write(text + f'\nexport const outside_{n}: Outside.Name = "a";\n')
        elif kind == "global":
            write(text + f"\ndeclare global {{ interface Window_{n % 3} {{ a_{n}: 1 }} interface Array<T> {{ extra_{n % 2}?: T }} }}\n")
        elif kind == "class":
            write(text + f"\nexport class Box_{n % 4}<T> {{ private value{n}: {rng.choice(['T', 'number'])} = null!; #inner: {rng.choice(['T', 'string'])} = null!; }}\n")
        elif kind == "folder":
            (path.parent / f"empty_{n}").mkdir(exist_ok=True)
        elif kind == "readme":
            (path.parent / f"NOTES_{n % 3}.md").write_text(f"{n}\n")
        elif kind == "config":
            config = self.root / "tsconfig.json"
            old = config.read_text()
            config.write_text(old.replace('"strict": false,', "") if '"strict": false,' in old else old.replace('"compilerOptions": {', '"compilerOptions": { "strict": false,'))
        elif kind == "json":
            found = [p for p in self.root.glob("src/**/*.json")]
            if not found:
                return "no data"
            name = rng.choice(found)
            name.write_text(rng.choice(['{ "first": "a", "second": [1, 2, 3] }\n', '{ "first": 1, "second": ["a"] }\n', '{ "second": [1] }\n', "{ 1 }\n"]))
            name = name.relative_to(self.root)
        elif kind == "package":
            package = self.root / "package.json"
            package.write_text(package.read_text() + "\n")
        return f"{kind} {name}"


def copy_project(source, to):
    """Copy the project and link everything around it, such as node_modules."""
    source = source.resolve()
    top = source
    while not (top / "pnpm-workspace.yaml").exists() and top != top.parent:
        top = top.parent
    if top == top.parent:
        top = source
    new = to / source.relative_to(top)

    def ignore(folder, names):
        return [n for n in names if n in ("node_modules", ".git", "dist", ".turbo")]

    shutil.copytree(source, new, symlinks=True, ignore=ignore)
    for folder in [source, *source.parents]:
        here = to / folder.relative_to(top)
        for item in folder.iterdir():
            if (here / item.name).exists() or item.name == ".git":
                continue
            elif item.is_dir():
                (here / item.name).symlink_to(item)
            elif item.suffix in (".json", ".jsonc", ".yaml", ".ts"):
                shutil.copy(item, here / item.name)
        if folder == top:
            break
    return new


def questions(state):
    """What a state asked the disk: the kind of question and the path. bootstrap/saved_state.h has the layout."""
    seal = next(state.glob("*.seal"), None)
    data, found, at = seal.read_bytes() if seal else b"", set(), 344
    end = at + struct.unpack_from("<Q", data, 320)[0] if data else 0
    while at < end:
        size, length, kind = struct.unpack_from("<IHB", data, at)
        found.add((chr(kind), data[at + 64:at + 64 + length].decode()))
        at += size
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("go"); parser.add_argument("tool"); parser.add_argument("libs"); parser.add_argument("project", type=pathlib.Path)
    parser.add_argument("--edits", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--kinds", help="only these kinds of edits, with commas between them")
    parser.add_argument("--in", dest="folder", type=pathlib.Path, required=True)
    parser.add_argument("--race", action="store_true")
    parser.add_argument("--pause", type=float, default=.2, help="the longest wait before an edit, in seconds")
    parser.add_argument("--arg", action="append")
    args = parser.parse_args()
    options = args.arg or ["-p", ".", "--noEmit"]
    work = args.folder / f"repeat-{os.getpid()}"
    work.mkdir(parents=True)
    root = copy_project(args.project, work / "tree")
    state = work / "state"
    project = Project(root, random.Random(args.seed), {k: KINDS[k] for k in args.kinds.split(",")} if args.kinds else KINDS)
    env = {**os.environ, "TS_LIBS": str(pathlib.Path(args.libs).resolve()), "PWD": str(root)}
    env.pop("TS_STATE", None)

    def deep():
        resource.setrlimit(resource.RLIMIT_STACK, (STACK, STACK))

    def scratch():
        ran = subprocess.run([args.go, *options], cwd=root, env=env, capture_output=True)
        return ran.returncode, ran.stdout, ran.stderr

    def tool():
        before = state_files(state)
        ran = subprocess.run([args.tool, *options], cwd=root, env={**env, "TS_STATE": str(state), "SLOP_STATE_WHY": "1"}, capture_output=True, preexec_fn=deep)
        notes = [line for line in ran.stderr.decode().splitlines() if line.startswith("state: ")]
        rest = "".join(line + "\n" for line in ran.stderr.decode().splitlines() if not line.startswith("state: "))
        after = state_files(state)
        how = "same" if before == after else "fresh" if before.get("base") != after.get("base") else "resumed"
        return ran.returncode, ran.stdout, rest.encode(), how + (" " + "; ".join(notes) if notes else "")

    # Copies that load files side by side must ask at least what one process asks.
    asked = []
    for number, more in enumerate(([], ["--singleThreaded"])):
        subprocess.run([args.tool, *options, *more], cwd=root, env={**env, "TS_STATE": str(work / f"asked{number}")}, stdout=subprocess.DEVNULL, preexec_fn=deep)
        asked.append(questions(work / f"asked{number}"))
        shutil.rmtree(work / f"asked{number}", ignore_errors=True)
    print(f"{len(asked[0])} questions to the disk with several copies, {len(asked[1])} with one")
    if not asked[1] or asked[1] - asked[0]:
        sys.exit(f"NOT ASKED by the copies: {sorted(asked[1] - asked[0])[:5]}")

    counts, spent = collections.Counter(), collections.Counter()
    what, same = "first run", 0
    for step in range(args.edits + 1):
        start = time.time()
        got = tool()
        spent[got[3].split()[0]] += time.time() - start
        counts[got[3].split()[0]] += 1
        want = scratch()
        print(f"{step:4} {what[:70]:70} exit {want[0]} {want[1].count(b'error TS'):5} errors, {got[3]}", flush=True)
        if got[:3] != want:
            (work / "want").write_bytes(want[1]); (work / "got").write_bytes(got[1])
            print(f"DIFFERENT after {what}: exit {got[0]} against {want[0]}, see {work}\n{got[2].decode()[:2000]}")
            subprocess.run(["diff", work / "want", work / "got"])
            sys.exit(1)
        # A state that has grown too large is without its seal, so nothing uses it.
        if got[3].split()[0] != "same" and step % 3 == 0 and list(state.glob("*.seal")):
            # Every file of the program has to be among the questions.
            listed = subprocess.run([args.go, *options, "--listFilesOnly"], cwd=root, env=env, capture_output=True, text=True).stdout.split("\n")
            missing = {line for line in listed if line} - {path for kind, path in questions(state) if kind in "sc"}
            if missing:
                print(f"NOT WATCHED after {what}: {sorted(missing)[:5]}")
                sys.exit(1)
        # Syntax errors hide everything else, so don't keep them for long.
        same = same + 1 if got[3].startswith("same") else 0
        others = []
        if args.race:
            chance = project.rng.random
            for _ in range(1 + (chance() < .3)):
                others.append(subprocess.Popen([args.tool, *options], cwd=root, env={**env, "TS_STATE": str(state)}, stdout=subprocess.DEVNULL, preexec_fn=deep))
            time.sleep(chance() * args.pause)
            if chance() < .2:
                others[0].kill()
        what = project.edit(stuck=same > 1)
        same = 0 if same > 1 else same
        while what.startswith(("no", "nothing to")) and not what.startswith("nothing pa") and random.random() < .9:
            what = project.edit()
        for other in others[:len(others) if step % 2 else 0]:
            other.wait() # Otherwise the next run starts while these still go on.
    print("runs:", dict(counts), "seconds:", {k: round(v / counts[k], 2) for k, v in spent.items()})
    shutil.rmtree(work)


def state_files(folder):
    out = {}
    if folder.is_dir():
        for path in folder.iterdir():
            if path.suffix in (".seal", ".base", ".delta"):
                # Every run that uses a state sets the time of its seal.
                out[path.suffix[1:]] = (path.name, path.read_bytes() if path.suffix == ".seal" else path.stat().st_mtime_ns)
    return out


if __name__ == "__main__":
    main()
