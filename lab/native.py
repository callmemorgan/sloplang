"""Compare one optimized .text section at a time. Requires GCC, G++ and objcopy."""

from pathlib import Path
import subprocess
import tempfile

from slop import Check, emit_c


# Match the algorithms and input domains of the four examples exactly.
REFERENCE = {
    "mid": "uint32_t mid(uint32_t lo, uint32_t hi) { return lo+(hi-lo)/2; }",
    "gap": "uint32_t gap(uint32_t x, uint32_t y) { return x>=y ? x-y : y-x; }",
    "advance": "uint32_t advance(uint32_t i, uint32_t limit) { return i==limit ? i : i+1; }",
    "transfer": "void transfer(uint32_t& src, uint32_t& dst, uint32_t n) { src-=n; dst+=n; }",
}


def machine_code(compiler, language, standard, source):
    with tempfile.TemporaryDirectory() as tmp:
        obj = Path(tmp) / "kernel.o"
        raw = Path(tmp) / "text"
        subprocess.run([compiler, "-x", language, "-O3", "-std=" + standard,
                        "-c", "-o", obj, "-"], text=True, input=source, check=True)
        subprocess.run(["objcopy", "-O", "binary", "--only-section=.text", obj, raw],
                       check=True)
        data = raw.read_bytes()
        if not data:
            raise RuntimeError("empty .text section")
        return data


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent.parent / "examples"
    for name, reference in REFERENCE.items():
        job = Check((folder / f"{name}.slop").read_text(encoding="utf-8"))
        job.verify()
        generated = machine_code("gcc", "c", "c11", emit_c(job))
        baseline = machine_code("g++", "c++", "c++20", '#include <stdint.h>\nextern "C" ' + reference)
        result = "identical" if generated == baseline else "different"
        print(f"{name}: {result} .text (Sloplang {len(generated)} B, C++ {len(baseline)} B)")
