"""Check a native program against a reader's own modules and multi-call laws."""

from hashlib import sha256
from pathlib import Path
import re

from . import baseline, changed_contracts, native_kernel, verified
from .contracts import Rejected, decide, solver_problem
from .focus_proof import Failure


def files(folder):
    """Keep both kinds of import inside the reader's tree. Never follow a link to another checkout."""
    for path in sorted(folder.iterdir()):
        if path.is_symlink():
            raise Failure("expected_path", f"use a copy in your promises folder instead of the link {path}", 2)
        if path.is_dir():
            yield from files(path)
        elif path.suffix == ".slop":
            if not path.is_file() or path.stat().st_nlink != 1:
                raise Failure("expected_path", f"{path} needs to be an independent file", 2)
            yield path, path.read_bytes()


class Types(baseline.Types):
    """Match imported types by their path from the root, even across different entry modules."""

    def __init__(self, new, old, root, folder):
        super().__init__(new, old)
        self.root, self.folder = root, folder

    def layout(self, new, old, name, fn, site):
        super().layout(new, old, name, fn, site)
        if new in self.new.layouts and self.new.layouts[new].invariant and not self.old.layouts[old].invariant:
            self.refined.append((new, old))

    def module(self, new, old):
        return Path(self.new.paths[new]) == self.root / Path(self.old.paths[old]).relative_to(self.folder)


def compare(source, file, wanted, root, folder):
    """Use the exact proved module. Only the reader's declarations supply the meaning of a promise."""
    if not source.functions.keys() <= source.equations.checked:
        raise ValueError("verify this module before comparing it")
    new, old = baseline.joint(source, wanted, None)
    selected = baseline.interface(old)
    if not selected:
        raise Failure("empty_baseline", f"{old.paths[0]} needs a pub fn or main to check", 2)
    public = {fn.base for fn in new.functions.values() if fn.file == file and fn.public}
    for fn in old.functions.values():
        if not fn.file and not fn.public and fn.base in public:
            old.reject(fn, fn.node, "private_expectation", f"write pub fn {fn.base} to check it, or rename your helper")
    old.check_invariants()
    baseline.definitions(new, old, selected)
    for helper in baseline.helpers(old, selected):
        baseline.well_defined(old, helper)
        if helper.symbol not in old.definitions:
            baseline.agrees(old, helper)
    types = Types(new, old, root, folder)
    for base in selected:
        fn = baseline.counterpart(types, base, file)
        baseline.signature(types, fn, base, False)
        decide(lambda: baseline.well_defined(old, base), (old, base))
        baseline.restricts(old, base)
        decide(lambda: baseline.promises(types, fn, base, source), (new, fn), (old, base))
        # An old release can strengthen a private record invariant. A reader
        # can require that every value they named is still representable.
        for now, then in types.refined:
            if old.layouts[then].invariant:
                baseline.invariant(types, now, then)
            if not new.layouts[now].invariant:
                continue
            back = changed_contracts.turned(types)
            for problem in changed_contracts.stray(back, then, now, False):
                record = old.layouts[then]
                old.reject(record, record.node, "narrower_type", f"{record.name} no longer accepts every value you specified",
                           inputs=problem.get("example", {}).get("value", {}), detail=problem.get("reason"))
        types.refined.clear()
        yield {"name": base.name, "file": old.paths[0], "source": new.paths[file]}


def laws(program, promised):
    """Prove each law from compared contracts. No filler body may stand in for a proved call."""
    if program.static.types:
        raise Failure("expected_law", "use direct calls in laws.slop")
    names = []
    for fn in program.functions.values():
        if fn.file:
            continue
        if (fn.result != "Bool" or fn.effects or len(fn.post) != 1 or
                fn.post[0].args[0].kind != "variable" or fn.post[0].args[0].args[0].text != "out"):
            program.reject(fn, fn.node, "expected_law", "write a pure Bool law with ensures out")
        for symbol in (*program.runtime_calls[fn.symbol], *(s.text for s in program.equations.sites[fn.symbol])):
            callee = program.functions[symbol]
            if (program.paths[callee.file], callee.name) not in promised:
                program.reject(fn, fn.node, "unchecked_law_call", f"write your own public contract for {callee.name}")
        try:
            program.verify_function(fn.symbol)
        except Rejected as exc:
            # The evaluator would run the reader's filler bodies.
            info = exc.diagnostic
            info.pop("execution", None)
            if info.get("witness") == "contract":
                info["witness"] = "law"
                info.pop("replay", None)
                info["help"] = "Your contracts allow this result. A law can rely only on what they promise."
            raise
        names.append(fn.name)
    if not names:
        raise Failure("expected_law", "laws.slop needs at least one law", 2)
    return names


