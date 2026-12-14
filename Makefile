PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
SLOPC ?= build/slopc
CC ?= cc
CFLAGS ?= -O2
FILE ?= examples/hello.slop

# Match bootstrap.sources.compiler_source(), including original line endings.
FRONT := compiler/tokenizer.slop compiler/parser.slop
SOURCES := $(FRONT) $(sort $(filter-out $(FRONT),$(wildcard compiler/*.slop)))
BRIDGE := bootstrap/bridge/v1
# Read C from stdin so that stage-specific filenames cannot affect the binary.
NATIVE = $(CC) -std=c11 $(CPPFLAGS) $(CFLAGS) -Ibootstrap $(LDFLAGS) -x c - -o

.PHONY: all bootstrap selfhost check test test-repairs benchmark run clean ready build/compiler.slop
.NOTPARALLEL:
.DELETE_ON_ERROR:

# Rebuild natively if a compiler is already available. The recursive build
# runs only after ready finishes, even when make was launched with -j.
all: ready
	$(MAKE) --no-print-directory selfhost

# Python reads the pinned bridge. Only Slop reads the current compiler sources.
bootstrap: build/compiler.slop
	$(PYTHON) -m bootstrap.compiler > build/seed.c
	$(NATIVE) build/seed < build/seed.c
	build/seed --compiler < $< > build/stage1.c
	rm -f build/slopc.tmp
	$(NATIVE) build/slopc.tmp < build/stage1.c
	mv build/slopc.tmp build/slopc

build:
	mkdir -p build

# Always read the current sources, even if an old aggregate has a newer timestamp.
build/compiler.slop: $(SOURCES) | build
	cat $(SOURCES) > $@

# Probe a fixed input before touching the live source. Only the pre-union
# compiler's specific rejection of the second type triggers the bridge.
# A previous emitter may produce different C, so compare two live generations.
selfhost: build/compiler.slop
	@command -v "$(SLOPC)" >/dev/null || { echo 'Run make bootstrap or set SLOPC to a native compiler.' >&2; exit 1; }
	@set -eu; compiler="$(SLOPC)"; \
	if printf '%s\n' 'type Token = Eof(usize)' 'type Probe = Ready' \
	    'fn next_token(src:Bytes,i:usize)->Token = Eof(i)' \
	    'fn parse(mut p:Parser)->Unit = ()' 'fn compile(mut c:Compiler)->Unit = ()' \
	    | "$$compiler" --compiler > /dev/null 2> build/probe.err; then :; \
	else \
	    status=$$?; \
	    if [ "$$status" -ne 1 ] || [ "$$(cat build/probe.err)" != 'compile 24 42 unsupported declaration' ]; then \
	        cat build/probe.err >&2; exit "$$status"; \
	    fi; \
	    echo 'Upgrading through the Slop v1 bridge.'; \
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
	@if [ "$(SLOPC)" = build/slopc ] && [ ! -x build/slopc ]; then $(MAKE) --no-print-directory bootstrap; fi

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
	@echo 'All four example programs passed.'

test: check
	$(PYTHON) -m unittest discover -s bootstrap
	$(PYTHON) -m unittest discover -s lab
	$(PYTHON) -m unittest benchmarks.test_baseline benchmarks.verified_python.test_verify tools.test_focus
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
