"""Keep the current folder out of Z3, because that folder can hold a downloaded project.

Z3's Python package looks for its library in the current folder first. If Z3
came from the system, it also searches PATH and PYTHONPATH. So Slop moves to its
own folder and hides both while the package loads. Run this file to print the
versions of Python and Z3, since both can change the result of a proof.
"""

from contextlib import contextmanager
from importlib.machinery import PathFinder, SourceFileLoader
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


@contextmanager
def loading():
    # A folder can be searchable but not readable. Linux can still open that kind.
    if os.name == "nt":
        # Windows cannot open directories with os.open or restore them by fd.
        here = os.getcwd()
        names = ("PATH", "PYTHONPATH", "Z3_LIBRARY_PATH")
    else:
        here = os.open(".", getattr(os, "O_PATH", getattr(os, "O_SEARCH", os.O_RDONLY)))
        names = ("PATH", "PYTHONPATH")
    hidden = {name: os.environ.pop(name) for name in names if name in os.environ}
    try:
        os.chdir(ROOT)
        yield
    finally:
        os.environ.update(hidden)
        if os.name == "nt":
            os.chdir(here)
        else:
            os.fchdir(here)
            os.close(here)


class Finder:
    @staticmethod
    def find_spec(name, path=None, target=None):
        spec = PathFinder.find_spec(name, path, target) if name == "z3" else None
        if spec and spec.loader:
            load = spec.loader.exec_module

            def exec_module(module):
                with loading():
                    load(module)

            spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, Finder)


def bundled(memory, load):
    """Open the pinned Linux wheel's library for a plain check.

    A hit still needs the actual loaded image and both version strings.
    For any other installation leave library selection entirely to Z3Py.
    """
    import builtins
    import ctypes
    from pathlib import Path
    if (not sys.platform.startswith("linux") or "z3" in sys.modules or not sys.flags.ignore_environment
            or hasattr(builtins, "Z3_LIB_DIRS") or "Z3_LIBRARY_PATH" in os.environ):
        return None
    spec = PathFinder.find_spec("z3")
    if not spec or not isinstance(spec.loader, SourceFileLoader) or not spec.origin:
        return None
    package = Path(spec.origin).parent
    name = "libz3.so.5.5"
    image = package / "lib" / name
    try:
        if (not package.is_absolute() or not package.is_relative_to(sys.prefix)
                or package.name != "z3" or package.parent.name != "site-packages"
                or image.resolve(strict=True) != image or not image.is_file()
                or (Path(ROOT) / name).exists() or (package / name).exists()):
            return None
        with loading():
            lib = ctypes.CDLL(str(image))
            parts = [ctypes.c_uint() for _ in range(4)]
            lib.Z3_get_version.argtypes = [ctypes.POINTER(ctypes.c_uint)] * 4
            lib.Z3_get_version.restype = None
            lib.Z3_get_version(*(ctypes.byref(x) for x in parts))
            lib.Z3_get_full_version.argtypes = []
            lib.Z3_get_full_version.restype = ctypes.c_char_p
            full = lib.Z3_get_full_version().decode("ascii")
        return Deferred(spec.origin, lib, ".".join(str(x.value) for x in parts[:3]), full, memory, load)
    except (OSError, AttributeError, UnicodeError):
        return None


class Deferred:
    """Defer the Python wrappers until the first expression needs building."""

    def __init__(self, source, library, version, full, memory, load):
        self.__file__, self.library = source, library
        self.version, self.full = version, full
        self.memory, self.load = memory, load
        self.terms = None
        self.errors = ()

    def get_version_string(self):
        return self.version

    def get_full_version(self):
        return self.full

    def bindings(self):
        if self.terms is None:
            self.errors = self.load()
            import z3
            if (z3.__file__, z3.get_version_string(), z3.get_full_version()) != (self.__file__, self.version, self.full):
                raise z3.Z3Exception("Z3 changed while loading the solver")
            z3.set_param("memory_max_size", self.memory)
            self.terms = z3
        return self.terms

    def __getattr__(self, name):
        value = getattr(self.bindings(), name)
        setattr(self, name, value)
        return value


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
