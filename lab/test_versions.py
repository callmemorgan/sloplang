"""A function can have several versions. They may only differ in speed."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import platform
from random import Random
import re
import shutil
import subprocess
import tempfile
import unittest

from lab import partial_proofs as partial, test_policy as policy, test_verified as builds


HEADER = (builds.ROOT / "bootstrap/versions.h").read_text()
AVX2 = re.compile(rb'#include "versions.h"\n|#ifdef SLOP_AVX2\n.*?#endif\n', re.S)
# Stand in for a processor without AVX2 and for a limit that makes every loop move. The operating
# system always saves the x87 state, so its lowest bit is set. A constant would let Clang drop the test.
NO_AVX2 = ("b & bit_AVX2", "(b & bit_AVX2) && low == 6")
ANY_LENGTH = (">= 128", ">= 1")
ENTER = re.compile(rb"^if \((?:.* && )?(SLOP_LONG_LOOP|slop_avx2)\b.*\bslop_avx2_0_(\w+)\(", re.M)
# The first group needs a proof. Nothing can overflow in the others.
SHAPES = """
fn differ(in a b:[u8])->usize requires a.len==b.len ensures out<=a.len = {
  let mut n=0
  for i in 0..a.len invariant n<=i { if a[i]!=b[i] { n=n+1 } }
  n
}
fn block(in a:[u8],lo hi:usize)->u8 requires lo<=hi && hi<=a.len && hi-lo<=200 ensures out<=hi-lo = {
  let mut n:u8=0
  for i in lo..hi invariant n<=i-lo { if a[i]>99 { n=n+1 } }
  n
}
fn blocks(in a:[u8])->usize ensures out<=a.len = {
  let mut n=0
  let mut i=0
  while i<a.len invariant i<=a.len && n<=i decreases a.len-i {
    let end=if a.len-i<200 then a.len else i+200
    n=n+usize(block(a,i,end))
    i=end
  }
  n
}
fn sevens(in v:[u32],lo hi:usize)->Bool requires lo<=hi && hi<=v.len ensures out ==> lo<hi = {
  let mut seen=false
  for i in lo..hi invariant seen ==> lo<i { seen=seen || v[i]%7==0 }
  seen
}

