"""Stream reads, nonblocking stdin and recursion stack margins."""

import os
from pathlib import Path
import resource
import shlex
import subprocess
import tempfile
import sys
import unittest


ROOT = Path(__file__).resolve().parent.parent


def build_c(exe, source, *flags):
    cc = shlex.split(os.environ.get("CC", "cc"))
    subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
                    "-pthread", "-I", ROOT / "bootstrap", *flags,
                    "-x", "c", "-", "-o", exe], input=source, check=True, timeout=60)


class StreamBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.exe = self.work / "program"

    def build_slop(self, source):
        result = subprocess.run([ROOT / "build/slopc"], cwd=self.work, input=source.encode(),
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        build_c(self.exe, result.stdout)

    def test_input_chunk_has_a_small_frame_and_retains_short_reads(self):
        data = bytes(range(256)) * 256 + b"!"
        (self.work / "input").write_bytes(data)
        build_c(self.exe, br"""
#define _GNU_SOURCE
#include <assert.h>
#include "runtime.h"
#include "system.h"

#if defined(__GNUC__) || defined(__clang__)
__attribute__((noinline))
#endif
static Bytes next_chunk(Input input) { return sl_input_chunk(input, SIZE_MAX); }

int main(void) {
    Input input = sl_open_input((Bytes){(const uint8_t *)"input", 5});
    Bytes first = next_chunk(input);
    Bytes second = next_chunk(input);
    assert(first.len == 65536 && second.len == 1);
    assert(second.data[0] == '!' && first.data[0] == 0 && first.data[65535] == 255);
    assert(!next_chunk(input).len && !sl_input_error(input));
    return 0;
}
""", "-Wframe-larger-than=4096")
        run = subprocess.run([self.exe], cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))

    def test_eagain_polls_without_respinning_or_losing_bytes(self):
        build_c(self.exe, br"""
#define _GNU_SOURCE
#undef NDEBUG
#include <assert.h>
#include <errno.h>
#include <poll.h>
#include <unistd.h>
#include "runtime.h"

static int reads, polls;
static ssize_t staged_read(int fd, void *data, size_t size) {
    assert(fd == STDIN_FILENO && size);
    switch (++reads) {
    case 1: case 3: errno = EAGAIN; return -1;
    case 2: memcpy(data, "ab", 2); return 2;
    case 4: memcpy(data, "c", 1); return 1;
    case 5: errno = EINTR; return -1;
    case 6: memcpy(data, "de", 2); return 2;
    case 7: return 0;
    default: abort();
    }
}
static int staged_poll(struct pollfd *fds, nfds_t count, int timeout) {
    assert(count == 1 && fds[0].fd == STDIN_FILENO);
    assert(fds[0].events == POLLIN && timeout == -1);
    ++polls;
    return 1;
}
#define read staged_read
#define poll staged_poll
#include "system.h"

int main(void) {
    Bytes first = sl_stdin_chunk(3);
    assert(first.len == 3 && !memcmp(first.data, "abc", 3));
    assert(reads == 4 && polls == 2);

    Bytes rest = sl_stdin_chunk(4);
    assert(rest.len == 2 && !memcmp(rest.data, "de", 2));
    assert(reads == 7 && polls == 2 && slop_stdin_finished());
    return 0;
}
""")
        run = subprocess.run([self.exe], cwd=self.work, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"", b""))

    def test_nonblocking_stdin_waits_for_delayed_writers(self):
        self.build_slop("""
fn main()->Unit = {
  print_bytes(stdin_chunk(3))
  print_bytes(stdin_chunk(4))
  print_num(stdin_chunk(1).len)
}
""")
        reader, writer = os.pipe()
        os.set_blocking(reader, False)
        with os.fdopen(reader, "rb") as source, os.fdopen(writer, "wb", buffering=0) as sink:
            with subprocess.Popen([self.exe], cwd=self.work, stdin=source,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
                try:
                    sink.write(b"a")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        process.wait(timeout=0.1)
                    sink.write(b"bcde")
                    sink.close()
                    stdout, stderr = process.communicate(timeout=5)
                finally:
                    if process.poll() is None:
                        process.kill()
        self.assertEqual((process.returncode, stdout, stderr), (0, b"abcde0\n", b""))

    def test_read_prefix_nul_path_is_an_empty_best_effort_result(self):
        (self.work / "file").write_bytes(b"do not read")
        self.build_slop("""
fn main(in path:[u8])->Unit = {
  print_num(read_prefix(path,8).len)
  print_line("alive")
}
""")
        run = subprocess.run([self.exe], cwd=self.work, input=b"file\0suffix",
                             capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr), (0, b"0\nalive\n", b""))

    @unittest.skipUnless(sys.platform == "linux", "requires Linux stack bounds")
    def test_large_recursive_frame_stops_cleanly_on_a_small_stack(self):
        source = br"""
#define _GNU_SOURCE
#include "runtime.h"
#include "recursion.h"

static size_t large_frame(size_t n) {
    slop_stack_enter("large frame");
    volatile uint8_t frame[FRAME];
    frame[0] = 1;
    frame[FRAME-1] = 1;
    size_t result = n ? large_frame(n - 1) : 0;
    slop_stack_leave();
    return result + frame[0] + frame[FRAME-1];
}

int main(void) {
    slop_failure_prefix = "";
    return large_frame(100) == 202 ? 0 : 1;
}
"""

        def limit_stack():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_STACK, (2 * 1024 * 1024,) * 2)

        for size in (200000, 590000):
            with self.subTest(size=size):
                build_c(self.exe, source, f"-DFRAME={size}", "-O0", "-fno-optimize-sibling-calls")
                run = subprocess.run([self.exe], cwd=self.work, capture_output=True, timeout=10,
                                     preexec_fn=limit_stack)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (2, b"", b"large frame\n"))


if __name__ == "__main__":
    unittest.main()
