#!/usr/bin/env python3
"""Unpack the tasks and results of the blind trials: python3 benchmarks/trials/unpack.py [FOLDER]

FOLDER is build/trials unless you name another one. If you do, set TRIALS_DATA to it for the other scripts. This needs
Python 3.11 and nothing else. Every file is compared with the digests that were written before the first call.
"""
import argparse
import hashlib
import io
import json
import lzma
import os
import shutil
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The digests of both manifests. The first one stood in the report from its first draft.
MANIFESTS = {"first": "5928de870238573acba6c12b14c61727ac15757f7ab13eb8c324418e43cdf697",
             "second": "431f064cbb1fd4cd276fa761947b084088928ba94fb48f98a2d9b93c7c52d1ba"}
CHANGED = {"runner/config.py": "its paths were those of one computer",
           "tasks/dropped-v2.json": "it named a file in the home folder of one computer"}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tasks(folder):
    with tarfile.open(fileobj=io.BytesIO(lzma.decompress((HERE / "tasks.tar.xz").read_bytes()))) as tar:
        tar.extractall(folder, filter="data")


def frozen(folder, files):
    """Compare the published files with a manifest. Only the files in CHANGED may differ."""
    found = {name: digest(path.read_bytes()) if path.is_file() else None for name in files
             for path in [(folder if name.startswith("tasks/") else HERE) / name]}
    extra = {str(p.relative_to(folder)) for p in (folder / "tasks").rglob("*") if p.is_file()} - files.keys()
    differ = {name for name in files if found[name] != files[name]}
    if differ != CHANGED.keys() or extra or None in found.values():
        raise SystemExit(f"These files aren't the frozen ones: {', '.join(sorted(differ ^ CHANGED.keys() | extra))}")
    return len(files) - len(differ)


def conversations(name, folder):
    """Write one round in the runner's own format, with everything that can be worked out put back in."""
    import converse
    import prompts
    lines = lzma.decompress((HERE / "results" / f"{name}.jsonl.xz").read_bytes()).decode().splitlines()
    head, text = json.loads(lines[0]), hashlib.sha256()
    if digest(head["manifest"].encode()) != MANIFESTS[name]:
        raise SystemExit(f"the manifest of the {name} round isn't the frozen one")
    manifest = json.loads(head["manifest"])
    plan = manifest["plan"]
    (folder / "partial").mkdir(parents=True)
    (folder / "manifest.json").write_text(head["manifest"], encoding="utf-8")
    for line in lines[1:]:
        row = json.loads(line)
        arm, allowed = row["arm"], plan["attempts"][row["arm"]]
        attempts = []
        for number, kept in enumerate(row["attempts"], 1):
            prompt = (prompts.again(arm, attempts[-1]["check"]["feedback"], allowed - number + 1) if attempts
                      else prompts.first(arm, row["task"], row["language"], allowed))
            text.update(prompt.encode())
            attempts.append({"number": number, "prompt": prompt, "too_long": False, "models": [row["model"]],
                             "stop_reason": "end_turn", "turns": 1, "waits": [], **kept,
                             "answer": prompts.answer(arm, kept["reply"])[0]})
        solved = attempts[-1]["check"]["accepted"]
        record = {"name": converse.name_of(arm, row["task"], row["language"], row["model"], 1), "repeat": 1,
                  "effort": plan["effort"], "attempts_allowed": allowed, "system_prompt": prompts.SYSTEM,
                  "seed": plan["seed"], "cli": manifest["cli"], "state": "done", "waits": [], **row, "attempts": attempts,
                  "solved": solved, "solved_at": len(attempts) if solved else None,
                  "tokens": {key: sum(a["tokens"][key] for a in attempts) for key in attempts[0]["tokens"]},
                  "cost_usd": round(sum(a["cost_usd"] for a in attempts), 6)}
        (folder / f"{record['name']}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    if text.hexdigest() != head["prompts_sha256"]:
        raise SystemExit(f"the prompts of the {name} round can't be rebuilt from these tasks, cards and scripts")
    for lost, reason in head["unfinished"].items():
        (folder / "partial" / f"{lost}.json").write_text(json.dumps({"waits": [{"text": reason}]}), encoding="utf-8")
    return manifest, len(lines) - 1


def pool(folder):
    """Both rounds in one folder, as two repeats of each conversation. report.py draws whole tasks, never repeats."""
    target = folder / "pooled"
    (target / "partial").mkdir(parents=True)
    manifest = json.loads((folder / "first/manifest.json").read_text(encoding="utf-8"))
    manifest["plan"].update(repeats=2, name="both rounds of the blind trials, pooled")
    (target / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    for repeat, name in enumerate(MANIFESTS, 1):
        for path in (folder / name).rglob("*--1.json"):
            path = path.relative_to(folder / name)
            os.symlink(os.path.relpath(folder / name / path, (target / path).parent),
                       target / path.with_name(f"{path.name.removesuffix('1.json')}{repeat}.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, default=HERE.parents[1] / "build/trials")
    folder = parser.parse_args().folder.absolute()
    os.environ["TRIALS_DATA"] = str(folder)
    os.environ.pop("TRIALS_TASKS", None)
    sys.path.insert(0, str(HERE / "runner"))
    old = [folder / name for name in ("tasks", "results") if (folder / name).exists()]
    if old and not (folder / "results/first/manifest.json").is_file():
        raise SystemExit(f"{old[0]} is in the way, and this script didn't make it")
    for path in old:
        shutil.rmtree(path)
    folder.mkdir(parents=True, exist_ok=True)
    tasks(folder)
    for name in MANIFESTS:
        manifest, count = conversations(name, folder / "results" / name)
        same = frozen(folder, manifest["files"])
        print(f"{name} round: {count:,} conversations, manifest {MANIFESTS[name][:12]}, {same} of {len(manifest['files'])} "
              "frozen files unchanged")
    pool(folder / "results")
    for name, why in CHANGED.items():
        print(f"changed: {name}, because {why}")
    print(f"unpacked to {os.path.relpath(folder)}")


if __name__ == "__main__":
    main()
