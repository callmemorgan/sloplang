"""Check std.process when the process starts with signals ignored or a foreign reaper."""

import errno
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile
import time
import sys
import unittest

from bootstrap.sources import compiler_path
from bootstrap.test_process_pool import running
from bootstrap.test_file_input import ROOT, build_c


SLOPC = compiler_path()
STD = Path(os.environ.get("SLOP_STD_ROOT", ROOT / "std")).resolve()
SH = "/bin/sh"

# arg(0) is the mode, arg(1) the job count, arg(2) the timeout and the rest
# the argument list. Each job gets its index as stdin. The program then shows
# its own masks of ignored and caught signals, so a test can check what was
# restored. In the mode "idle" it waits for input with an open pool.
PROGRAM = r'''
use std.process.{Status,Report,capture_for,batch,enqueue,run_batch,open_pool}

fn show(r:Report)->Unit = {
  match r.status {
    Exited(n) => print_line(join_bytes("exit ",number_text(n))),
    LaunchError(n) => print_line(join_bytes("launch ",number_text(n))),
    CaptureError(n) => print_line(join_bytes("capture ",number_text(n))),
    Signalled(n) => print_line(join_bytes("signal ",number_text(n))),
    TimedOut => print_line("timeout"),
    OutputLimit => print_line("limit")
  }
  print_bytes(r.stdout)
  print_bytes(r.stderr)
}

fn main()->Unit = {
  let mut cmd=Vec[Bytes]()
  for i in 3..argc() { cmd.push(arg(i)) }
  let count=parse_num(arg(1))
  let ms=parse_num(arg(2))
  if arg(0)=="one" {
    for i in 0..count { show(capture_for(cmd,number_text(i),ms)) }
  } else if arg(0)=="idle" {
    let pool=open_pool(1)
    print_line("ready")
    flush_stdout()
    print_bytes(stdin_chunk(1))
  } else {
    let mut jobs=batch()
    for i in 0..count { enqueue(mut jobs,cmd,number_text(i)) }
    let replies=run_batch(jobs,ms)
    print_line(join_bytes("reports ",number_text(replies.len)))
    for i in 0..replies.len { show(replies[i]) }
  }
  print_line("")
  let status=read_file("/proc/self/status")
  let mut line=0
  for i in 0..status.len {
    if status[i]==10 {
      if starts_with(status,line,"SigIgn:") || starts_with(status,line,"SigCgt:") {
        print_bytes(status[line..i+1])
      }
      line=i+1
    }
  }
}
'''

CANCEL = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)
# These also end a process that has no handler for them.
FATAL = (signal.SIGQUIT, signal.SIGALRM, signal.SIGUSR1, signal.SIGUSR2, signal.SIGXCPU, signal.SIGXFSZ)

# Inject the two failure paths deterministically. These tests use tiny
# outputs that fit in the pipes before a blocking wait for the leader.
WAIT_FAILURE = rb'''
#define _GNU_SOURCE
#include <errno.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <signal.h>
static int test_wait(idtype_t type, id_t id, siginfo_t *info, int flags) {
    (void)flags;
    int external = getenv("TEST_REAPED") != NULL;
    if (waitid(type, id, info, WEXITED | (external ? 0 : WNOWAIT))) abort();
    errno = external ? ECHILD : EIO;
    return -1;
}
static int test_signal(pid_t pid, int sig) {
    if (getenv("TEST_REAPED")) abort();
    return kill(pid, sig);
}
#define waitid test_wait
#define kill test_signal
'''


def ignored_mask(output, name=b"SigIgn:"):
    """Read the last line with this name, the program's own mask."""
    return int(output.rpartition(name)[2].split()[0], 16)


def bit(sig):
    return 1 << (int(sig) - 1)


def strip_mask(output):
    body, mark, _ = output.rpartition(b"\nSigIgn:")
    assert mark, output
    return body


