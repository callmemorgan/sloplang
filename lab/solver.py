"""Keep the current folder out of Z3, because that folder can hold a downloaded project.

Z3's Python package looks for its library in the current folder first. If Z3
came from the system, it also searches PATH and PYTHONPATH. So Slop moves to its
own folder and hides both while the package loads. Run this file to print the
versions of Python and Z3, since both can change the result of a proof.
"""

from importlib.machinery import PathFinder
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


class Finder:
    @staticmethod
    def find_spec(name, path=None, target=None):
        spec = PathFinder.find_spec(name, path, target) if name == "z3" else None
        if spec and spec.loader:
            load = spec.loader.exec_module

            def exec_module(module):
                # A folder can be searchable but not readable. Linux can still open that kind.
                here = os.open(".", getattr(os, "O_PATH", getattr(os, "O_SEARCH", os.O_RDONLY)))
                hidden = {name: os.environ.pop(name) for name in ("PATH", "PYTHONPATH") if name in os.environ}
                try:
                    os.chdir(ROOT)
                    load(module)
                finally:
                    os.environ.update(hidden)
                    os.fchdir(here)
                    os.close(here)

            spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, Finder)


def ignored():
    """Name the variables that could lead to a copy of Z3 that this Python was told not to see."""
    names = [name for name in ("PYTHONPATH", "PYTHONUSERBASE") if os.environ.get(name) and sys.flags.ignore_environment]
    return f". Slop ignores {' and '.join(names)}" if names else ""


if __name__ == "__main__":
    from importlib import metadata
    print(sys.version)
    try:
        print(metadata.version("z3-solver"))
    except metadata.PackageNotFoundError:
        if Finder.find_spec("z3"):
            import z3
            print(z3.get_full_version())