type Range = {least:u32,most:u32}
fn largest(in v:[u32])->u32 = {
  let mut m:u32=0
  for i in 0..v.len { if v[i]>m { m=v[i] } }
  m
}
fn range(in v:[u32])->Range = {
  let mut r=Range(4294967295,0)
  for i in 0..v.len {
    let least=if v[i]<r.least then v[i] else r.least
    r=Range(least,if v[i]>r.most then v[i] else r.most)
  }
  r
}
fn same(in a b:[u8])->Bool = {
  let mut yes=a.len==b.len
  if yes { for i in 0..a.len { yes=yes&&a[i]==b[i] } }
  yes
}
fn smaller(a b:usize)->usize = if a<b then a else b
fn after_cheap(in a b:[u8])->u8 = {
  let n=smaller(a.len,b.len)
  let mut h:u8=0
  for i in 0..n { h=h^a[i]^b[i] }
  h
}
fn after_loop(in v:[u32])->usize = {
  let most=largest(v)
  let mut n=0
  for i in 0..v.len { if v[i]==most { n=n+%i } }
  n
}
fn zeros(n:usize)->usize = {
  let mut m=n
  if n>9 { m=zeros(n/10)+%zeros(n%10) }
  if m==0 then 1 else m
}
fn after_recursion(in v:[u32])->u32 = {
  let k=zeros(v.len)
  let mut h:u32=0
  for i in 0..v.len { h=h^v[i]^u32(k) }
  h
}
// A second test of the first loop on every level would double the work each time.
fn nested(in v:[u32],depth:usize)->usize = {
  let mut n=0
  if depth>0 { while n<nested(v,depth-|1) decreases 9-|n { n=n+|1 } }
  for i in 0..v.len { n=n+%usize(v[i]) }
  n
}
fn while_sum(in v:[u32])->u32 = {
  let mut h:u32=0
  let mut i=0
  while i<v.len decreases v.len-|i {
    h=h+%v[i]
    i=i+%1
  }
  h
}
fn grid(in v:[u32],rows cols:usize)->u32 = {
  let mut h:u32=1
  for r in 0..rows { for c in 0..cols { h=h+%v[r*%cols+%c] } }
  h
}
fn between(in v:[u32],lo hi:usize)->u32 = {
  let mut h:u32=0
  for i in lo..hi { h=h^v[i] }
  h
}
fn skip(in v:[u32],step:usize)->u32 = {
  let mut h:u32=0
  let mut i=0
  while step>0 && i<v.len decreases if i<v.len then (v.len-|i)/step+%1 else 0 {
    h=h^v[i]
    i=i+|step
  }
  for j in 0..v.len { h=h+%v[j] }
  h
}
fn sum(in v:[u32])->f64 = {
  let mut s=0.0
  for i in 0..v.len { s=s+real(usize(v[i]))*0.1 }
  s
}
fn index(in v:[u32],x:u32)->usize = {
  for i in 0..v.len { if v[i]==x { return i } }
  v.len
}
fn main(in src:[u8])->Unit = {
  let a=src[0..700]
  let b=src[700..1400]
  let mut v=Vec[u32]()
  let mut x:u32=7
  for i in 0..700 {
    x=x*%1103515245+%12345
    v.push(x/3)
  }
  print_num(nested(v[0..0],60))
  for n in 0..300 {
    print_num(differ(a[0..n],b[0..n]))
    print_num(blocks(a[0..n+400]))
    // Half of these calls break the requires clause. The loop then has no steps.
    print_line(if sevens(v,150,n) then "seen" else "none")
    let r=range(v[0..n])
    print_num(r.least)
    print_num(r.most)
    print_num(if same(a[0..n],b[0..n]) then 1 else 0)
    print_num(if same(a[0..n],a[0..n]) then 1 else 0)
    print_num(after_cheap(a[0..n],b[0..n/2]))
    print_num(after_loop(v[0..n]))
    print_num(after_recursion(v[0..n]))
    print_num(while_sum(v[0..n]))
    print_num(grid(v,n/20,20))
    print_num(grid(v,2,n))
    print_num(between(v,n,300))
    print_num(between(v,300,n))
    print_num(skip(v[0..n],n%4))
    print_line(real_text(sum(v[0..n])))
    print_num(index(v,v[n]))
  }
}
"""


def one_version(code):
    """Leave out everything for AVX2."""
    return AVX2.sub(b"", code)


class Versions(unittest.TestCase):
    call = policy.ProofPolicy.call
    script = builds.VerifiedBuild.script

    def setUp(self):
        builds.VerifiedBuild.setUp(self)
        self.source = self.work / "app.slop"

    def prepare(self, text, **options):
        self.source.write_text(text)
        return partial.prepare(str(builds.COMPILER), self.source, None, builds.ROOT / "std", **options)[0]

    def compile(self, code, *edits, cc="cc", flags=("-O2",)):
        """Build C with a changed versions.h. A change stands in for another processor or another limit."""
        folder = Path(tempfile.mkdtemp(dir=self.work))
        header = HEADER
        for old, new in edits:
            self.assertEqual(header.count(old), 1)
            header = header.replace(old, new)
        (folder / "versions.h").write_text(header)
        (folder / "program.c").write_bytes(code)
        subprocess.run([cc, "-std=c11", *flags, "-pthread", "-Wall", "-Wextra", "-Werror", "-Wno-unused", "-I", folder,
                        "-I", builds.ROOT / "bootstrap", folder / "program.c", "-lm", "-o", folder / "program"],
                       check=True, timeout=60)
        return folder / "program"

    def run_program(self, program, data=b""):
        ran = subprocess.run([program], input=data, capture_output=True, timeout=30)
        return ran.returncode, ran.stdout, ran.stderr

    def places(self, code):
        """Where can each function move to AVX2?"""
        return {name.decode(): "loop" if test == b"SLOP_LONG_LOOP" else "start" for test, name in ENTER.findall(code)}

    def test_record_address_reaches_both_versions_and_the_entry_test(self):
        code = self.prepare("""type Big = {a:usize,b:usize,c:usize,d:usize,e:usize}
