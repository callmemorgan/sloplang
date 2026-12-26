"""The functions that are part of the language. No file declares them, so their signatures come from the compiler's own table and their effects from the compiler."""

import json
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parents[1]))


# These take the name of a function, so the table doesn't have them. The last part is a call with the visitors below.
FOLDS = {
    "sum_chunks": ("Bytes,u8,usize,T,fn(T,Bytes,usize)->usize", "usize", "a,10,1,1,chunk"),
    "try_sum_chunks": ("Bytes,u8,usize,T,fn(T,Bytes,usize)->usize !{}", "Result[usize,usize]", "a,10,1,1,chunk"),
    "sum_files": ("Bytes,usize,usize,T,fn(T,Bytes,Bytes)->usize", "usize", "a,1,1,1,file"),
    "sum_files_limited": ("Bytes,usize,usize,usize,T,fn(T,Bytes,Bytes)->usize", "usize", "a,1,1,1,1,file"),
    "sum_files_joined": ("Bytes,usize,usize,Bytes,T,fn(T,Bytes,Bytes)->usize", "usize", "a,1,1,a,1,file"),
    "scan_tree_if": ("Bytes,usize,usize,T,fn(T,Bytes,usize)->Bool", "PathTree", "a,1,1,1,wanted"),
    "walk_files": ("Bytes,usize,usize,usize,Bytes,T,fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize", "usize", "a,1,1,1,a,1,wanted,file"),
    "probe_files": ("Bytes,usize,usize,T,fn(T,Bytes,usize)->Bool,fn(T,Bytes,Bytes)->usize", "usize", "a,1,1,1,wanted,file"),
    "run_copies": ("usize,Buffer,Words,T,fn(T,usize)->Bytes", "Bool", "1,buffer(),words(1),1,copy"),
}
VISITORS = """fn chunk(t:usize,part:Bytes,at:usize)->usize = 1
fn file(t:usize,path part:Bytes)->usize = 1
fn wanted(t:usize,path:Bytes,size:usize)->Bool = true
fn copy(t:usize,index:usize)->Bytes = \"\"
"""


def signatures():
    """What each function takes and returns, by its name."""
    from bootstrap.sources import BUILTINS
    return {name: f"{name}({','.join(takes)})->{gives}" for name, (takes, gives) in BUILTINS.items()} | {name: f"{name}({takes})->{gives}" for name, (takes, gives, _) in FOLDS.items()}


def probe():
    """A program with one function around each built-in one."""
    from bootstrap.sources import BUILTINS
    out = []
    for name, (takes, gives) in BUILTINS.items():
        takes = [("in ByteVec", "vec_view({})") if kind == "ByteView" else ("in ByteVec", "{}") if kind == "ByteVec" else (kind, "mut {}" if kind.startswith("mut ") else "{}") for kind in takes]
        given = [" ".join([*kind.split(" ")[:-1], f"a{index}:{kind.split(' ')[-1]}"]) for index, (kind, _) in enumerate(takes)]
        call = f"{name}({','.join(way.format(f'a{index}') for index, (_, way) in enumerate(takes))})"
        # A view can't leave the function that made it.
        out.append(f"fn p_{name}({','.join(given)})->{'Unit' if gives == 'ByteView' else gives} = " + (f"{{\n let v={call}\n ()\n}}" if gives == "ByteView" else call))
    out += [f"fn p_{name}(a:Bytes)->{gives} = {name}({call})" for name, (_, gives, call) in FOLDS.items()]
    return ("\n".join(out) + f"\n{VISITORS}fn main()->Unit = ()\n").encode()


def effects(run, compiler, file, std):
    """The effects of each function, or nothing if the compiler fails. `run` runs a command, and `file` is any file that exists, because the probe stands in for its text."""
    done = run([compiler, "--json", "--symbols", "--checked", "--no-verify", "--file", file, "--std-root", std, "--overlay-stdin"], input=probe())
    return {name.removeprefix("p_"): found for name, found in json.loads(done.stdout)["effects"].items() if name.startswith("p_")} if not done.returncode else {}
