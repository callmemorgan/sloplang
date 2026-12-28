"""Bind effect rules to the compiler's resolved, ownership-checked native tree."""

from hashlib import sha256
from pathlib import Path
import shutil

from .focus_proof import Failure, native
from .induction import preorder


PINS = {
    "fs": "6902c6a640e758d8904d0509b7ba92a3d38efc720d1043a01b07b6b80f8a9ec6",
    "inspect": "52426bde9c3c160d8cb8fe952edb8c4218b50b9e5f7f3f500013172d56921f3b",
    "io": "0009cc932e99c39584a684d87d000a0e058f35ba268a55bdd97f58a84a1010f7",
    "workers": "35046a1ba4cf6994ea47e5836e80095e57ef18af141a245b363718836fa831b1",
    "option": "edbb3e3f6924af07e497ae3c0b8582a0a9860226d18df297c67e9c1767ecbc62",
}
OPERATIONS = {
    "fs": ("create_new", "write_chunk", "finish_new", "cancel_new"),
    "inspect": ("read_regular",),
    "workers": ("start", "reserve", "push", "send", "wait", "wait_for", "stop", "number", "size", "item"),
}
HEADERS = ("opaque records are outside the proof profile",
           "proof modules support functions, records, tagged unions and static function types",
           "a generic proof needs an ensures clause")


def snapshot(command):
    # --proof-unit refuses opaque records and non-static callbacks. The
    # module map exports the same resolved tree including those declarations.
    # Keep all C checks, including those inside modeled library functions.
    from .module_proofs import application

    def option(key):
        return command[command.index(key)+1] if key in command else None

    return application(command[0], option("--file"), option("--root"), option("--std-root"), tree=True)


def checked_tree(command, error):
    if (str(error) not in HEADERS or "--target" in command and command[command.index("--target")+1] != "native"):
        raise error
    root = (Path(command[command.index("--std-root")+1]).resolve() if "--std-root" in command else
            Path(shutil.which(command[0]) or command[0]).resolve().parents[1] / "std")
    root = root.resolve()
    if Path(error.fields.get("file", "")).parent != root:
        raise error
    data = snapshot(command)
    modules = {}
    for index, module in enumerate(data["modules"]):
        path = Path(module["path"])
        if index and path.parent == root and path.stem in PINS and path.suffix == ".slop":
            source = module["source"].replace("\r\n", "\n").encode()
            if sha256(source).hexdigest() != PINS[path.stem]:
                raise Failure("effect_model", f"review the changed std.{path.stem} module and its proof rules")
            modules[index] = path.stem
    if not set(modules.values()).intersection(OPERATIONS):
        raise error
    for module, dependency in (("fs", "io"), ("inspect", "io"), ("workers", "option")):
        if module in modules.values() and dependency not in modules.values():
            raise Failure("effect_model", f"expected the reviewed std.{dependency} dependency")
    remaining = []
    labels = {}
    for item in data["definitions"]:
        node = item["node"]
        if item["file"] in modules:
            if node[0] == "function":
                labels[node[5][4]] = item["effects"]
                continue
            if item.get("opaque"):
                item["private_constructor"] = True
        elif item.get("opaque"):
            raise Failure("unsupported_type", "only the reviewed standard library handles have effect rules")
        if node[0] == "function" and item.get("template") and not any(n[0] == "ensures" for n in node[8:-1]):
            raise Failure("missing_contract", "a generic proof needs an ensures clause")
        if node[0] == "function" and node[5][4] == "main":
            data["body"] = node[-1][1:3]
        remaining.append(item)
    if "body" not in data:
        raise Failure("effect_model", "expected an executable entry point")
    data.update(proof_ir=1, target="main", name="main", edits=[], definitions=remaining,
                effect_modules=modules, effect_labels=labels)
    return data


def plan(program):
    modules = program.data["effect_modules"]
    program.operations = {f"{index}_{name}": name for index, module in modules.items()
                          for name in OPERATIONS.get(module, ())}
    program.stateful = {symbol for symbol in program.operations if program.data["effect_labels"][symbol]}
    program.opaque = {item["node"][5][4] for item in program.data["definitions"] if item.get("opaque")}
    program.effect_calls = {}
    for symbol, fn in program.functions.items():
        sites = [n for n in preorder(fn.body) if n.kind in ("call", "implicit_call")
                 and n.args[0].text in program.operations]
        if sites:
            program.effect_calls[symbol] = sites
    if not program.effect_calls:
        raise Failure("unsupported_effect", "no supported file or worker operation in this program")
    # Only the effects of reachable modeled operations cross the boundary.
    program.effect_users = {s: set() for s in program.functions}
    for symbol, sites in program.effect_calls.items():
        for site in sites:
            program.effect_users[symbol].update(program.data["effect_labels"][site.args[0].text])
    changed = True
    while changed:
        changed = False
        for symbol, calls in program.runtime_calls.items():
            labels = program.effect_users[symbol]
            for callee in calls:
                if not program.effect_users[callee] <= labels:
                    labels.update(program.effect_users[callee])
                    changed = True
    program.effect_users = {s: labels for s, labels in program.effect_users.items() if labels}
    return {name: index for index, name in modules.items()}


def verify(program):
    from . import file_logic, worker_logic
    report = {"modules": {m: PINS[m] for m in program.effect_modules},
              "assumptions": ["Assumes the compiler, reviewed standard library, and runtime implement "
                              "these operations with enough memory and stack space."]}
    sites = sorted({program.operations[n.args[0].text] for calls in program.effect_calls.values() for n in calls})
    for model in (file_logic, worker_logic):
        if used := sorted(set(sites).intersection(model.OPERATIONS)):
            try:
                report[model.NAME] = {"operations": used, **model.verify(program)}
            except (OSError, ValueError) as exc:
                raise Failure("effect_model", str(exc)) from exc
            report["assumptions"].extend(model.assumptions(used))
    return report


def confirm(report):
    from . import file_logic, worker_logic
    for model in (file_logic, worker_logic):
        if model.NAME in report:
            try:
                if model.source_digest() != report[model.NAME]["runtime_helpers_sha256"]:
                    raise Failure("stale_context", f"{model.NAME} helpers changed during the build")
            except (OSError, ValueError) as exc:
                raise Failure("stale_context", f"could not confirm the {model.NAME} helpers") from exc


def arguments(check, node, env, path):
    args = node.args[1:]
    if node.kind == "implicit_call":
        check.unsupported(node, "an implicit receiver for a standard library effect")
    return [check.expr(arg, env, path) for arg in args]


def call(check, node, env, path):
    from . import file_logic
    name = check.program.operations[node.args[0].text]
    if name in file_logic.OPERATIONS:
        args = arguments(check, node, env, path)
        return check.files.call(name, node, args, check.active(path))
    return check.workers.call(name, node, env, path)