fn score(bounds:Big,in data:[u8])->usize
 requires bounds.a<=data.len
 ensures out<=bounds.a
= {
 let mut n=0
 for i in 0..bounds.a invariant n<=i {
  if data[i]!=0 { n=n+1 }
 }
 n
}
fn main(in s:[u8])->Unit = print_num(score(Big(3,2,3,4,5),s))
""")
        self.assertIn(b"(*ref_bounds).f_a", code)
        for version in (b"proved", b"avx2"):
            self.assertIn(b"return slop_" + version + b"_0_score(ref_bounds, v_data);", code)
        for edits in ((ANY_LENGTH,), (NO_AVX2,)):
            program = self.compile(code, *edits)
            self.assertEqual(self.run_program(program, b"abc"), (0, b"3\n", b""))
            status, _, err = self.run_program(program, b"ab")
            self.assertEqual(status, 2)
            self.assertIn(b"index", err)

    def test_every_version_gives_the_same_answer(self):
        random = Random(32)
        first = random.randbytes(700)
        data = first + bytes(random.choice((x, x, x, y)) for x, y in zip(first, random.randbytes(700)))
        code = self.prepare(SHAPES)
        # With FMA, clang would round the sum of floating-point numbers differently.
        jobs = [(self.prepare(SHAPES, keep=True), (), {}),
                (code, (ANY_LENGTH,), dict(flags=("-O1", "-fsanitize=address,undefined")))]
        jobs += [(code, edits, dict(cc=cc, flags=("-O3",)))
                 for cc in ("cc", "clang") if shutil.which(cc) for edits in ((), (NO_AVX2,), (ANY_LENGTH,))]
        with ThreadPoolExecutor(4) as pool:
            programs = pool.map(lambda job: self.compile(job[0], *job[1], **job[2]), jobs)
            checked, *others = pool.map(lambda program: self.run_program(program, data), programs)
        self.assertEqual((checked[0], checked[1].count(b"\n")), (0, 1 + 300 * 18))
        self.assertEqual(others, [checked] * len(others))

    def test_which_functions_move_and_where(self):
        code = self.prepare(SHAPES)
        at_a_loop = ("differ", "block", "blocks", "sevens", "largest", "range", "same", "after_cheap", "while_sum",
                     "grid", "between", "skip", "sum")
        self.assertEqual(self.places(code), dict.fromkeys(at_a_loop, "loop")
                         | dict.fromkeys(("after_loop", "after_recursion", "nested"), "start"))
        # Code without a proof calls this one. Only the version behind the test may rely on the clause.
        self.assertNotIn(b"clause", re.search(rb"slop_body_0_sevens\(.*?^}$", code, re.M | re.S)[0])
        # GCC can't use SIMD for a loop that could leave for another version.
        self.assertNotRegex(code, rb"before = [^\n]*\n#ifdef SLOP_AVX2\n")
        # One AVX2 version goes straight to another.
        for name in (b"block", b"largest"):  # The second one has no proof.
            self.assertEqual(code.count(b"#define sl_0_%s(...) slop_avx2_0_%s(__VA_ARGS__)\n" % (name, name)), 1)
        self.assertNotIn(b"versions.h", self.prepare(SHAPES, keep=True))
        # A function with an effect could not start over. A loop with an overflow check has no use for SIMD.
        # Nor does one that can stop early, skips items or has to read its limit from the data.
        text = """fn every_other(in v:[u32])->u32 = {
  let mut h:u32=0
  let mut i=0
  while i<v.len decreases v.len-|i {
    h=h^v[i]
    i=i+|2
  }
  h
}
fn counted(in v:[u32])->u32 = {
  let mut h:u32=0
  let mut i=0
  while i<usize(v[0]) decreases usize(v[0])-|i {
    h=h^v[i]
    i=i+%1
  }
  h
}
fn until(in v:[u32],x:u32)->u32 = {
  let mut h:u32=0
  for i in 0..v.len {
    if v[i]==x { break }
    h=h^v[i]
  }
  h
}
fn digit(n:u32)->Result[u32,Bool] = if n<10 then Ok(n) else Err(false)
fn digits(in v:[u32])->Result[u32,Bool] = {
  let mut h:u32=0
  for i in 0..v.len { h=h^digit(v[i])? }
  Ok(h)
}
fn merge(in a b:[u32])->u32 = {
  let mut h:u32=0
  let mut i=0
  let mut j=0
  while i<a.len decreases (a.len-|i)+|(b.len-|j) {
    if j<b.len && b[j]<a[i] { j=j+%1 } else { i=i+%1 }
    h=h+%1
  }
  h
}
fn double(mut v:Vec[u32])->Unit = {
  for i in 0..v.len {
    let n=v[i]*%2
    v.set(i,n)
  }
}
fn total(in v:[u32])->u32 = {
  let mut n:u32=0
  for i in 0..v.len { n=n+v[i] }
  n
}
// The loop without a check can stop early, and the other one has a check.
fn total_without(in v:[u32],x:u32)->u32 = {
  let mut n:u32=0
  for i in 0..v.len { n=n+v[i] }
  for i in 0..v.len { if v[i]==x { return 0 } }
  n
}
// The loop goes on after the brace in the string and after the inner block.
fn total_after(in v:[u32],name:Bytes)->u32 = {
  let mut n:u32=0
  for i in 0..v.len {
    if name=="}" { n=0 }
    n=n+v[i]
  }
  n
}
fn show(in v:[u32])->Unit = { for i in 0..v.len { print_num(v[i]) } }
fn main()->Unit = {
  let mut v=Vec[u32]()
  for i in 0..3 { v.push(1) }
  double(mut v)
  show(v)
  print_num(total(v)^every_other(v)^counted(v)^until(v,3)^merge(v,v)^total_without(v,3)^total_after(v,""))
  match digits(v) {
    Ok(h) => print_num(h),
    Err(e) => ()
  }
}
"""
        code = self.prepare(text)
        self.assertEqual(self.places(code), {})
        self.assertNotIn(b"versions.h", code)

    def test_a_loop_whose_test_takes_several_steps_is_not_cheap(self):
        text = """type Step = More | Done
