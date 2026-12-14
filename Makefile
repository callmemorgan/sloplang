PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
SLOPC ?= build/slopc
CC ?= cc
CFLAGS ?= -O2
FILE ?= examples/hello.slop

# Match bootstrap.sources.compiler_source(), including original line endings.
FRONT := compiler/tokenizer.slop compiler/parser.slop
SOURCES := $(FRONT) $(sort $(filter-out $(FRONT),$(wildcard compiler/*.slop)))
BRIDGE := bootstrap/bridge/v2
# Read C from stdin so that stage-specific filenames cannot affect the binary.
NATIVE = $(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) -Ibootstrap $(LDFLAGS) -x c - -o

.PHONY: all bootstrap selfhost check test test-repairs benchmark run clean ready build/compiler.slop build/slop-outline outline prove-scan
.NOTPARALLEL:
.DELETE_ON_ERROR:

# Rebuild natively if a compiler is already available. The recursive build
# runs only after ready finishes, even when make was launched with -j.
all: ready
	$(MAKE) --no-print-directory selfhost
	$(MAKE) --no-print-directory build/slop-outline SLOPC=build/slopc

# Python reads the pinned bridge. Only Slop reads the current compiler sources.
bootstrap: build/compiler.slop
	$(PYTHON) -m bootstrap.compiler > build/seed.c
	$(NATIVE) build/seed < build/seed.c
	build/seed --compiler < $< > build/stage1.c
	rm -f build/slopc.tmp
	$(NATIVE) build/slopc.tmp < build/stage1.c
	mv build/slopc.tmp build/slopc

build:
	@mkdir -p build

# Always read the current sources, even if an old aggregate has a newer timestamp.
build/compiler.slop: $(SOURCES) | build
	cat $(SOURCES) > $@

# Probe a fixed input before touching the live source. Only the known errors
# for a second type (d2a9950) or the diagnostic primitive (de60cbf) need v2.
# A previous emitter may produce different C, so compare two live generations.
selfhost: build/compiler.slop
	@command -v "$(SLOPC)" >/dev/null || { echo 'Run make bootstrap or set SLOPC to a native compiler.' >&2; exit 1; }
	@set -eu; compiler="$(SLOPC)"; \
	if printf '%s\n' 'type Token = Eof(usize)' 'type Probe = Ready' \
	    'fn next_token(src:Bytes,i:usize)->Token = Eof(i)' \
	    'fn parse(mut p:Parser)->Unit = ()' 'fn compile(mut self:Compiler)->Unit = problem(0,"","","","","",0)' \
	    | "$$compiler" --compiler > /dev/null 2> build/probe.err; then :; \
	else \
	    status=$$?; \
	    case "$$status:$$(cat build/probe.err)" in \
	        '1:compile 24 42 unsupported declaration'|'1:compile 164 171 unknown function') ;; \
	        *) cat build/probe.err >&2; exit "$$status" ;; \
	    esac; \
	    echo 'Upgrading through the Slop v2 bridge.'; \
	    if command -v sha256sum >/dev/null; then sha256sum $(BRIDGE).slop; \
	    else shasum -a 256 $(BRIDGE).slop; fi > build/bridge.sha256; \
	    cmp -s build/bridge.sha256 $(BRIDGE).sha256 || { \
	        echo 'Bootstrap bridge checksum mismatch.' >&2; exit 1; \
	    }; \
	    "$$compiler" --compiler < $(BRIDGE).slop > build/bridge.c || { \
	        echo 'Cannot build the bridge. For a compiler older than for/self, run make bootstrap.' >&2; exit 1; \
	    }; \
	    $(NATIVE) build/bridge < build/bridge.c; \
	    compiler=build/bridge; \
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

check: all
	build/slopc < examples/hello.slop > build/hello.c
	$(NATIVE) build/hello < build/hello.c
	build/hello > build/hello.out
	printf '%s\n' 'Hello from Slop!' | cmp - build/hello.out
	build/slopc < examples/factorial.slop > build/factorial.c
	$(NATIVE) build/factorial < build/factorial.c
	build/factorial > build/factorial.out
	printf '%s\n' 3628800 | cmp - build/factorial.out
	build/slopc < examples/overlap.slop > build/overlap.c
	$(NATIVE) build/overlap < build/overlap.c
	build/overlap > build/overlap.out
	printf '%s\n' 2 | cmp - build/overlap.out
	build/slopc < examples/reply.slop > build/reply.c
	$(NATIVE) build/reply < build/reply.c
	build/reply > build/reply.out
	printf '%s\n' 42 offline waiting | cmp - build/reply.out
	build/slopc < examples/wc.slop > build/wc.c
	$(NATIVE) build/wc < build/wc.c
	printf 'one two\nthree' | build/wc > build/wc.out
	printf 'lines 1\nwords 3\nbytes 13\n' | cmp - build/wc.out
	printf 'fn add(a b:usize)->usize = a+b\n' | build/slop-outline > build/outline.out
	printf 'add\t0\n' | cmp - build/outline.out
	@echo 'All five examples and the outline tool passed.'

# Honor the selected compiler and flags on each explicit build. Concurrent
# builds must never expose a partial source, translation or executable.
build/slop-outline: compiler/tokenizer.slop tools/outline.slop | ready
	@set -eu; tmp=build/outline.$$$$; \
	trap 'rm -f "$$tmp.slop" "$$tmp.c" "$$tmp.bin"' EXIT; \
	cat $^ > "$$tmp.slop"; \
	"$(SLOPC)" < "$$tmp.slop" > "$$tmp.c" || { \
	    echo 'Cannot build outline. Run make check to upgrade an older compiler.' >&2; exit 1; \
	}; \
	$(NATIVE) "$$tmp.bin" < "$$tmp.c"; \
	mv "$$tmp.bin" $@

outline: build/slop-outline
	@build/slop-outline

prove-scan: ready
	@$(PYTHON) -m lab.prove_scan --compiler "$(SLOPC)"

test: check
	$(PYTHON) -m unittest discover -s bootstrap
	$(PYTHON) -m unittest discover -s lab
	$(PYTHON) -m unittest benchmarks.test_baseline benchmarks.verified_python.test_verify
	$(PYTHON) -m unittest discover -s tools
	$(PYTHON) -m unittest benchmarks.test_repairs.ReplayTests

# Opt in to building and executing deliberately edited native compilers.
test-repairs: all
	$(PYTHON) -m unittest -v benchmarks.test_process benchmarks.test_repairs

benchmark: test
	$(PYTHON) -m benchmarks.tokens
	$(PYTHON) -m benchmarks.features --check
	$(PYTHON) -m benchmarks.edits --check

run: ready
	@"$(SLOPC)" < "$(FILE)" > build/program.c
	@$(NATIVE) build/program < build/program.c
	@build/program

clean:
	rm -rf build
