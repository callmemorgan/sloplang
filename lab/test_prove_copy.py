"""Mutation tests and independent execution checks for staged file output."""

import errno
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import z3

from bootstrap.sources import compiler_path
from bootstrap.test_stream import build_strict
from lab import copy_flow as flow, prove_copy as proof


class CopyProof(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = compiler_path()
        cls.bodies, cls.digest = flow.extract(cls.compiler)
        cls.runtime = flow.runtime()

    def test_all_obligations_at_both_word_sizes(self):
        report = proof.verify(self.compiler)
        self.assertEqual(report["generated_c_sha256"], self.digest)
        self.assertEqual(set(report["checks"]), {32, 64})
        goals = report["checks"][32]
        self.assertEqual(report["checks"][64], goals)
        self.assertEqual(len(goals), 36)
        self.assertEqual(len(set(goals)), len(goals))

    def reject(self, goal, *, bodies=None, runtime=None):
        facts = flow.emitted_facts(bodies or self.bodies) | flow.runtime_facts(runtime or self.runtime)
        with self.assertRaisesRegex(ValueError, goal + ".*counterexample"):
            proof.check_width(facts, 32)

    def test_recompile_incorrect_slop_and_find_counterexamples(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        shutil.copy(flow.FS.with_name("io.slop"), library)
        fs = library / "fs.slop"
        command = [self.compiler, "--file", flow.ENTRY, "--std-root", library]
        original = flow.FS.read_text()
        for before, after, goal in [
            ("read_error==0 && complete", "read_error==0 || complete", "clean EOF"),
            ("file_stage_finish(sink,true)", "file_stage_finish(sink,false)", "clean EOF"),
            ("file_stage_write(sink,chunk)*2", "file_stage_write(sink,chunk)*3", "write failures"),
            ("complete=true", "complete=false", "clean EOF"),
        ]:
            with self.subTest(edit=after):
                self.assertEqual(original.count(before), 1)
                fs.write_text(original.replace(before, after))
                program = subprocess.check_output(command, timeout=15)
                index = json.loads(subprocess.check_output(command + ["--index"], timeout=15))
                row, = (r for r in index if r["name"] == "copy_new")
                self.assertEqual(Path(row["file"]).resolve(), fs)
                changed = program[row["c_start"]:row["c_end"]]
                self.reject(goal, bodies={**self.bodies, "copy_new": changed})

    def test_changed_emitter_operations(self):
        for name, before, after, goal in [
            ("copy_new", "v_i < stop", "v_i <= stop", "last allowed"),
            ("copy_new", "v_complete = false", "v_complete = true", "start with"),
            ("copy_new", "v_chunk.len==", "v_chunk.len!=", "empty read"),
            ("copy_new", "((size_t)65536)", "((size_t)0)", "64 KiB"),
            ("copy_new", "v_complete = true;\nslop_scratch_leave();\n", "v_complete = true;\n", "empty releases"),
            ("copy_new", "{\nslop_scratch_leave();\ngoto", "{\ngoto", "failed releases"),
            ("copy_new", "slop_scratch_leave();\n}\n}}", "}\n}}", "next releases"),
            ("copy_new", "slop_scratch_leave();\n}\nif", "}\nif", "cursor scope"),
            ("copy_new", "((v_read_error==", "((v_read_error!=", "clean EOF"),
            ("creation_error", "sl_div(v_status, ((size_t)2)", "sl_div(v_status, ((size_t)1)", "status fits"),
            ("creation_error", "t_27==", "t_27!=", "NotCreated"),
            ("finish_new", "t_17, true", "t_17, false", "distinct terminal"),
            ("cancel_new", "t_17, false", "t_17, true", "distinct terminal"),
        ]:
            with self.subTest(name=name, before=before):
                body = self.bodies[name]
                self.assertEqual(body.count(before.encode()), 1)
                self.reject(goal, bodies={**self.bodies, name: body.replace(before.encode(), after.encode())})

    def test_changed_linux_operations(self):
        for before, after, goal in [
            ("dir, leaf, 1u", "dir, leaf, 0u", "existing destination"),
            ("sink->commit != commit", "sink->commit == commit", "alias queries"),
            ("if (!sink->finished) {", "if (sink->finished) {", "distinct terminal"),
            ("commit && !sink->error", "commit && sink->error", "publication requires"),
            ("sink->may_exist = true", "sink->may_exist = false", "NotCreated"),
            ("errno == EIO ||", "errno == EIO &&", "NotCreated"),
            ("if (sink->staged) {", "if (!sink->staged) {", "attempt to unlink"),
            ("sink->error ? 2u", "sink->error ? 3u", "status fits"),
            ("file_stage_finish(sink, false);\n}", "file_stage_finish(sink, true);\n}", "clean EOF"),
            ("!sink->error && at", "sink->error && at", "failed writer"),
            ("count <= 0) sink", "count < 0) sink", "zero progress"),
            ("at += (size_t)count", "at += n", "short write"),
        ]:
            with self.subTest(change=after):
                self.assertEqual(self.runtime.count(before), 1)
                self.reject(goal, runtime=self.runtime.replace(before, after))

    def test_unreviewed_code_and_inconclusive_checks_fail(self):
        for code in (self.runtime + "\n", self.runtime.replace("free(item);", ""),
                     self.runtime.replace("(Bytes){data, len}", "(Bytes){data, len - 1}"),
                     self.runtime.replace("slop_stdin_eof || feof(stdin)", "true"),
                     self.runtime.replace("sink->fd = -1;", ""), self.runtime.replace("O_EXCL", "0")):
            with self.assertRaisesRegex(ValueError, "review"):
                flow.runtime_facts(code)
        with self.assertRaisesRegex(ValueError, "review"):
            flow.emitted_facts({**self.bodies, "copy_new": self.bodies["copy_new"].replace(
                b"sl_input_close(v_input);", b"")})
        with patch.object(flow, "CONTEXT", "changed"), self.assertRaisesRegex(ValueError, "review"):
            flow.extract(self.compiler)
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            with self.assertRaisesRegex(ValueError, "unknown"):
                proof.verify(self.compiler)


# Keep the compiler's copy and the actual helpers. Inject failures at
# their syscall boundaries in a private directory. Use the real rename,
# including a competing creator and the two lost-success cases.
HOOKS = rb"""
#define SLOP_STREAM_H
#define SLOP_FILE_SINK_H
#include "system.h"
#undef SLOP_STREAM_H
#undef SLOP_FILE_SINK_H
#include <sys/syscall.h>

static unsigned flags, mode, in_close, out_close, dir_close, publish, remove_calls, wrote;
static int fail(int code) { errno=code; return -1; }

static ssize_t pull(int fd, void *dst, size_t size) {
    ssize_t n = flags & 1 ? 0 : read(fd, dst, size > 3 ? 3 : size);
    return n == 0 && (flags & 2) ? fail(EIO) : n;
}
static int end_input(int fd) {
    ++in_close;
    if (close(fd)) abort();
    return flags & 4 ? fail(EBADF) : 0;
}
#define read pull
#define close end_input
#include "stream.h"
#undef read
#undef close

static ssize_t push(int fd, const void *src, size_t size) {
    if (wrote++ && (flags & 8)) return fail(ENOSPC);
    return write(fd, src, size > 2 ? 2 : size);
}
static int end_output(int fd) {
    struct stat st;
    if (fstat(fd,&st) || close(fd)) abort();
    if (S_ISDIR(st.st_mode)) {
        ++dir_close;
        return flags & 32 ? fail(EFAULT) : 0;
    }
    ++out_close;
    return flags & 16 ? fail(EDQUOT) : 0;
}
static int discard(int dir, const char *name, int options) {
    if (!remove_calls++ && (flags & 128)) return fail(EINTR);
    if (flags & 64) return fail(EBUSY);
    return unlinkat(dir, name, options);
}
static long install(long op, int dir, const char *name, int to, const char *leaf, unsigned options) {
    ++publish;
    if (mode == 1) return fail(EACCES);
    if (mode == 2) return fail(EIO);
    if (mode == 3) return fail(EINTR);
    if (mode == 6) {
        int fd = openat(to,leaf,O_CREAT | O_EXCL | O_WRONLY,0600);
        if (fd < 0 || write(fd,"other",5)!=5 || close(fd)) abort();
    }
    long rc = syscall(op,dir,name,to,leaf,options);
    if (rc == 0 && (mode == 4 || mode == 5)) return fail(mode == 4 ? EIO : EINTR);
    return rc;
}
#define write push
#define close end_output
#define unlinkat discard
#define syscall install
#include "file_sink.h"
#undef write
#undef close
#undef unlinkat
#undef syscall
"""

DRIVER = rb"""
static void report(ty_0R4 r) {
    if (r.tag == 1) { printf("ok"); return; }
    if (r.tag != 2) abort();
    ty_1_CopyError e = r.data.p_Err;
    if (e.tag == 1) { printf("I%zu",e.data.p_1_SourceError.f_code); return; }
    if (e.tag != 2) abort();
    ty_1_CreateError problem = e.data.p_1_DestinationError;
    if (problem.tag == 1) printf("O%zu",problem.data.p_1_NotCreated.f_code);
    else if (problem.tag == 2) printf("?%zu",problem.data.p_1_CreationUnknown.f_code);
    else abort();
}

static char destination(void) {
    int fd = open("dst",O_RDONLY);
    if (fd < 0 && errno == ENOENT) return '-';
    char bytes[64];
    ssize_t n = read(fd,bytes,sizeof bytes);
    if (n < 0 || close(fd) || unlink("dst")) abort();
    if (n == 5 && !memcmp(bytes,"other",5)) return 'R';
    if (flags & 1 ? n == 0 : n == 9 && !memcmp(bytes,"a\0b\377Cde~?",9)) return 'C';
    abort();
}

int main(void) {
    slop_program_init(0,NULL);
    for (flags = 0; flags < 256; ++flags) {
        for (mode = 0; mode < 7; ++mode) {
            in_close = out_close = dir_close = publish = remove_calls = wrote = 0;
            report(sl_1_copy_new(SL_BYTES("src"),SL_BYTES("dst")));
            printf(" %c %u %u %u %u %u\n",destination(),in_close,out_close,dir_close,publish,remove_calls);
        }
    }
    return finish_program(0);
}
"""


def oracle(flags, mode):
    # The observable result depends on the earliest failure that the
    # requested operations can encounter. A write failure before EOF
    # prevents the final read from happening.
    result = None
    if not flags & 1 and flags & 8:
        result = f"O{errno.ENOSPC}"
    elif flags & 2:
        result = f"I{errno.EIO}"
    elif flags & 4:
        result = f"I{errno.EBADF}"
    elif flags & 16:
        result = f"O{errno.EDQUOT}"
    attempted = result is None
    if attempted:
        accepted = f"?{errno.EFAULT}" if flags & 32 else "ok"
        result = (accepted, f"O{errno.EACCES}", f"?{errno.EIO}", f"?{errno.EINTR}",
                  f"?{errno.EIO}", f"?{errno.EINTR}", f"O{errno.EEXIST}")[mode]
    installed = attempted and mode in (0, 4, 5)
    dest = "C" if installed else "R" if attempted and mode == 6 else "-"
    unlinks = 0 if attempted and mode == 0 else 2 if flags & 128 else 1
    orphan = not installed and bool(flags & 64)
    return f"{result} {dest} 1 1 1 {int(attempted)} {unlinks}", orphan


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux file publication")
class CopyExecution(unittest.TestCase):
    def test_combined_failures_and_lost_replies(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (work / "src").write_bytes(b"a\0b\xffCde~?")
        unit = subprocess.check_output([compiler_path(), "--file", flow.ENTRY], timeout=15)
        self.assertEqual(unit.count(b"\nint main("), 1)
        program = unit.split(b"\nint main(")[0].replace(b'#include "system.h"', HOOKS) + DRIVER
        exe = work / "copy"
        build_strict(exe, program)
        output = subprocess.check_output([exe], cwd=work, timeout=30).decode().splitlines()
        cases = list(product(range(256), range(7)))
        self.assertEqual(len(output), len(cases))
        orphans = 0
        for pair, line in zip(cases, output):
            expected, leaked = oracle(*pair)
            self.assertEqual(line, expected, pair)
            orphans += leaked
        self.assertEqual(len(list(work.glob(".slop-out-*.tmp"))), orphans)
        self.assertFalse((work / "dst").exists())


if __name__ == "__main__":
    unittest.main()