fn step(i n:usize)->Step = if i<n then More else Done
fn last(in v:[u32])->usize = {
  let mut i=0
  while (match step(i,v.len) { More => true, Done => false }) decreases v.len-(i+0) { i=i+%1 }
  i
}
fn count(in v:[u32],x:u32)->usize = {
  let mut n=last(v)
  for i in 0..v.len { if v[i]==x { n=n+%1 } }
  n
}
fn main()->Unit = {
  let mut v=Vec[u32]()
  for i in 0..200 { v.push(7) }
  print_num(count(v,7))
}
"""
        # A move at the loop in count would call last a second time.
        code = self.prepare(text)
        self.assertEqual(self.places(code), {"count": "start"})
        self.assertEqual(self.run_program(self.compile(code)), (0, b"400\n", b""))

    def test_checks_outside_a_loop_stay(self):
        text = """fn level(in v:[u32])->u8 = {
  let mut n=0
  for i in 0..v.len { if v[i]==7 { n=n+1 } }
  u8(n/2)+100
}
// This loop needs its check, so a copy for AVX2 would gain nothing.
fn both(in v:[u32])->u8 = {
  let mut n:u8=0
  for i in 0..2 { n=n+(level(v)-200) }
  n
}
fn main()->Unit = {
  let mut v=Vec[u32]()
  for i in 0..400 { v.push(7) }
  print_num(both(v[0..300]))
  print_num(level(v[0..300]))
  print_num(level(v))
}
"""
        code = self.prepare(text)
        self.assertEqual(self.places(code), {"level": "loop"})
        for edits in ((), (NO_AVX2,)):
            self.assertEqual(self.run_program(self.compile(code, *edits)),
                             (2, b"100\n250\n", b"Slop runtime error: addition overflow\n"))

    def test_only_a_long_loop_moves(self):
        info = Path("/proc/cpuinfo")
        if platform.machine() != "x86_64" or not info.exists():
            self.skipTest("needs an x86-64 processor and /proc")
        text = "".join(re.search(rf"^fn {name}\(.*?^}}\n", SHAPES, re.M | re.S)[0]
                       for name in ("largest", "between", "while_sum"))
        text += """fn zeros(in v:[u32])->usize ensures out<=v.len = {
  let mut n=0
  let mut i=0
  while i<v.len invariant i<=v.len && n<=i decreases v.len-i {
    if v[i]==0 { n=n+1 }
    i=i+1
  }
  n
}
"""
        text += """fn main()->Unit = {
  let mut v=Vec[u32]()
  for i in 0..200 { v.push(u32(i)) }
  for n in 120..136 { print_num(largest(v[0..n])) }
  for n in 126..130 { print_num(while_sum(v[0..n])) }
  for n in 126..130 { print_num(zeros(v[0..n])) }
  print_num(between(v,150,0))
}
"""
        # Write a mark for each loop that moves.
        mark = (" && slop_avx2)\n", ' && slop_avx2 && write(2, "!", 1) == 1)\n')
        code = self.prepare(text)
        moves = (8 + 2 + 2) * (" avx2 " in info.read_text())
        numbers = [n - 1 for n in range(120, 136)] + [n * (n - 1) // 2 for n in range(126, 130)] + [1] * 4 + [0]
        numbers = "".join(f"{n}\n" for n in numbers).encode()
        self.assertEqual(self.run_program(self.compile(code, mark)), (0, numbers, b"!" * moves))
        self.assertEqual(self.run_program(self.compile(code, mark, NO_AVX2)), (0, numbers, b""))
        # Without an operating system, nothing may look at the processor.
        self.assertEqual(self.run_program(self.compile(code, mark, flags=("-O2", "-ffreestanding"))), (0, numbers, b""))

    def test_which_processors_can_run_the_second_version(self):
        if platform.machine() != "x86_64":
            self.skipTest("needs an x86-64 processor")
        # Stand in for the answers of a processor and an operating system.
        report = ("#include <cpuid.h>", """enum { bit_OSXSAVE = 1 << 27, bit_AVX = 1 << 28, bit_AVX2 = 1 << 5 };