class CaptureSignals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        program = PROGRAM
        if sys.platform == "darwin":
            program = PROGRAM.partition("  let status=read_file")[0] + "}\n"
        unit = subprocess.run([SLOPC, "--root", ROOT, "--std-root", STD,
                               "--file", ROOT / "examples/hello.slop", "--overlay-stdin"],
                              input=program.encode(), capture_output=True, timeout=30)
        if unit.returncode:
            raise RuntimeError(unit.stderr.decode())
        cls.bin = cls.dir / "program"
        cls.source = unit.stdout
        if sys.platform == "darwin":
            # Darwin has no /proc/self/status. Ask the running test program
            # for the same two masks using sigaction, including in a child.
            cls.source = b"#define main fixture_main\n" + cls.source + rb"""
#undef main
int main(int argc, char **argv) {
    int rc = argc == 1 ? 0 : fixture_main(argc, argv);
    unsigned ignored = 0, caught = 0;
    for (int sig = 1; sig < NSIG; ++sig) {
        struct sigaction action;
        if (sigaction(sig, NULL, &action)) continue;
        if (action.sa_handler == SIG_IGN) ignored |= 1u << (sig-1);
        else if (action.sa_handler != SIG_DFL) caught |= 1u << (sig-1);
    }
    printf("SigIgn: %x\nSigCgt: %x\n", ignored, caught);
    return rc;
}
"""
        build_c(cls.bin, cls.source)
        cls.wait_failure = cls.dir / "wait_failure"
        build_c(cls.wait_failure, WAIT_FAILURE + cls.source)

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def start(self, mode, count, ms, *argv, ignore=(), exe=None, env=None, stdin=None):
        def prepare():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            for sig in (*CANCEL, *FATAL, signal.SIGCHLD):
                signal.signal(sig, signal.SIG_IGN if sig in ignore else signal.SIG_DFL)
        return subprocess.Popen([exe or self.bin, mode, str(count), str(ms), *argv],
                                cwd=self.work, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                preexec_fn=prepare, env=env, stdin=stdin)

    def run_program(self, *args, **kw):
        proc = self.start(*args, **kw)
        try:
            out, err = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        return proc.returncode, out, err

    # SIGCHLD ignored made every capture CaptureError(ECHILD).

    def test_ignored_sigchld_still_reports_status_and_output(self):
        script = 'read n; printf "out$n"; printf "err$n" >&2; exit 3'
        for ignore in ((), (signal.SIGCHLD,)):
            with self.subTest(ignore=ignore):
                rc, out, err = self.run_program("one", 2, 0, SH, "-c", script, ignore=ignore)
                self.assertEqual((rc, err), (0, b""))
                self.assertEqual(strip_mask(out), b"exit 3\nout0err0exit 3\nout1err1")
                # The inherited disposition is back once the capture ends.
                self.assertEqual(bool(ignored_mask(out) & bit(signal.SIGCHLD)), bool(ignore))
                rc, out, err = self.run_program("one", 1, 0, "/usr/bin/true", ignore=ignore)
                self.assertEqual((rc, strip_mask(out), err), (0, b"exit 0\n", b""))

    def test_no_child_wait_flag_is_suspended_and_restored(self):
        # SA_NOCLDWAIT can request automatic reaping with SIG_DFL.
        program = self.work / "autoreap"
        build_c(program, self.source + rb'''
static void check_restored(void) {
    struct sigaction current;
    if (sigaction(SIGCHLD, NULL, &current) || !(current.sa_flags & SA_NOCLDWAIT)) abort();
}
__attribute__((constructor)) static void enable_auto_reap(void) {
    struct sigaction action = {.sa_handler = SIG_DFL, .sa_flags = SA_NOCLDWAIT};
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGCHLD, &action, NULL) || atexit(check_restored)) abort();
}
''')
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                rc, out, err = self.run_program(mode, 2, 5000, "/usr/bin/true", exe=program)
                self.assertEqual((rc, err), (0, b""))
                head = b"reports 2\n" if mode == "many" else b""
                self.assertEqual(strip_mask(out), head + b"exit 0\nexit 0\n")

    def test_no_child_wait_preserves_notification_handler(self):
        program = self.work / "notify"
        build_c(program, self.source + rb'''
static volatile sig_atomic_t notified;
static void notify(int sig, siginfo_t *info, void *context) {
    (void)context;
    if (sig == SIGCHLD && info && info->si_code == CLD_EXITED) notified = 1;
}
static void check_handler(void) {
    struct sigaction current;
    int flags = SA_SIGINFO | SA_NOCLDWAIT | SA_RESTART;
    if (!notified || sigaction(SIGCHLD, NULL, &current) ||
        (current.sa_flags & flags) != flags || current.sa_sigaction != notify ||
        !sigismember(&current.sa_mask, SIGUSR1)) abort();
}
__attribute__((constructor)) static void enable_notifications(void) {
    struct sigaction action = {.sa_sigaction = notify,
                               .sa_flags = SA_SIGINFO | SA_NOCLDWAIT | SA_RESTART};
    sigemptyset(&action.sa_mask);
    sigaddset(&action.sa_mask, SIGUSR1);
    if (sigaction(SIGCHLD, &action, NULL) || atexit(check_handler)) abort();
}
''')
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                rc, out, err = self.run_program(mode, 2, 5000, "/usr/bin/true", exe=program)
                self.assertEqual((rc, err), (0, b""))
                head = b"reports 2\n" if mode == "many" else b""
                self.assertEqual(strip_mask(out), head + b"exit 0\nexit 0\n")

    def test_ignored_sigchld_batch_reaps_every_job_in_order(self):
        script = 'read n; sleep 0.0$((n % 3)); printf "job$n"; exit $((n % 7))'
        for count in (0, 1, 32, 33, 70):
            with self.subTest(count=count):
                rc, out, err = self.run_program("many", count, 10000, SH, "-c", script,
                                                ignore=(signal.SIGCHLD,))
                self.assertEqual((rc, err), (0, b""))
                expected = b"reports %d\n" % count + b"".join(
                    b"exit %d\njob%d" % (i % 7, i) for i in range(count))
                self.assertEqual(strip_mask(out), expected)
                self.assertTrue(ignored_mask(out) & bit(signal.SIGCHLD))

    def test_ignored_sigchld_timeout_kills_the_whole_group(self):
        # The background sleep holds the pipes, so only a group kill ends it.
        script = 'echo $$ > pid; sleep 30 & echo $! >> pid; printf started; wait'
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                begin = time.monotonic()
                rc, out, err = self.run_program(mode, 1, 2000, SH, "-c", script,
                                                ignore=(signal.SIGCHLD,))
                self.assertLess(time.monotonic() - begin, 10)
                self.assertEqual((rc, err), (0, b""))
                self.assertIn(b"timeout\nstarted", out)
                self.assert_gone(self.work / "pid")

    def assert_gone(self, pidfile):
        # SIGKILL was sent to the group. A descendant that the leader did not
        # wait for may take a moment to disappear after the program returns.
        for pid in map(int, pidfile.read_text().split()):
            until = time.monotonic() + 5
            while running(pid):
                self.assertLess(time.monotonic(), until, f"process {pid} survived")
                time.sleep(0.01)

    # A signal inherited as ignored, for example under nohup, used to end
    # the program with 128 + signal while a capture was running.

    def test_ignored_cancellation_signal_does_not_end_capture(self):
        script = 'read n; for s in {}; do kill -$s $PPID; done; sleep 0.2; printf "done$n"'
        for ignore in (*((sig,) for sig in CANCEL), FATAL):
            names = " ".join(sig.name[3:] for sig in ignore)
            for mode in ("one", "many"):
                with self.subTest(ignore=names, mode=mode):
                    cmd = script.format(names)
                    rc, out, err = self.run_program(mode, 2, 5000, SH, "-c", cmd, ignore=ignore)
                    self.assertEqual((rc, err), (0, b""))
                    head = b"reports 2\n" if mode == "many" else b""
                    self.assertEqual(strip_mask(out), head + b"exit 0\ndone0exit 0\ndone1")
                    self.assertEqual([sig for sig in ignore if not ignored_mask(out) & bit(sig)], [])

    def test_no_handler_is_left_before_the_first_command_or_after_the_last(self):
        for mode, count in (("one", 0), ("one", 1), ("many", 0), ("many", 1)):
            with self.subTest(mode=mode, count=count):
                rc, out, err = self.run_program(mode, count, 0, "/usr/bin/true")
                self.assertEqual((rc, err), (0, b""))
                caught = ignored_mask(out, b"SigCgt:")
                self.assertEqual([sig for sig in (*CANCEL, *FATAL, signal.SIGPIPE) if caught & bit(sig)], [])

    def test_signal_ends_a_pool_without_commands_while_it_waits_for_input(self):
        for sig in FATAL:
            with (self.subTest(sig=sig.name),
                  self.start("idle", 0, 0, stdin=subprocess.PIPE) as proc):
                try:
                    self.assertEqual(proc.stdout.readline(), b"ready\n")
                    proc.send_signal(sig)
                    self.assertEqual(proc.wait(timeout=10), -sig)
                finally:
                    proc.kill()

    def test_c_code_keeps_its_own_alarm_and_handlers(self):
        program = self.work / "alarm"
        build_c(program, self.source + rb'''
static volatile sig_atomic_t alarms, others;
static void notify(int sig) { if (sig == SIGALRM) ++alarms; else ++others; }
static void check_kept(void) {
    if (alarms != 2 || others != 2 || !alarm(0)) abort();
    if (signal(SIGALRM, SIG_DFL) != notify || signal(SIGUSR1, SIG_DFL) != notify) abort();
}
__attribute__((constructor)) static void use_alarm(void) {
    if (signal(SIGALRM, notify) || signal(SIGUSR1, notify) || alarm(1000) || atexit(check_kept)) abort();
}
''')
        script = 'read n; kill -ALRM $PPID; kill -USR1 $PPID; printf "done$n"'
        rc, out, err = self.run_program("one", 2, 0, SH, "-c", script, exe=program)
        self.assertEqual((rc, strip_mask(out), err), (0, b"exit 0\ndone0exit 0\ndone1", b""))

    def test_handled_cancellation_signal_still_propagates_after_cleanup(self):
        # Control: without SIG_IGN the signal still ends the program, after
        # the whole child group is stopped and reaped.
        script = 'echo $$ > pid; sleep 30 & echo $! >> pid; kill -{} $PPID; wait'
        for sig in (*CANCEL, *FATAL):
            for mode in ("one", "many"):
                for ignore in ((), (signal.SIGCHLD,)):
                    with self.subTest(sig=sig.name, mode=mode, ignore=ignore):
                        rc, out, err = self.run_program(mode, 1, 0, SH, "-c",
                                                        script.format(sig.name[3:]), ignore=ignore)
                        self.assertEqual((rc, out, err), (-sig, b"", b""))
                        self.assert_gone(self.work / "pid")

    def test_children_inherit_ignored_cancellation_signals(self):
        grep = "/bin/grep"
        if not os.access(grep, os.X_OK):
            grep = "/usr/bin/grep"
        for mode in ("one", "many"):
            for ignore in ((), (signal.SIGHUP, signal.SIGINT)):
                with self.subTest(mode=mode, ignore=ignore):
                    command = (self.bin,) if sys.platform == "darwin" else (grep, "^SigIgn:", "/proc/self/status")
                    rc, out, err = self.run_program(mode, 1, 0, *command, ignore=ignore)
                    self.assertEqual((rc, err), (0, b""))
                    child = ignored_mask(strip_mask(out))
                    for sig in CANCEL:
                        self.assertEqual(bool(child & bit(sig)), sig in ignore, sig.name)

    def test_wait_errors_keep_both_streams_and_never_signal_a_reused_pid(self):
        script = 'read n; printf "out$n"; printf "err$n" >&2'
        for mode in ("one", "many"):
            for code in (errno.ECHILD, errno.EIO):
                with self.subTest(mode=mode, code=code):
                    env = {"TEST_REAPED": "1"} if code == errno.ECHILD else {}
                    rc, out, err = self.run_program(mode, 2, 5000, SH, "-c", script,
                                                    exe=self.wait_failure, env=env)
                    self.assertEqual((rc, err), (0, b""))
                    head = b"reports 2\n" if mode == "many" else b""
                    self.assertEqual(strip_mask(out),
                                     head + f"capture {code}\nout0err0capture {code}\nout1err1".encode())

    def test_batch_preserves_trailing_empty_arguments_past_storage_capacity(self):
        for mode in ("one", "many"):
            with self.subTest(mode=mode):
                rc, out, err = self.run_program(mode, 1, 5000, SH, "-c", 'printf "%s" "$#"',
                                                "test", *([""] * 35))
                self.assertEqual((rc, err), (0, b""))
                head = b"reports 1\n" if mode == "many" else b""
                self.assertEqual(strip_mask(out), head + b"exit 0\n35")


if __name__ == "__main__":
    unittest.main()