class Reader:
    def __init__(self, args):
        self.args = args
        self.folder = args.expect.resolve()
        self.root = Path(args.root or Path(args.file).parent).resolve()
        if not self.folder.is_dir() or args.expect.is_symlink():
            raise Failure("expected_path", f"expected a folder of your own contracts at {args.expect}", 2)
        self.inputs = dict(files(self.folder))
        self.loaded = set()
        self.modules = set()
        for path, source in self.inputs.items():
            text = re.sub(rb'"(?:[^"\\]|\\.)*"|//[^\r\n]*', b" ", source)
            if re.search(rb"fn\s+\w+\s*\[", text):
                raise Failure("expected_generic", f"use concrete functions in {path}. A generic can have unchecked instances", 2)
            if re.search(rb"fn\s+\w+", text):
                self.modules.add(path)

    def load(self, path):
        inputs, args, folder = self.inputs, self.args, self.folder
        wanted = baseline.load(args.compiler, args.project, path, root=folder, std_root=folder)
        for name, source in zip(wanted.paths, wanted.sources, strict=True):
            if inputs.get(Path(name)) != source:
                raise Failure("expected_path", f"{name} must come from your promises folder", 2)
            self.loaded.add(Path(name))
        return wanted

    def explain(self, program, info):
        """An empty clause stops verification early. Only add a separately confirmed example, never a verdict."""
        if info["code"] != "empty_clause" or not Path(info["file"]).is_relative_to(self.root):
            return
        path = self.folder / Path(info["file"]).relative_to(self.root)
        if path not in self.inputs:
            return
        try:
            new, old = baseline.joint(program, self.load(path), None)
            types = Types(new, old, self.root, self.folder)
            for base in baseline.interface(old):
                if base.name != info["function"]:
                    continue
                fn = baseline.counterpart(types, base, new.paths.index(info["file"]))
                baseline.signature(types, fn, base, False)
                old.equations.plan(old, old.runtime_calls)
                baseline.well_defined(old, base)
                for problem in changed_contracts.broken(types, changed_contracts.turned(types), fn, base, proved=False):
                    clause = problem.get("clause")
                    if clause and clause[0] == "ensures" and "example" in problem:
                        info.update(lost_promise=old.source(base, base.post[clause[1]]), **problem["example"])
                        return
        except (Rejected, Failure, changed_contracts.Doubt, program.ops.Z3Exception):
            return

    def review(self, program):
        args, folder, root, inputs = self.args, self.folder, self.root, self.inputs
        if any(Path(path).is_relative_to(folder) for path in program.paths):
            raise Failure("expected_path", "keep your promises separate from the program you check", 2)
        rows, unused, proved = [], [], []
        law = folder / "laws.slop"
        try:
            for path in inputs:
                # A type-only file can supply a contract's types. Make sure
                # the compiler actually read it before accepting the folder.
                if path == law or path not in self.modules:
                    continue
                wanted = self.load(path)
                name = path.relative_to(folder)
                source = root / name
                if str(source) in program.paths:
                    actual, file = program, program.paths.index(str(source))
                else:
                    if not source.is_file() or source.resolve() != source:
                        raise Failure("removed_module", f"the program has no module {name}")
                    unused.append(str(name))
                    subjects = baseline.interface(wanted)
                    if not subjects:
                        raise Failure("empty_baseline", f"{path} needs a pub fn or main to check", 2)
                    subject = subjects[0].base
                    command = verified.command_for(args.compiler, args.project, source, root, args.std_root, subject=subject)
                    _, _, actual = verified.prove_unit(command, library=subject != "main", evidence=native_kernel.Fresh())
                    file = 0
                rows.extend(compare(actual, file, wanted, root, folder))
            if not rows:
                raise Failure("empty_baseline", f"{folder} needs at least one contract for a public function or main", 2)
            if law in inputs:
                proved = laws(self.load(law), {(row["file"], row["name"]) for row in rows})
            if extra := sorted(inputs.keys() - self.loaded):
                raise Failure("empty_baseline", f"{extra[0]} supplies no contract or imported type", 2)
        except Rejected as exc:
            info = exc.diagnostic
            if "file" in info and info["code"] in ("weaker_postcondition", "stronger_precondition"):
                info.update(expected_file=str(path), expected_folder=str(folder),
                            message=info["message"].replace("the baseline", "your contract"))
            raise Failure(info["code"], str(exc), fields=info) from exc
        except program.ops.Z3Exception as exc:
            raise Failure("unknown", f"solver error: {solver_problem(exc)}") from exc
        return {"folder": str(folder), "functions": rows, "laws": proved, "unused": unused,
                "modules": [{"file": str(path), "sha256": sha256(data).hexdigest()} for path, data in inputs.items()]}