static unsigned features, state, more, leaves;
static int __get_cpuid(unsigned leaf, unsigned *a, unsigned *b, unsigned *c, unsigned *d) {
    *a = *b = *d = 0;
    *c = leaf == 1 ? features : 0;
    return leaf <= leaves;
}
static int __get_cpuid_count(unsigned leaf, unsigned part, unsigned *a, unsigned *b, unsigned *c, unsigned *d) {
    *a = *c = *d = 0;
    *b = leaf == 7 && part == 0 ? more : 0;
    return leaf <= leaves;
}
""")
        saved = ('__asm__("xgetbv" : "=a"(low), "=d"(high) : "c"(0));', "low = state, high = 0;")
        code = b"""#include <stdbool.h>
#include <stdio.h>
#include "versions.h"
int main(void) {
    for (int i = 0; i < 64; i++) {
        features = (i & 1 ? bit_OSXSAVE : 0) | (i & 2 ? bit_AVX : 0);
        state = 1 | (i & 4 ? 2 : 0) | (i & 8 ? 4 : 0);
        more = i & 16 ? bit_AVX2 : 0;
        leaves = i & 32 ? 7 : 1;
        slop_avx2 = false;
        slop_find_avx2();
        if (slop_avx2) printf("%d\\n", i);
    }
}
"""
        self.assertEqual(self.run_program(self.compile(code, report, saved)), (0, b"63\n", b""))

    def test_a_build_does_not_need_the_version_for_avx2(self):
        # GCC 16 can crash on a loop for AVX2. These compilers always fail on one.
        self.source.write_text("""fn total(in v:[u8])->u8 = {
  let mut h:u8=0
  for i in 0..v.len { h=h+%v[i] }
  h
}
fn main()->Unit = print_num(total("abc"))
""")
        def failing(name, without):
            return self.script(name, f"case \" $* \" in *' -DSLOP_VERSIONS_H '*) {without} ;; esac\necho crash >&2\nexit 4")

        note = b"The C compiler failed on the versions for AVX2 processors, so this program has none.\n"
        self.env["CC"] = failing("no avx2", 'exec cc "$@"')
        self.assertEqual(self.call("build", "--partial", self.source, "-o", self.output).stderr, note)
        self.assertEqual(self.run_program(self.output), (0, b"38\n", b""))
        ran = self.call("run", "--partial", self.source)
        self.assertEqual((ran.stdout, ran.stderr), (b"38\n", note))
        self.output.write_bytes(b"previous")
        self.env["CC"] = failing("broken", "echo wrong >&2; exit 5")
        self.assertEqual(self.call("build", "--partial", self.source, "-o", self.output, status=5).stderr, b"wrong\n")
        self.assertEqual(self.output.read_bytes(), b"previous")
        # Warnings about a build that works are not lost.
        self.env["CC"] = self.script("warns", 'echo hint >&2\nexec cc "$@"')
        self.assertEqual(self.call("build", "--partial", self.source, "-o", self.output).stderr, b"hint\n")

    def test_a_version_for_avx2_still_tests_what_no_proof_shows(self):
        # Nothing proves this caller, and the clause has no quick test.
        text = """fn bump(in v:[u8],n:u8)->u8 requires n<=200 && v.len<56 && all(0,v.len,|i| v[i]>9) ensures out==n+v.len = {
  let mut m=n
  for i in 0..v.len invariant m==n+i { m=m+1 }
  m
}
fn fine()->u8 ensures out==0 = bump("",0)
fn wrong(in v:[u8])->u8 = {
  let mut h:u8=0
  for i in 0..v.len { h=h^bump(v,200) }
  h
}
fn main()->Unit = {
  print_num(fine())
  print_num(wrong("abc"))
  print_num(wrong("0123456789012345678901234567890123456789012345678901234567890"))
}
"""
        code = self.prepare(text)
        self.assertEqual(self.places(code), dict(bump="loop", wrong="loop"))
        for edit in (ANY_LENGTH, NO_AVX2):
            status, out, error = self.run_program(self.compile(code, edit))
            self.assertEqual((status, out), (2, b"0\n203\n"))
            self.assertIn(b"addition overflow", error)
        # Both versions must check the native stack. A fixed 100,000
        # calls can fit on a large stack, so request the maximum depth.
        text = """fn nested(in v:[u8],depth:usize)->u8 decreases depth = {
  let mut h:u8=0
  if depth>0 { for i in 0..v.len { h=h^nested(v,depth-%1) } }
  h
}
fn main()->Unit = {
  print_num(nested("a",9))
  print_num(nested("a",usize_max()))
}
"""
        code = self.prepare(text)
        self.assertEqual(self.places(code), dict(nested="loop"))
        status, out, error = self.run_program(self.compile(code, ANY_LENGTH))
        self.assertEqual((status, out), (2, b"0\n"))
        self.assertIn(b"recursion", error)


if __name__ == "__main__":
    unittest.main()
