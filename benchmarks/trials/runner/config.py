"""Paths, limits and versions. Every language gets the same limits.

This file differs from the frozen one, but only in the paths. Those named folders of one computer. Now they start at
this folder, and a variable can change each one.
"""
import os
from pathlib import Path


def place(name, default):
    return Path(os.path.abspath(os.environ.get(name, default)))


HOME = Path.home()
TRIALS = Path(__file__).resolve().parents[1]
RUNNER = TRIALS / "runner"
CARDS = TRIALS / "cards"
DATA = place("TRIALS_DATA", TRIALS.parents[1] / "build/trials")     # unpack.py fills this folder.
TASKS = place("TRIALS_TASKS", DATA / "tasks")
TOOLS = place("TRIALS_TOOLS", DATA / "toolchains")
SLOP = place("TRIALS_SLOP", DATA / "slop")
# These two change how fast a run goes and nothing else.
SCRATCH = place("TRIALS_SCRATCH", DATA / "work")
CHECKS = int(os.environ.get("TRIALS_CHECKS", 3))
GOROOT = place("TRIALS_GOROOT", TOOLS / "go")
RUST = TOOLS / "rustup/toolchains/stable-x86_64-unknown-linux-gnu"
VERUS_RUST = TOOLS / "rustup/toolchains/1.100.1-x86_64-unknown-linux-gnu"
VERUS = TOOLS / "verus/verus-x86-linux"
DAFNY = TOOLS / "dafny/dafny"
PYTHON = os.environ.get("TRIALS_PYTHON", "/usr/bin/python3")        # The sandbox sees /usr and nothing beside it.

ARMS = {"verified": ("slop", "verus", "dafny"), "program": ("slop", "rust", "go", "python"),
        "reading": ("slop", "rust", "go", "python")}
SUFFIX = {"slop": "slop", "verus": "rs", "rust": "rs", "dafny": "dfy", "go": "go", "python": "py"}
LANGUAGE = {"slop": "Slop", "verus": "Rust with Verus", "rust": "Rust", "dafny": "Dafny", "go": "Go",
            "python": "Python"}

MB = 1 << 20
# Seconds count the CPU time of every process in the box. A program that sleeps uses
# none, so WALL times the limit is also its limit in real time, without the time in
# which it could run but had to wait for this busy computer. If that wait grows past
# PATIENCE times the limit, the check fails and the submission isn't blamed.
WALL = 6
PATIENCE = 60
LIMITS = {
    "verify": {"cpu": 120, "memory": 8192 * MB, "processes": 512, "cores": 4},
    "build": {"cpu": 60, "memory": 4096 * MB, "processes": 512, "cores": 4},
    "test": {"cpu": 10, "memory": 1024 * MB, "processes": 64, "cores": 2},
}
OUTPUT_LIMIT = 4 * MB
SHOWN = 3000
