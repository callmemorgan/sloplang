.DEFAULT_GOAL := all
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
SLOPC ?= build/slopc
CC ?= cc
# Prefer the Zig from lab/wasm-requirements.txt when it is installed.
ZIG ?= $(abspath $(firstword $(wildcard .venv/lib/python3*/site-packages/ziglang/zig)))
ifneq ($(ZIG),)
export ZIG
endif
CFLAGS ?= -O2
# A caller has to opt out on the command line, never through an inherited setting.
ifeq ($(origin VERIFY):$(VERIFY),command line:0)
FILE ?= examples/hello.slop
else
FILE ?= examples/contracts/hello.slop
endif
APPFLAGS ?= -O3 -march=native
# Touch each page of a large frame, so a thread that runs out of stack stops at
# its guard page instead of writing into the stack of another thread. Clang
# would warn on targets where it has no probes. Clear this for a compiler that
# doesn't know the flags.
PROBES = -fstack-clash-protection -Wno-unused-command-line-argument
# A guarded call must consume stack, and no single frame can consume the
# whole reserve before the next guard runs (see bootstrap/recursion.h).
STACK_FLAGS = -fno-optimize-sibling-calls -Wframe-larger-than=262144 -DSLOP_CHECK_FRAMES
# As in the launcher, only load libm on Linux if the program uses it.
ifeq ($(shell uname -s 2>/dev/null),Linux)
MATH_LIB = -Wl,--as-needed -lm
else
MATH_LIB = -lm
endif
APPS := sgrep sfd sdu sjq sawk scsv sdiff sparallel

