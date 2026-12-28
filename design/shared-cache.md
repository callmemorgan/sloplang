# Sharing proofs and pure test results across worktrees

When you check out the same code in a second worktree, Slop can reuse a successful proof. It still reads the source files, resolves imports, checks the program, and confirms its revision. Deleting the cache only costs time, because source files and Git always remain authoritative.

## Starting measurements

These timings were recorded in elapsed seconds on an idle ThinkPad P52 (i7-8750H, Linux x86-64, Python 3.15.3, Z3 5.5.0) at `4bbc7a57`, before this change. Each row shows a cold run with empty application records followed by an immediate repeat. The OS file cache stayed enabled, and every timing includes process startup.

| Work | Cold (s) | Warm (s) | What the repeat reused |
| --- | ---: | ---: | --- |
| 42 sequential checks with `--cache-dir` | 13.316072 | 8.974004 | 130 of 130 function proofs |
| Same checks with `--no-z3` | 18.342207 | 18.188535 | None |
| 50 verified contract tests | 10.072108 | 2.085335 | 48 passes |
| 40 example tests with `--no-verify` | 15.550982 | 8.268245 | 33 passes |

To reproduce the checks, run `./slop check --root examples/contracts --cache-dir "$cache" "$file"` with `--cache-stats` for each distinct program in `examples/contracts/tests.tsv`, in sorted order. For the second row, replace both cache options with `--no-z3`. The test suites ran `./slop test --jobs 6 --suite examples/contracts/tests.tsv --root examples/contracts` and `./slop test --jobs 6 --no-verify`. Because the old runner skipped some effectful tests, its warm times cover less work than the pure-only policy described below.

## Where the records live

On Linux and macOS, Slop stores shared records in `$XDG_CACHE_HOME/sloplang/v2` or `$HOME/.cache/sloplang/v2`. Setting `SLOP_CACHE_DIR` to an absolute path selects a store directly, and an explicit `--cache-dir` takes precedence for proofs. The default size budget is 1 GiB, and setting `SLOP_CACHE_MAX_GB=0` disables the store. If the store is missing or unusable, Slop simply does a normal cold run.

Slop includes the native verifier in the keys for source proofs and verified test passes in `sloplang/v2`, ignoring records from the older `sloplang/v1` store even if you point both versions at the same directory.

This model assumes you trust the owner of the store and the installed tools. Checksums catch damaged records. Anyone who can write arbitrary records as that user could still forge a success, so never share a store across trust domains. Slop refuses any cache directory inside a Git checkout, even with an explicit override, and never loads records by discovering them in a project.

Use a private directory owned by the current user. Every parent directory must belong to that user or root. Any parent directory writable by the group or by everyone needs the sticky bit, just like `/tmp`. A symlink anywhere in the path disables reuse.

The existing compiler translation cache in `compiler/host_cache.slop` and `bootstrap/cache.h` has its own format, source comparisons, and generated C, and `tools/check_cache.py` checks those translations and errors against clean builds. This design leaves that cache and `slop check --no-verify` alone. Generated C and executable bytes do not belong in the shared store.

## What a key means

Frame every component with its length and give each hash its own domain. `CACHE_FORMAT` versions the record layout, and `HASH_DOMAIN` versions what a key means. Both sit alongside automatic fingerprints, so editing the compiler or verifier invalidates affected records even if nobody bumps a version number.

