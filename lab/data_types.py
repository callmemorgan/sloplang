"""Resolved data types in a proof. Display names never decide type identity."""

from dataclasses import dataclass


def binding(item, name):
    """The native compiler assigns one internal key to each concrete use."""
    template = item.get("template", "")
    raw = item.get("substitution", ())
    if not isinstance(template, str) or not isinstance(raw, (list, tuple)) or any(
            not isinstance(triple, (list, tuple)) for triple in raw):
        raise ValueError("invalid specialization in proof input")
    args = tuple(tuple(triple) for triple in raw)
    if (bool(template) != bool(args) or bool(args) != name.startswith("0G")
            or template and (not template.startswith(str(item["file"]) + "_") or not name[2:].isdecimal())
            or any(len(a) != 3 or not all(isinstance(s, str) and s for s in a) for a in args)
            or len({a[0] for a in args}) != len(args)):
        raise ValueError("invalid specialization in proof input")
    return template, args


@dataclass(frozen=True, slots=True)
class Instance:
    file: int
    kind: str
    template: str
    args: tuple

    @property
    def key(self):
        return self.template, tuple(t for _, t, _ in self.args)

    @property
    def name(self):
        return self.template.split("_", 1)[1] + "[" + ",".join(label for _, _, label in self.args) + "]"

    def report(self, paths):
        return {"kind": self.kind, "name": self.name, "file": paths[self.file],
                "type_arguments": {p: label for p, _, label in self.args}}


class Product(dict):
    """Record fields with a nominal identity, including concrete arguments."""

    def __init__(self, ty, fields):
        super().__init__(fields)
        self.ty = ty

    def copy(self):
        return Product(self.ty, self)


def cases(program, ty):
    """Map each label to its payload type. Other types have no labels."""
    if ty in program.options:
        return {"None": None, "Some": program.options[ty][1]}
    if ty in program.results:
        return dict(zip(("Ok", "Err"), program.results[ty]))
    return {"Overflow": None} if ty in program.markers else program.unions.get(ty, {})


class DataTypes:
    def __init__(self, modules):
        self.templates = [tuple(module.get("union_templates", ())) for module in modules]
        self.named = [tuple(module.get("named_types", ())) for module in modules]
        self.instances = {}
        self.applications = {}
        self.families = {}
        self.visible = []

    def register(self, item, node, name):
        template, args = binding(item, name)
        if not template:
            return
        file = item["file"]
        union = node.kind == "tags"
        decls = self.templates if union else self.named
        instance = Instance(file, "union" if union else "record", template, args)
        if template not in decls[file] or instance.key in self.applications:
            raise ValueError("unknown or duplicate data specialization")
        # Payload types may vary, but case names, positions and arities
        # must be identical across instances of the same declaration.
        shape = (tuple(p for p, _, _ in args), node.kind,
                 tuple((member.args[0].text, len(member.args)) for member in node.args[1:]))
        if self.families.setdefault(template, shape) != shape:
            raise ValueError("inconsistent generic layout in proof input")
        self.instances[name] = instance
        self.applications[instance.key] = name

    def family(self, ty):
        info = self.instances.get(ty)
        return info.template if info else ty

    def scopes(self, unions, visible_unions, options):
        constructors = []
        for file, plain in enumerate(visible_unions):
            names = {}
            owners = plain + self.templates[file] + self.named[file]
            if options[file]:
                owners += (options[file],)
            for qualified in owners:
                number, sep, label = qualified.partition("_")
                if not sep or not number.isdecimal() or not label or label in names:
                    raise ValueError("missing or conflicting union or record in proof input")
                names[label] = qualified
            self.visible.append(names)
            available = plain + tuple(ty for ty in self.instances
                                      if self.family(ty) in self.templates[file])
            scope = {}
            for ty in available:
                if ty not in unions:
                    raise ValueError("missing or conflicting union in proof input")
                owner = self.family(ty)
                for label in unions[ty]:
                    if scope.setdefault(label, owner) != owner:
                        raise ValueError("missing or conflicting union in proof input")
            visible_unions[file] = available
            constructors.append(scope)
        return constructors

    def cache_key(self):
        return (self.visible, [(name, t.kind, t.template, t.args) for name, t in self.instances.items()])