# Match bootstrap.sources.compiler_source(), including original line endings.
FRONT := compiler/tokenizer.slop compiler/parser.slop
SOURCES := $(FRONT) $(sort $(filter-out $(FRONT),$(wildcard compiler/*.slop)))
# Read C from stdin so that stage-specific filenames cannot affect the binary.
# Refresh can put the staged runtime first on the include path.
NATIVE = $(CC) -std=c11 $(1) $(CPPFLAGS) $(PROBES) $(CFLAGS) $(STACK_FLAGS) -Ibootstrap -pthread $(LDFLAGS) -x c - $(MATH_LIB) -o

.PHONY: all bootstrap selfhost check check-focus check-unused check-arena check-cache check-proofs check-verified check-certificate check-native-kernel check-kernel-proof fetch-lean check-no-z3 check-map test test-repairs benchmark run clean ready build/compiler.slop build/slop-outline build/slop-fmt outline prove-scan prove-decimal prove-tokenizer
.PHONY: apps check-apps check-ts check-ts-utf8 check-ts-positions blood-fetch blood-check blood-extra blood-benchmark blood-series blood-series-full blood-memory blood-options blood-validation blood-summary blood-confirmation
.PHONY: prove-ts-maps prove-bounds prove-successor prove-progress prove-range prove-vector prove-integers prove-format prove-report prove-stream prove-copy prove-text prove-history prove-workers prove-chunks prove-receipts $(addprefix build/,$(APPS))
# Compiler stages share files. Only parallelize independent test groups
# when their aggregate is the sole requested goal.
ifneq ($(words $(MAKECMDGOALS))$(filter-out check-verified check-tests,$(MAKECMDGOALS)),1)
.NOTPARALLEL:
endif
.DELETE_ON_ERROR:

# The release seed is C emitted by Slop. Check the exact set of paths and
# their bytes before running the compiler, even if build/seed already exists.
# The manifest never supplies paths or commands to the build.
SEED = bootstrap/snapshot/slopc.c
CORE = bootstrap/core.h
MANIFEST = bootstrap/snapshot/manifest.sha256
GENERATED = $(SEED) $(CORE) $(MANIFEST)
SEED_RUNTIME = $(sort $(wildcard bootstrap/*.h)) bootstrap/compile_driver.c
HASH = if command -v sha256sum >/dev/null; then sha256sum $(1); else shasum -a 256 $(1); fi

.PHONY: build/seed verify-seed refresh-seed build/previous

build/seed: | build
	@set -eu; $(call HASH,$(SEED) $(SEED_RUNTIME)) > build/seed.sha256; \
	cmp -s build/seed.sha256 $(MANIFEST) || { echo 'bootstrap snapshot checksum mismatch' >&2; exit 1; }
	$(NATIVE) build/seed < $(SEED)

# Always check what the pinned compiler emits, independent of an installed
# slopc. Development edits can drift until the next explicit seed refresh.
verify-seed: build/seed build/compiler.slop std/core.slop
	build/seed --compiler < build/compiler.slop > build/verified-seed.c
	@cmp -s $(SEED) build/verified-seed.c || { echo 'bootstrap snapshot is out of date' >&2; exit 1; }
	build/seed --core < std/core.slop > build/verified-core.h
	@cmp -s $(CORE) build/verified-core.h || { echo 'bootstrap/core.h is out of date' >&2; exit 1; }
	@echo 'The checked compiler reproduces both the C snapshot and core header.'

# Build a source translator with the earlier compiler and the live parser.
# Only the intermediate compiler needs the older syntax and archived host.
build/previous: | build
	@command -v "$(SLOPC)" >/dev/null || { echo 'Set SLOPC to a trusted compiler.' >&2; exit 1; }
	cat $(FRONT) bootstrap/legacy/lower.slop > build/lower.slop
	"$(SLOPC)" --compiler < build/lower.slop > build/lower.c
	$(NATIVE) build/lower < build/lower.c
	cat $(filter-out compiler/templates.slop compiler/host_%.slop,$(SOURCES)) bootstrap/legacy/lookups.slop > build/subset.slop
	build/lower < build/subset.slop > build/previous.slop
	"$(SLOPC)" --compiler < build/previous.slop > build/previous.c
	$(NATIVE) build/previous < build/previous.c

# The trusted compiler may predate --core. Use the checked header to build
# the first live compiler, then compile the next with its freshly emitted
# header. Copy the runtime because quoted includes look beside byte_search.h.
refresh-seed: build/compiler.slop std/core.slop
	@command -v "$(SLOPC)" >/dev/null || { echo 'Set SLOPC to a trusted compiler.' >&2; exit 1; }
	"$(SLOPC)" --compiler < $< > build/refresh1.c
	$(NATIVE) build/refresh1 < build/refresh1.c
	build/refresh1 --compiler < $< > build/refresh2.c
	rm -rf build/refresh
	mkdir -p build/refresh/bootstrap/snapshot
	cp $(filter-out $(CORE),$(SEED_RUNTIME)) build/refresh/bootstrap/
	build/refresh1 --core < std/core.slop > build/refresh/$(CORE)
	$(call NATIVE,-Ibuild/refresh/bootstrap) build/refresh2 < build/refresh2.c
	build/refresh2 --compiler < $< > build/refresh/$(SEED)
	build/refresh2 --core < std/core.slop > build/refresh3.h
	@cmp -s build/refresh2.c build/refresh/$(SEED) || { echo 'live compilers disagree on $(SEED)' >&2; exit 1; }
	@cmp -s build/refresh/$(CORE) build/refresh3.h || { echo 'live compilers disagree on $(CORE)' >&2; exit 1; }
	@cd build/refresh && { $(call HASH,$(SEED) $(SEED_RUNTIME)); } > $(MANIFEST)
# Stage each rename on the destination filesystem. If a later rename
# fails, restore earlier files or remove outputs that were absent.
	@set -eu; mkdir -p bootstrap/snapshot; stage=$$(mktemp -d bootstrap/.refresh.XXXXXX); \
	trap 'rm -rf "$$stage"' EXIT; \
	mkdir -p "$$stage/bootstrap/snapshot"; \
	for path in $(GENERATED); do \
	    cp "build/refresh/$$path" "$$stage/$$path"; \
	    if [ -e "$$path" ]; then cp -p "$$path" "$$stage/$$path.old"; fi; \
	done; \
	rollback() { \
	    for path in $(GENERATED); do \
	        if [ -e "$$stage/$$path" ]; then continue; fi; \
	        if [ -e "$$stage/$$path.old" ]; then mv -f "$$stage/$$path.old" "$$path"; \
	        else rm -f "$$path"; fi; \
	    done; \
	    rm -rf "$$stage"; \
	}; \
	trap rollback EXIT; trap 'exit 1' HUP INT TERM; \
	for path in $(GENERATED); do mv -f "$$stage/$$path" "$$path"; done; \
	trap - EXIT; rm -rf "$$stage"
	@echo 'Updated bootstrap snapshot. Review the generated C, core header and manifest together.'

all: selfhost
	$(MAKE) --no-print-directory build/slop-outline build/slop-fmt build/slop-test SLOPC=build/slopc

bootstrap: build/seed
	$(MAKE) --no-print-directory selfhost SLOPC=build/seed

build:
	@mkdir -p build

# Always read the current sources, even if an old aggregate has a newer timestamp.
build/compiler.slop: $(SOURCES) | build
	cat $(SOURCES) > $@

# Ask the C preprocessor which files a live compiler adds to a minimal
# ordinary program. Feed C via stdin so generated sources are never counted.
.PHONY: compiler-share
compiler-share: ready build/compiler.slop
	@"$(SLOPC)" < tools/compiler_share.slop > build/slop-share.c
	@$(NATIVE) build/slop-share < build/slop-share.c
	@printf '%s\n' 'fn main()->Unit=()' | "$(SLOPC)" > build/share-empty.c
	@"$(SLOPC)" --compiler < build/compiler.slop > build/share-live.c
	@$(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) -Ibootstrap -pthread -MM -MT unit -x c - < build/share-empty.c > build/share-empty.d
	@$(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) -Ibootstrap -pthread -MM -MT unit -x c - < build/share-live.c > build/share-live.d
	@build/slop-share build/share-empty.d build/share-live.d $(SOURCES)

# Probe the syntax used by the live compiler. If an older parser rejects
# the probe, it must also accept the control in its own language. Never
# retry errors in the live source or depend on exact diagnostic wording.
# Old scanners recognize | from unions, but reject a single & before parsing.
selfhost: build/compiler.slop
	@set -eu; compiler="$(SLOPC)"; \
	if [ "$$compiler" = build/slopc ] && [ ! -x "$$compiler" ]; then \
	    $(MAKE) --no-print-directory build/seed; compiler=build/seed; \
	fi; \
	command -v "$$compiler" >/dev/null || { echo 'Run make bootstrap or set SLOPC to a native compiler.' >&2; exit 1; }; \
	slop_compiler_probe() { printf '%s\n' 'type Token = Eof(usize)' \
	    'fn next_token(src:Bytes,i:usize)->Token = Eof(i)' \
	    'fn parse(mut p:Parser)->Unit = ()' "$$@"; }; \
	if slop_compiler_probe 'type Flag = On | Off' \
	    'fn image()->Bytes = compiler_image()' \
	    'fn set_bit(a b:usize)->usize = (a+%b)|1' \
	    'fn compile(mut self:Compiler)->Unit = if On!=Off { match On { On | Off => () } }' \
	    | "$$compiler" --compiler > build/probe.c 2> build/probe.err; then \
	    test -s build/probe.c; \
	else \
	    status=$$?; \
	    case "$$status:$$(cat build/probe.err)" in \
	        '1:syntax '*|'1:compile '*) if [ -s build/probe.c ]; then cat build/probe.err >&2; exit 1; fi ;; \
	        *) cat build/probe.err >&2; exit "$$status" ;; \
	    esac; \
	    slop_compiler_probe 'fn compile(mut self:Compiler)->Unit = ()' | "$$compiler" --compiler > build/control.c; \
	    test -s build/control.c; \
	    echo 'Upgrading through the checked Slop C snapshot.'; \
	    $(MAKE) --no-print-directory build/seed; \
	    compiler=build/seed; \
	fi; \
	"$$compiler" --compiler < $< > build/candidate.c
	$(NATIVE) build/candidate < build/candidate.c
	build/candidate --compiler < $< > build/stage2.c
	$(NATIVE) build/stage2 < build/stage2.c
	build/stage2 --compiler < $< > build/stage3.c
	cmp build/stage2.c build/stage3.c
	$(NATIVE) build/stage3 < build/stage3.c
	@echo 'Stage 2 and 3 generated identical C.'
	@if cmp -s build/stage2 build/stage3; then echo 'Native binaries also match.'; fi
	rm -f build/slopc.tmp
	cp build/stage3 build/slopc.tmp
	mv build/slopc.tmp build/slopc

# A user-supplied compiler is authoritative even on a fresh checkout.
ready: | build
	@if [ "$(SLOPC)" = build/slopc ] && [ ! -x build/slopc ]; then $(MAKE) --no-print-directory bootstrap >&2; fi

EXAMPLES := hello factorial overlap reply wc first_line read_sizes unhex log_offsets generics line_offsets deltas inventory line_totals cheapest logbook_test jobs_test replicated_log_test replicated_kv_test accumulate status report history workers worker_filter threshold sum_even stream pipeline columns row_error adjust permissions calculator nested commands copy_file inspect_file text check_utf8
EXAMPLE_BINS := $(addprefix build/examples/,$(EXAMPLES))
.PHONY: build/slop-test $(EXAMPLE_BINS)

build/slop-test: tools/test.slop tools/saved_passes.slop compiler/tokenizer.slop std/process.slop std/option.slop std/supervisor.slop std/files.slop std/inspect.slop std/io.slop std/fs.slop std/utf8.slop | ready
	@set -eu; tmp=build/test.$$$$; \
	trap 'rm -f "$$tmp.c" "$$tmp.bin"' EXIT; \
	"$(SLOPC)" --root . --file tools/test.slop > "$$tmp.c"; \
	$(NATIVE) "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" $@

build/examples: | build
	@mkdir -p build/examples

$(EXAMPLE_BINS): build/examples/%: examples/%.slop | build/examples ready
	"$(SLOPC)" --no-verify --root . --file $< > $@.c
	$(NATIVE) $@ < $@.c

check: all
	$(MAKE) --no-print-directory $(EXAMPLE_BINS) SLOPC=build/slopc
	build/slop-test --no-verify --built build/examples
	printf 'fn add(a b:usize)->usize = a+b\n' | build/slop-outline > build/outline.out
	printf 'add\t0\n' | cmp - build/outline.out
	printf 'fn add( a b:usize )->usize=a + b' | build/slop-fmt > build/fmt.out
	printf 'fn add(a b:usize)->usize = a+b\n' | cmp - build/fmt.out
	build/slop-fmt < tools/fmt.slop | cmp - tools/fmt.slop
	build/slopc --file examples/reply.slop --focus show --callers > build/callers.out
	printf 'main\n' | cmp - build/callers.out
	build/slopc --focus count --replace 'hits+1' '1+hits' --emit-c < examples/overlap.slop > build/focus.c
	build/slopc --focus main --body 'print_num(42)' --emit-c < examples/hello.slop > build/focus-main.c
	printf 'fn main()->Unit = print_num(42)\n' | build/slopc > build/clean-main.c
	cmp build/focus-main.c build/clean-main.c
	@echo 'All $(words $(EXAMPLES)) examples, outline and native Focus passed.'

# This opt-in comparison needs Python. The command itself is native.
check-focus: ready
	$(PYTHON) -m tools.check_focus --compiler "$(SLOPC)" --jobs 3

check-unused: ready
	SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/check_unused.py

# Advisory only. Keep the native check target independent of Python.
check-arena: ready
	SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/check_arena.py

check-cache: ready
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest bootstrap.test_disk_cache bootstrap.test_file_recheck \
	    bootstrap.test_generic_modules.GenericFileSessionTests bootstrap.test_library_boundaries
	$(PYTHON) -m tools.check_cache --compiler "$(SLOPC)" --jobs 3

# Construct new proofs and replay the WASI examples without site packages.
check-certificate: ready
	@set -eu; work=$$(mktemp -d build/certificate.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	export SLOPC="$(SLOPC)"; \
	$(PYTHON) -I -S tools/certify.py examples/contracts/service.slop --no-z3 -o "$$work/service.proof"; \
	$(PYTHON) -I -S tools/certify.py examples/contracts/service.slop --recheck "$$work/service.proof"; \
	$(PYTHON) -I -S tools/certify.py examples/contracts/lower_bound.slop --no-z3 \
	    --target wasm32-wasi -o "$$work/search.proof"; \
	$(PYTHON) -I -S tools/certify.py examples/contracts/lower_bound.slop \
	    --target wasm32-wasi --recheck "$$work/search.proof"; \
	$(PYTHON) -I -S tools/certify.py apps/ts/utf8.slop --library char_at \
	    --no-z3 -o "$$work/reader.proof"; \
	$(PYTHON) -I -S tools/certify.py apps/ts/utf8.slop --library char_at \
	    --recheck "$$work/reader.proof"
	SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/replay_proofs.py

# Build the standalone native Slop proof kernel and replay saved proofs through it.
NATIVE_KERNEL_SOURCES := $(sort $(wildcard tools/native_kernel/*.slop))
build/slop-verify: CPPFLAGS += -DSLOP_RECURSION_LIMIT=16384
build/slop-verify: $(NATIVE_KERNEL_SOURCES) | ready
	@set -eu; tmp=$@.$$$$; \
	trap 'rm -f "$$tmp.c" "$$tmp.bin"' EXIT; \
	"$(SLOPC)" --root . --file tools/native_kernel/main.slop > "$$tmp.c"; \
	$(NATIVE) "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" "$@"

check-native-kernel: build/slop-verify
	SLOPC="$(SLOPC)" SLOP_VERIFY="build/slop-verify" $(PYTHON) -I -S tools/replay_proofs.py --native-kernel
	@if [ -x build/slopc32 ]; then \
	    SLOPC="build/slopc32" SLOP_VERIFY="build/slop-verify" $(PYTHON) -I -S tools/replay_proofs.py --native-kernel apps/ts; \
	fi

# Check the proof of the kernel's rules in proofs/kernel. Then let the proved
# checker decide every saved proof again. Both need the pinned Lean release.
# Native proofs for the other word size also need build/slopc32.
LEAN ?= $(if $(wildcard build/lean/bin/lake),$(abspath build/lean/bin))
check-kernel-proof: export PATH := $(if $(LEAN),$(LEAN):)$(PATH)
check-kernel-proof: ready
	SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/check_kernel_proof.py --compiler "$(SLOPC)" $(patsubst %,--compiler %,$(wildcard build/slopc32))
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest tools.test_kernel_proof

# Network access is opt-in. The archive must have the pinned hash before
# anything reads it. It holds programs for Linux on x86-64.
LEAN_PIN = proofs/kernel/lean.sha256
LEAN_ARCHIVE = $(lastword $(shell cat $(LEAN_PIN)))
LEAN_RELEASE = $(lastword $(subst :, ,$(shell cat proofs/kernel/lean-toolchain)))
fetch-lean: | build
	curl -fsSL --retry 3 -o "build/$(LEAN_ARCHIVE)" "https://github.com/leanprover/lean4/releases/download/$(LEAN_RELEASE)/$(LEAN_ARCHIVE)"
	cd build && sha256sum --check ../$(LEAN_PIN)
	rm -rf build/lean && mkdir build/lean
	tar --zstd -xf "build/$(LEAN_ARCHIVE)" -C build/lean --strip-components=1
	rm "build/$(LEAN_ARCHIVE)"

build/slopc32: build/compiler.slop | ready
	"$(SLOPC)" --compiler < $< > $@.c
	$(call NATIVE,-m32) $@ < $@.c

# Each group runs independently after the compiler and suite runner exist.
# Use make -j2 check-verified to run two at a time on a small worker. CI gives
# each group its own job.
.PHONY: verified-language verified-data verified-code verified-wasm verified-searches verified-writes verified-buffers verified-library verified-replay verified-contracts verified-models verified-examples
verified-language verified-data verified-code verified-wasm verified-searches verified-writes verified-buffers verified-library verified-replay verified-contracts verified-models: build/slop-test

verified-language:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_verified lab.test_policy lab.test_partial_proofs lab.test_promises lab.test_versions lab.test_induction lab.test_assertions \
	    lab.test_ghosts lab.test_proof_calls lab.test_definitions lab.test_definition_facts lab.test_slice_calls lab.test_lemmas \
	    lab.test_module_contracts lab.test_mut_contracts lab.test_outcomes lab.test_evaluate lab.test_baseline lab.test_second_tries

verified-data:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_byte_contracts lab.test_bit_contracts lab.test_bit_sets lab.test_csv_window lab.test_awk_columns lab.test_data_contracts lab.test_storage lab.test_record_slices \
	    lab.test_output_contracts lab.test_parallel_contracts lab.test_supervised_contracts lab.test_invariants \
	    lab.test_ts_proofs lab.test_prove_ts_maps lab.test_ts_bytes lab.test_ts_slices lab.test_ts_lookup lab.test_ts_iteration lab.test_ts_offsets \
	    lab.test_static_calls lab.test_function_vectors

verified-code:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    bootstrap.test_integer_runtime lab.test_prove_integers lab.test_signed_products \
	    lab.test_command_result lab.test_exact_result lab.test_structured_results \
	    lab.test_local_state lab.test_proven_arithmetic lab.test_variable_arithmetic \
	    lab.test_code_division lab.test_machine_words lab.test_native_words lab.test_output_coverage

verified-wasm:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_wasm_proof lab.test_wasm_memory lab.test_wasm_loops lab.test_byte_sets lab.test_caller_promises

# Byte comparisons, searches and nested loops in linked libraries.
verified-searches:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest lab.test_search_loops lab.test_loop_nests

# Functions that write into their caller's slice. The first group has the source
# proof and hand-written modules. The second compiles its programs with Zig.
verified-writes:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_loan_check lab.test_write_proofs lab.test_linked_memory lab.test_smaller_claims

verified-buffers:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_wasm_writes lab.test_buffers

verified-library:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_library lab.test_bundle lab.test_verify_limits lab.test_native_proof lab.test_arm64_proof

verified-replay:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_certificates lab.test_slice_certificates lab.test_range_certificates lab.test_byte_certificates \
	    lab.test_integer_kernel lab.test_local_witness lab.test_local_focus lab.test_proof_build \
	    lab.test_linked_proof lab.test_linked_ranges lab.test_output_certificates lab.test_vector_certificates \
	    lab.test_count_certificates lab.test_product_certificates lab.test_division_certificates \
	    lab.test_parallel_certificates lab.test_module_proofs tools.test_replay_proofs

verified-contracts:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_integer_contracts lab.test_signed_contracts lab.test_slice_contracts lab.test_dropped_tasks lab.test_option_contracts \
	    lab.test_union_contracts lab.test_generic_contracts lab.test_focus_proof lab.test_proof_cache \
	    lab.test_proof_session \
	    tools.test_focus_preview tools.test_fuzz
	$(PYTHON) -m lab.check_focus_proofs --compiler "$(SLOPC)" --check-reuse
	$(PYTHON) -S -m lab.check_focus_proofs --compiler "$(SLOPC)" --no-z3

# Each of these proofs describes part of the compiler or the C runtime and pins
# that source. After an edit to it, the proof fails until someone reviews it.
verified-models:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    lab.test_proof_cli lab.test_prove_bounds lab.test_prove_scan lab.test_prove_tokenizer lab.test_prove_decimal \
	    lab.test_prove_successor lab.test_prove_progress lab.test_prove_report lab.test_prove_stream lab.test_prove_copy lab.test_prove_text \
	    lab.test_prove_history lab.test_prove_format lab.test_prove_vector lab.test_prove_range lab.test_prove_workers

# Prove and run all contract examples with site packages disabled.
check-no-z3: build/slop-test
	@set -eu; work=$$(mktemp -d build/check-bare.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	printf '%s\n' '#!/bin/sh' 'exec "$$SLOP_CHECK_PYTHON" -I -S "$$@"' > "$$work/python"; \
	chmod 700 "$$work/python"; \
	SLOP_CHECK_PYTHON="$(PYTHON)" PYTHON="$$PWD/$$work/python" SLOPC="$(SLOPC)" \
	    ./slop test --all --no-z3 --suite examples/contracts/tests.tsv --root examples/contracts

# The same examples again, with Z3 answering the proof questions.
verified-examples: check-no-z3
	PYTHON="$(PYTHON)" SLOPC="$(SLOPC)" ./slop test --all --suite examples/contracts/tests.tsv --root examples/contracts
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest tools.test_runner tools.test_files tools.test_parse tools.test_sim \
	    tools.test_sim_net tools.test_replicated_log tools.test_linearize tools.test_replicated_kv

# Start the two longest groups first when running two at a time.
check-verified: verified-wasm verified-searches verified-writes verified-buffers verified-library verified-replay verified-data verified-language verified-code verified-models verified-contracts verified-examples

check-proofs: ready check-verified
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest benchmarks.test_guided

# The normal native check covers the inventory example without Python.
check-map: ready
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest bootstrap.test_map
	SLOPC="$(SLOPC)" $(PYTHON) -m benchmarks.maps

# Honor the selected compiler and flags on each explicit build. Concurrent
# builds must never expose a partial source, translation or executable.
build/slop-outline: compiler/tokenizer.slop tools/outline.slop | ready
	@set -eu; tmp=build/outline.$$$$; \
	trap 'rm -f "$$tmp.c" "$$tmp.bin"' EXIT; \
	"$(SLOPC)" --root . --file tools/outline.slop > "$$tmp.c" || { \
	    echo 'Cannot build outline. Run make check to upgrade an older compiler.' >&2; exit 1; \
	}; \
	$(NATIVE) "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" $@

build/slop-fmt: compiler/tokenizer.slop tools/fmt.slop | ready
	@set -eu; tmp=build/fmt.$$$$; \
	trap 'rm -f "$$tmp.c" "$$tmp.bin"' EXIT; \
	"$(SLOPC)" --root . --file tools/fmt.slop > "$$tmp.c"; \
	$(NATIVE) "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" $@

outline: build/slop-outline
	@build/slop-outline

prove-ts-maps: ready
	@$(PYTHON) -m lab.prove_ts_maps --compiler "$(SLOPC)"

prove-scan: ready
	@$(PYTHON) -m lab.prove_scan --compiler "$(SLOPC)"

prove-decimal: ready
	@$(PYTHON) -m lab.prove_decimal --compiler "$(SLOPC)"

prove-tokenizer: ready
	@$(PYTHON) -m lab.prove_tokenizer --compiler "$(SLOPC)"

prove-bounds: ready
	@$(PYTHON) -m lab.prove_bounds --compiler "$(SLOPC)"

prove-successor: ready
	@$(PYTHON) -m lab.prove_successor --compiler "$(SLOPC)"

prove-progress:
	@$(PYTHON) -m lab.prove_progress

prove-range:
	@$(PYTHON) -m lab.prove_range

prove-vector:
	@$(PYTHON) -m lab.prove_vector

prove-report: ready
	@$(PYTHON) -m lab.prove_report --compiler "$(SLOPC)"

prove-stream: ready
	@$(PYTHON) -m lab.prove_stream --compiler "$(SLOPC)"

prove-copy: ready
	@$(PYTHON) -m lab.prove_copy --compiler "$(SLOPC)"

prove-text: ready
	@$(PYTHON) -m lab.prove_text --compiler "$(SLOPC)"

prove-history:
	@$(PYTHON) -m lab.prove_history

prove-workers:
	@$(PYTHON) -m lab.prove_workers

prove-chunks:
	@$(PYTHON) -m lab.prove_chunks

prove-receipts:
	@$(PYTHON) -m lab.prove_receipts

prove-integers:
	@$(PYTHON) -m lab.prove_integers

prove-format:
	@$(PYTHON) -m lab.prove_format

test: check
	$(PYTHON) -m unittest discover -s bootstrap
	$(PYTHON) -m unittest discover -s lab
	$(PYTHON) -m unittest benchmarks.test_baseline benchmarks.test_guided benchmarks.verified_python.test_verify
	$(PYTHON) -m unittest discover -s benchmarks/blood -t .
	$(PYTHON) -m unittest discover -s tools
	$(PYTHON) -m unittest benchmarks.test_repairs.ReplayTests

# The compiler, command line and benchmark tests that no other CI job runs. A new
# module needs a place in one group. tools/test_ci.py fails until it has one.
TESTS := tests-compiler tests-modules tests-language tests-runtime tests-tools tests-apps
.PHONY: check-tests $(TESTS)
check-tests: $(TESTS)
$(TESTS): build/slop-test build/slop-outline

tests-compiler:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    bootstrap.test_compiler bootstrap.test_type_internals bootstrap.test_node_kinds \
	    bootstrap.test_checker_stable bootstrap.test_tree_rules bootstrap.test_seed bootstrap.test_seed_tools \
	    bootstrap.test_parse bootstrap.test_lex bootstrap.test_diagnostics bootstrap.test_hints \
	    bootstrap.test_pattern_errors

tests-modules:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    bootstrap.test_c_bootstrap bootstrap.test_effects bootstrap.test_callback_effects bootstrap.test_modules \
	    bootstrap.test_generic_modules bootstrap.test_library_boundaries bootstrap.test_generic_library \
	    bootstrap.test_file_recheck bootstrap.test_recheck bootstrap.test_disk_cache \
	    bootstrap.test_private_records bootstrap.test_vector_modules bootstrap.test_generic_parser \
	    bootstrap.test_vec_parser bootstrap.test_vec_reject

tests-language:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    bootstrap.test_callbacks bootstrap.test_generic_callbacks bootstrap.test_lambdas \
	    bootstrap.test_ownership bootstrap.test_view_lifetimes bootstrap.test_owner_params bootstrap.test_record_owners bootstrap.test_union_owners \
	    bootstrap.test_worker_owner bootstrap.test_scratch bootstrap.test_copy bootstrap.test_mut \
	    bootstrap.test_mut_results bootstrap.test_result bootstrap.test_generics bootstrap.test_records \
	    bootstrap.test_nested_vectors bootstrap.test_vector_programs bootstrap.test_slices bootstrap.test_writable_slices \
	    bootstrap.test_static_functions bootstrap.test_typed_bindings bootstrap.test_value_equality \
	    bootstrap.test_match_alternatives bootstrap.test_match_expressions bootstrap.test_match_values \
	    bootstrap.test_guards bootstrap.test_guarded bootstrap.test_flow bootstrap.test_iter \
	    bootstrap.test_chunks bootstrap.test_row_error bootstrap.test_recursion bootstrap.test_own_names

tests-runtime:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    bootstrap.test_system bootstrap.test_stdin bootstrap.test_stream bootstrap.test_stream_runtime \
	    bootstrap.test_streams bootstrap.test_utf8_stream bootstrap.test_text bootstrap.test_pipes \
	    bootstrap.test_host bootstrap.test_capture_signals bootstrap.test_command_dirs \
	    bootstrap.test_process_pool bootstrap.test_workers bootstrap.test_queue bootstrap.test_durable \
	    bootstrap.test_file_info bootstrap.test_file_input bootstrap.test_file_sink bootstrap.test_inspect \
	    bootstrap.test_scan_if bootstrap.test_scan_limited bootstrap.test_probe_files \
	    bootstrap.test_unpack_workers bootstrap.test_search_runtime bootstrap.test_marks bootstrap.test_regex bootstrap.test_map \
	    bootstrap.test_numbered_keys bootstrap.test_word_heap bootstrap.test_sharing bootstrap.test_history bootstrap.test_real \
	    bootstrap.test_real_format bootstrap.test_integers bootstrap.test_integer_modes bootstrap.test_bitwise

tests-tools: build/slop-fmt
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    tools.test_migrate tools.test_api_diff \
	    tools.test_cli tools.test_isolation tools.test_fmt tools.test_rename tools.test_refs tools.test_guide tools.test_holes tools.test_cover tools.test_receipt tools.test_changes tools.test_mcp tools.test_lsp tools.test_focus_names tools.test_outline tools.test_encoding \
	    tools.test_wasm tools.test_tree_reader tools.test_focus tools.test_focus_case tools.test_focus_compact tools.test_focus_graph \
	    tools.test_focus_options tools.test_native_focus tools.test_focus_goldens tools.test_generic_focus tools.test_callback_focus \
	    tools.test_records_focus tools.test_callers tools.test_impact tools.test_recheck tools.test_repairs tools.test_distribution \
	    tools.test_view_diagnostics tools.test_replay_32_bit tools.test_card tools.test_unused tools.test_arena tools.test_native_kernel

# CI only lets this group mount folders, as test_sdu and test_tree_library do.
tests-apps:
	SLOPC="$(SLOPC)" $(PYTHON) -m unittest \
	    tools.test_sgrep tools.test_sgrep_dialect tools.test_sgrep_report tools.test_sgrep_style \
	    tools.test_sgrep_types tools.test_sfd tools.test_sdu tools.test_sjq tools.test_sawk tools.test_scsv \
	    tools.test_sdiff tools.test_sparallel tools.test_tree_library benchmarks.blood.test_campaign benchmarks.blood.test_memory \
	    benchmarks.blood.test_options benchmarks.blood.test_run benchmarks.blood.test_saved \
	    benchmarks.blood.test_series benchmarks.test_baseline benchmarks.test_guided benchmarks.test_kernels \
	    benchmarks.test_apps benchmarks.test_bend benchmarks.test_trials benchmarks.test_multivendor benchmarks.verified_python.test_verify lab.test_slop lab.test_tokens

# Opt in to building and executing deliberately edited native compilers.
test-repairs: all
	$(PYTHON) -m unittest -v benchmarks.test_process benchmarks.test_repairs

benchmark: test
	$(PYTHON) -m benchmarks.tokens
	$(PYTHON) -m benchmarks.features --check
	$(PYTHON) -m benchmarks.features --guards --check
	$(PYTHON) -m benchmarks.features --compiler-syntax --check
	$(PYTHON) -m benchmarks.generics --check
	$(PYTHON) -m benchmarks.edits --check
	$(PYTHON) -m benchmarks.edits --files apps/*.slop --root . --check

# The tools are normal Slop programs. Build once before benchmarking so
# compilation never enters a timed sample. Install each binary atomically.
apps: $(addprefix build/,$(APPS))

# Compare the TypeScript parser with trees recorded from TypeScript 7.1.
check-ts: ready
	@SLOPC="$(SLOPC)" $(PYTHON) -m unittest tools.test_sts tools.test_ts_reader tools.test_ts_positions tools.test_ts_compare tools.test_ts_translate tools.test_saved_state

# Check a separately linked copy of the parser's arithmetic on Linux x86-64.
check-ts-positions: ready
	@set -eu; work=$$(mktemp -d build/check-positions.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	export SLOPC="$(SLOPC)" PYTHON="$(PYTHON)" CC="$(CC)"; \
	set -- lib apps/ts/positions.slop --proof apps/ts/positions.proof \
	  --export raw_tag --export raw_start --export raw_end --export stored_tag \
	  --export list_base --export node_id --export list_id --export node_index \
	  --export list_index --export child_index --export last_child; \
	./slop "$$@" -o "$$work/positions.so"; \
	./slop "$$@" --recheck "$$work/positions.so"

# Go is optional. Feed its UTF-8 decoder exactly the same inputs as Slop.
check-ts-utf8: ready
	@set -eu; work=$$(mktemp -d build/check-utf8.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/ts/compile.py --reader > "$$work/reader.h"; \
	cp tools/ts/check_utf8.go "$$work/main.go"; \
	GOWORK=off go run "$$work/main.go"

# An offline end-to-end check with known answers. Stage each command's output
# so an error in an earlier pipeline stage cannot be hidden by a later one.
check-apps: apps
	@set -eu; work=$$(mktemp -d build/check-apps.XXXXXX); \
	trap 'rm -rf "$$work"' EXIT; \
	( cd "$$work"; mkdir logs; \
	  printf '%s\n' '{"status":503,"ms":137}' '{"status":200,"ms":200}' \
	      '{"status":404,"ms":53}' > logs/events.jsonl; \
	  printf 'ignored\n' > logs/other.txt; \
	  ../sfd -e jsonl '' logs > files; \
	  printf 'logs/events.jsonl\n' | cmp - files; \
	  ../sdu -b -s logs > size; \
	  printf '79\tlogs\n' | cmp - size; \
	  ../sgrep '"status":[45]' "$$(cat files)" > failures; \
	  ../sjq -r '.ms' < failures > durations; \
	  ../sawk '{ sum += $$1 } END { print NR, sum }' < durations > report; \
	  printf '2 190\n' | cmp - report; \
	  printf 'service,status\n"front,end",503\napi,200\n"front,end",404\n' > calls.csv; \
	  ../scsv frequency -s service calls.csv > services; \
	  printf 'field,value,count\nservice,"front,end",2\nservice,api,1\n' | cmp - services; \
	  printf '2 180\n' > before; \
	  status=0; ../sdiff -u before report > changes || status=$$?; \
	  test "$$status" = 1; \
	  printf '%s\n' '--- before' '+++ report' '@@ -1 +1 @@' '-2 180' '+2 190' | cmp - changes; \
	  ../sparallel -j2 -k printf '%s\n' '{#} {}' ::: 'front end' api > workers; \
	  printf '%s\n' '1 front end' '2 api' | cmp - workers; \
	  printf '%s\0' 'front end' api > items; \
	  ../sparallel --xargs -0 -n2 printf '%s, %s\n' < items > joined; \
	  printf '%s\n' 'front end, api' | cmp - joined; \
	  ../sparallel -kj2 ../scsv count '{}' ::: calls.csv services > counts; \
	  printf '3\n2\n' > expected; \
	  ../sdiff expected counts; \
	); \
	printf '%s\n' 'fn emit()->Unit = ()' 'fn main()->Unit = emit()' > "$$work/a.slop"; \
	printf '%s\n' 'fn emit()->Unit = print_num(1)' 'fn main()->Unit = emit()' > "$$work/b.slop"; \
	status=0; SLOPC="$(SLOPC)" ./slop diff --checked "$$work/a.slop" "$$work/b.slop" > "$$work/symbols" || status=$$?; \
	test "$$status" = 1; \
	printf '%s\n' 'modified emit  callers ["main"]  effects [] -> ["io"]' \
	    'affected main  effects [] -> ["io"]' | cmp - "$$work/symbols"
	@echo 'All $(words $(APPS)) Slop tools passed. The two failed requests took 190 ms in total.'

# Replay the proofs for every requested build, even after a compiler change.
.PHONY: build/sts
build/sts: apps/sts.slop apps/ts/modules.json tools/ts/compile.py | ready
	@SLOPC="$(SLOPC)" $(PYTHON) -I -S tools/ts/compile.py --no-verify --build \
	    $(CC) -std=c11 $(CPPFLAGS) $(PROBES) $(APPFLAGS) $(STACK_FLAGS) -Ibootstrap -pthread $(LDFLAGS) -x c - $(MATH_LIB)

# Some apps have contracts. `make verified-data` proves them, not this build.
TRANSLATE = "$(SLOPC)" --root . --no-verify --file "$<"
$(addprefix build/,$(APPS)): build/%: apps/%.slop | ready
	@set -eu; tmp=$@.$$$$; \
	trap 'rm -f "$$tmp.c" "$$tmp.bin"' EXIT; \
	$(TRANSLATE) > "$$tmp.c"; \
	$(CC) -std=c11 $(CPPFLAGS) $(PROBES) $(APPFLAGS) $(STACK_FLAGS) -Ibootstrap -pthread $(LDFLAGS) -x c - $(MATH_LIB) -o "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" "$@"

# Network access is opt-in. Ordinary builds and tests need no Blood binaries.
blood-summary:
	@$(PYTHON) -m benchmarks.blood.saved

blood-fetch:
	$(PYTHON) -m benchmarks.blood.releases

blood-check: apps
	$(PYTHON) -m benchmarks.blood.run --coverage-only

blood-extra: apps
	$(PYTHON) -m benchmarks.blood.run --extra

# Match the instruction level of the reference releases for timed builds.
blood-benchmark blood-series blood-series-full blood-validation blood-confirmation blood-memory blood-options: APPFLAGS = -O3 -march=x86-64-v3
blood-benchmark: apps
	$(PYTHON) -m benchmarks.blood.run --json build/blood/results.json

blood-series: apps
	$(PYTHON) -m benchmarks.blood.series

blood-series-full: apps
	$(PYTHON) -m benchmarks.blood.series --extended

blood-validation: apps
	$(PYTHON) -m benchmarks.blood.series --validation

blood-confirmation: apps
	$(PYTHON) -m benchmarks.blood.series --confirmation

blood-options: apps
	$(PYTHON) -m benchmarks.blood.options --json build/blood/options.json

blood-memory: apps
	$(PYTHON) -m benchmarks.blood.memory

# ROOT is also a common environment variable outside Slop. Treat it as
# an import boundary only when the caller explicitly passes it to make.
ifeq ($(origin ROOT),command line)
RUN_ROOT = $(if $(ROOT),--root "$(ROOT)")
else
RUN_ROOT =
endif
run: ready
ifeq ($(origin VERIFY):$(VERIFY),command line:0)
	@"$(SLOPC)" --no-verify --file "$(FILE)" $(RUN_ROOT) > build/program.c
	@$(NATIVE) build/program < build/program.c
	@build/program
else
	@SLOPC="$(SLOPC)" PYTHON="$(PYTHON)" ./slop run --verify "$(FILE)" $(RUN_ROOT)
endif

PREFIX ?= /usr/local
.PHONY: install dist check-dist
# Release binaries must not require the build machine's CPU features.
install dist: APPFLAGS = -O2
ifeq ($(shell uname -s 2>/dev/null),Darwin)
# Keep the temporary file's process ID out of the Mach-O UUID and signature.
install dist: LDFLAGS += -Wl,-reproducible,-final_output,$(@F)
endif
install dist: selfhost build/slop-test build/slop-outline build/slop-fmt apps
install:
	$(PYTHON) -I -S tools/distribute.py install --prefix "$(PREFIX)" --destdir "$(DESTDIR)" $(APPS)

dist:
	$(PYTHON) -I -S tools/distribute.py dist $(APPS)

check-dist: dist
	SLOP_DIST="$(CURDIR)/build/dist" $(PYTHON) -m unittest tools.test_distribution

clean:
	rm -rf build