* `compiler_digest` identifies the actual compiler executable, and `verifier_digest` covers the proof implementation and solver bindings by name and contents. Keys also include the Python version, the loaded Z3 image digest, solver options, proof mode, target, word width, and applicable flags. If Slop cannot identify the running tools reliably, it skips reuse.
* `H_sig` describes a resolved declaration, including its parameter modes, type arguments, effects, visibility, contracts, and decreases clauses. It also includes any equation exposed to another proof, transitively, and any inlined expression contributes its body.
* `H_body` describes the ordered, typed tree, including resolved references and literals, while leaving out comments, offsets, and line numbers. It keeps semantic decisions that inspect source text, including shadowed names and the verifier's equality test for range bounds, so changing one of those decisions triggers a fresh proof.
* A function proof depends on its own `H_sig` and `H_body`, the signatures of its runtime and logical callees, and the surrounding type layouts, invariants, callback targets, stream and storage rules, recursive groups, and frame budget. Mutual recursion uses canonical group membership, and every member must be checked before the program is accepted. A caller can reuse a contract only if the current implementation also passes.
* `H_deep` for a test covers signatures and bodies across the transitive dependency graph, hashing the whole resolved unit as a conservative superset where needed. It also includes the build tools, target, verification policy, arguments, stdin, expected output, expected status, and execution settings. A changed helper body can change a test result even when its contract stays the same.

Slop always repeats name resolution before a lookup, so the live compiler catches any missing file, new declaration, changed alias, or invalid import. Lookups use the resulting module identities and resolved references in place of checkout paths. Keys record relevant environment inputs, including when a variable is absent, and Slop declines reuse whenever the environment could introduce unknown dependencies. When a lookup hits, Slop rebuilds reports from the current tree so locations, paths, and revisions always point to today's files.

## What can be skipped

The old `lab/proof_cache.py` kept one snapshot per entry path. The shared store tracks individual successful function verdicts along with their obligation counts and vacuity flags. `lab/verified.py` and `lab/focus_proof.py` publish records only after the full proof and revision check succeed, so failed edits leave earlier successes available.

Native and Wasm source proofs use distinct targets. A cached source proof can never authorize a different linked image. Linked validation still inspects the actual bytes, and any future linked-proof record would also need the exact image digest, entry points, constraints, and proof settings. Certificate generation, replay, and `--no-z3` always require their own evidence and bypass cached verdicts.

For tests, the launcher and `tools/test.slop` check the compiler's current effect information before trusting a cached pass. Only tests with a known empty effect row and deterministic inputs qualify. Any single effect such as `io`, `args`, `state`, `alloc`, or `parallel` requires running the test. Unknown effects, dynamic dependencies, failed runs, and uncertain inputs can never supply a pass. Passing `--all` forces execution, a failed rerun retires any earlier pass, and the old in-tree `build/tests` records carry no authority.

## Publishing and removing records

Slop walks cache directories by descriptor using `O_DIRECTORY | O_NOFOLLOW` and opens files relative to the private store with `O_NOFOLLOW | O_NONBLOCK`. Before calling `flock`, it verifies that the open descriptor is a regular file with the right owner, private permissions, and a link count of one. A FIFO, directory, symlink, or unexpected hard link is rejected as a lock. Lock waits are bounded, and writers serialize publication and eviction while proofs and tests run without holding the lock.

To publish a record, a writer creates a private temporary file with `O_CREAT | O_EXCL | O_NOFOLLOW`, writes the full record, and renames it atomically inside the directory. Readers check the exact size, version, key, checksum, and payload fields before using a record, and they never deserialize code, source, paths, or solver objects from a verdict. Interrupted writes and corrupt records simply turn into a cache miss.

Successful reads refresh a record's recency. When the store exceeds its byte budget, Slop evicts the least recently used records, counting only its own files. It checks file identity before unlinking anything and cleans up old temporary files only after confirming no live writer holds them. Unrelated files, links, and special files are left untouched.

## Checking equivalence

To verify the cache, compare cold and cached runs after randomized edits across two worktrees. Check that the verdict, obligation counts, exit status, and diagnostics (including current source spans) all match. Test runs should cover changed signatures, contracts, callees, effects, imports, cycles, and reversions. They should also exercise concurrent writers alongside malformed, oversized, and truncated records, as well as links, directories, and FIFOs. For tests, compare actual executions in addition to their output, and make sure every effectful run observes changing files and environment variables.
