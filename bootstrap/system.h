#ifndef SLOP_SYSTEM_H
#define SLOP_SYSTEM_H

// Program services. Immutable byte results retain their backing storage
// until the current scratch scope closes, or through main outside scratch.
#include <limits.h>
#include <stddef.h>
#include <time.h>
#ifdef _WIN32
#include "win32.h"
#endif

#include "collections.h"
#include "real.h"
#include "byte_vec.h"
#include "vector.h"
#include "byte_search.h"
#include "marks.h"
#if defined(__wasi__) || defined(SLOP_WASM_TARGET)
#include "wasm.h"
#else
#include <errno.h>
#include <fcntl.h>
#ifndef _WIN32
#include <poll.h>
#include <sys/mman.h>
#endif
#include <sys/stat.h>
#include <unistd.h>
#ifndef _WIN32
#include "descriptors.h"
#include "unpack.h"
#include "path_tree.h"
#endif
#include "chunks.h"
#endif

// Only std.history can request a stamp. The compiler excludes this service
// from worker threads. Zero signals exhaustion without recycling a version.
static inline size_t sl_0N_history_stamp(void) {
    static size_t last;
    return last == SIZE_MAX ? 0 : ++last;
}

static int slop_argc;
static char **slop_argv;
static struct timespec slop_start;

static inline void slop_init_args(int argc, char **argv) {
    slop_argc = argc ? argc - 1 : 0;
    slop_argv = argc ? argv + 1 : argv;
#if !defined(SLOP_WASM_TARGET) || defined(SLOP_USE_CLOCK)
    (void)clock_gettime(CLOCK_MONOTONIC, &slop_start);
#endif
    static char output[65536];
    (void)setvbuf(stdout, output, _IOFBF, sizeof output);
}

static inline void slop_process_init(int argc, char **argv) {
#ifdef _WIN32
    slop_win32_init(&argc, &argv, true);
#endif
    slop_init_args(argc, argv);
}

static inline void slop_program_init(int argc, char **argv) {
    slop_failure_prefix = "Slop runtime error: ";
#ifdef _WIN32
    slop_win32_init(&argc, &argv, false);
#endif
    slop_init_args(argc, argv);
}

static inline size_t sl_argc(void) { return (size_t)slop_argc; }

static inline Bytes sl_arg(size_t i) {
    require(i < sl_argc(), "argument index out of range");
    return (Bytes){(const uint8_t *)slop_argv[i], strlen(slop_argv[i])};
}

#ifndef SLOP_WASM_TARGET
static inline bool sl_stdin_is_pipe(void) {
    slop_parent_only();
#ifdef _WIN32
    DWORD kind = GetFileType(GetStdHandle(STD_INPUT_HANDLE));
    return kind == FILE_TYPE_PIPE || kind == FILE_TYPE_DISK;
#else
    struct stat st;
    return fstat(STDIN_FILENO, &st) == 0 &&
           (S_ISREG(st.st_mode) || S_ISFIFO(st.st_mode) || S_ISSOCK(st.st_mode));
#endif
}

static inline bool sl_stdout_is_tty(void) { return isatty(STDOUT_FILENO) != 0; }

// stdin_chunk promises a filled chunk or EOF. The fallible cursor and
// read_into interfaces keep reporting EAGAIN to the caller instead.
static inline ssize_t slop_read_stdin_wait(void *data, size_t size) {
    slop_parent_only();
    for (;;) {
        ssize_t count = read(STDIN_FILENO, data, size);
        if (count >= 0) return count;
        if (errno == EINTR) continue;
#ifdef _WIN32
        return -1;
#else
        if (errno != EAGAIN
#if defined(EWOULDBLOCK) && EWOULDBLOCK != EAGAIN
            && errno != EWOULDBLOCK
#endif
        ) return -1;
        struct pollfd input = {STDIN_FILENO, POLLIN, 0};
        int ready;
        do { ready = poll(&input, 1, -1); }
        while (ready < 0 && errno == EINTR);
        if (ready < 0) return -1;
#endif
    }
}

#ifndef _WIN32
// The environment is separate from argv. Return a snapshot, since later
// calls to getenv may invalidate the system's borrowed pointer.
static inline Bytes sl_env_value(Bytes name) {
    if (!name.len || sl_contains(name, 0) || sl_contains(name, '='))
        return (Bytes){(const uint8_t *)"", 0};
    char *key = malloc(add(name.len, 1));
    require(key != NULL, "out of memory");
    memcpy(key, name.data, name.len);
    key[name.len] = 0;
    const char *value = getenv(key);
    free(key);
    if (!value) return (Bytes){(const uint8_t *)"", 0};
    return slop_copy_bytes((const uint8_t *)value, strlen(value));
}
#endif
#endif

static inline void sl_flush_stdout(void) {
    slop_check_write(fflush(stdout) == 0 && !ferror(stdout), "output error");
}

static inline void sl_err_bytes(Bytes text) {
    slop_parent_only();
    slop_check_write(fwrite(text.data, 1, text.len, stderr) == text.len, "error output failed");
}

static inline void sl_err_line(Bytes text) {
    sl_err_bytes(text);
    slop_check_write(fputc('\n', stderr) != EOF, "error output failed");
}

// A terminal can supply more data after Ctrl-D. Once any Slop reader sees
// EOF, another reader of the same standard input must not wait for it again.
static bool slop_stdin_eof;
static inline bool slop_stdin_finished(void) {
    slop_parent_only();
    return slop_stdin_eof || feof(stdin);
}

// Native bounded reads share the descriptor with input_chunk and read_into.
// They cannot read ahead. Leave stdio buffered for readers consuming through
// EOF, since some C libraries implement unbuffered fread one byte at a time.
static inline Bytes sl_stdin_chunk(size_t requested) {
    require(requested != 0, "expected a positive chunk size");
    if (slop_stdin_finished()) return (Bytes){(const uint8_t *)"", 0};
    size_t cap = requested < 65536 ? requested : 65536;
    uint8_t *data = slop_alloc_bytes(cap);
    size_t n = 0;
    while (n < cap) {
#ifdef SLOP_WASM_TARGET
        size_t count = fread(data + n, 1, cap - n, stdin);
        require(!ferror(stdin), "input error");
        require(count || feof(stdin), "input stalled");
#else
        ssize_t count = slop_read_stdin_wait(data + n, cap - n);
        require(count >= 0, "input error");
#endif
        if (!count) { slop_stdin_eof = true; break; }
        n += (size_t)count;
    }
    return (Bytes){data, n};
}

#ifdef SLOP_RVV
SLOP_RVV size_t slop_rvv_count_byte(Bytes s, uint8_t key) {
    size_t total = 0;
    for (size_t n, offset = 0; offset < s.len; offset += n) {
        n = __riscv_vsetvl_e8m4(s.len - offset);
        vuint8m4_t x = __riscv_vle8_v_u8m4(s.data + offset, n);
        total += __riscv_vcpop_m_b2(__riscv_vmseq_vx_u8m4_b2(x, key, n), n);
    }
    return total;
}
#endif

static inline size_t sl_count_byte(Bytes s, uint8_t key) {
    size_t offset = 0, total = 0;
#if defined(__AVX2__) && (defined(__GNUC__) || defined(__clang__))
    __m256i wanted = _mm256_set1_epi8((char)key);
    while (s.len - offset >= 32) {
        __m256i matches = _mm256_cmpeq_epi8(slop_load32(s.data + offset), wanted);
        total += (size_t)__builtin_popcount((unsigned)_mm256_movemask_epi8(matches));
        offset += 32;
    }
#elif defined(SLOP_RVV)
    if (slop_has_rvv()) return slop_rvv_count_byte(s, key);
#endif
    for (; offset < s.len; ++offset) total += (s.data[offset] == key);
    return total;
}

#if !defined(SLOP_WASM_TARGET) && !defined(_WIN32)
static inline Bytes sl_working_dir(void) {
    char *cwd = getcwd(NULL, 0);
    require(cwd != NULL, "cannot determine working directory");
    Bytes path = slop_copy_bytes((const uint8_t *)cwd, strlen(cwd));
    free(cwd);
    return path;
}
#endif

static inline size_t sl_monotonic_ms(void) {
    struct timespec now;
    require(clock_gettime(CLOCK_MONOTONIC, &now) == 0, "monotonic clock unavailable");
    uintmax_t seconds = (uintmax_t)(now.tv_sec - slop_start.tv_sec);
    long nanos = now.tv_nsec - slop_start.tv_nsec;
    if (nanos < 0) { --seconds; nanos += 1000000000L; }
    require(seconds <= SIZE_MAX / 1000, "elapsed time out of range");
    return add((size_t)seconds * 1000, (size_t)nanos / 1000000);
}

static inline Bytes sl_error_text(size_t code) {
    require(code <= INT_MAX, "unknown error number");
#ifdef _WIN32
    if (code == ENOTSUP) {
        static const uint8_t message[] = "operation not supported on Windows";
        return (Bytes){message, sizeof message - 1};
    }
#endif
    const char *text = strerror((int)code);
    require(text != NULL, "missing error description");
    return slop_copy_bytes((const uint8_t *)text, strlen(text));
}

#ifndef SLOP_WASM_TARGET
#ifndef _WIN32
static void slop_release_input(uint8_t *data, size_t mapping) {
    if (mapping) munmap(data, mapping);
    else free(data);
}
#endif

static inline Bytes slop_keep_input(uint8_t *data, size_t len, bool mapped) {
    size_t mapping = mapped ? len : 0;
    SlopExternalBytes *item = malloc(sizeof *item);
    if (!item) slop_release_input(data, mapping);
    require(item != NULL, "out of memory");
    *item = (SlopExternalBytes){slop_current_arena->external, data, mapping, slop_release_input};
    slop_current_arena->external = item;
    return (Bytes){data, len};
}

#ifdef _WIN32
#include "win32_io.h"
#include "unpack.h"
#include "path_tree.h"
#else
static inline int slop_open_read(Bytes name, int flags) {
    require(!memchr(name.data, 0, name.len), "NUL in path");
    char *path = malloc(add(name.len, 1));
    require(path != NULL, "out of memory");
    memcpy(path, name.data, name.len);
    path[name.len] = 0;
    // A pipe or device is shared with other programs, and opening one can wait.
    struct stat st;
    if (slop_in_copy && !stat(path, &st) && !S_ISREG(st.st_mode) && !S_ISDIR(st.st_mode))
        slop_parent_only();
    int fd;
    do { fd = open(path, O_RDONLY | O_CLOEXEC | O_NOCTTY | flags); }
    while (fd < 0 && errno == EINTR);
    // Reading from a closed stdin must fail, not return the text of this file.
    if (fd >= 0) fd = slop_above_stdio(fd);
    int saved = errno;
    free(path);
    errno = saved;
    return fd;
}
#endif

// Stage the entire input before replacing the buffer. Even a failed close
// leaves the caller's bytes, aliases and immutable snapshots intact.
static inline size_t sl_read_into(Buffer target, Bytes name) {
    if (memchr(name.data, 0, name.len)) return EINVAL;
    bool from_stdin = name.len == 1 && name.data[0] == '-';
    if (from_stdin) slop_parent_only();
    int fd = from_stdin ? STDIN_FILENO : slop_open_read(name, 0);
    if (fd < 0) return (size_t)errno;

    struct SlBuffer pending = {.next = target->next};
    int error = 0;
    // Refuse a file that does not fit in memory before reading any of it.
    struct stat st;
    bool regular = !from_stdin && !fstat(fd, &st) && S_ISREG(st.st_mode);
    if (regular && st.st_size) {
        if ((uintmax_t)st.st_size <= PTRDIFF_MAX) pending.data = malloc((size_t)st.st_size);
        if (pending.data) pending.cap = (size_t)st.st_size;
        else error = ENOMEM;
    }
    while (!error && (!from_stdin || !slop_stdin_finished())) {
        // Some generated files, such as /proc/self/pagemap, are practically
        // endless. They report no size.
        if (regular && !st.st_size && pending.len >= 64 << 20) { error = EFBIG; break; }
        uint8_t chunk[8192];
        ssize_t n = read(fd, chunk, sizeof chunk);
        if (n > 0) {
            if ((size_t)n > PTRDIFF_MAX - pending.len) { error = EOVERFLOW; break; }
            sl_buf_append(&pending, (Bytes){chunk, (size_t)n});
        } else if (!n) {
            if (from_stdin) slop_stdin_eof = true;
            break;
        }
        else if (errno != EINTR) { error = errno; break; }
    }
    if (!from_stdin && close(fd) < 0 && !error) error = errno;
    if (error) {
        free(pending.data);
        return (size_t)error;
    }
    free(target->data);
    *target = pending;
    return 0;
}

// A bounded, best-effort probe for file signatures. Never wait on a FIFO
// or allocate in proportion to an untrusted limit for a short file.
static inline Bytes sl_read_prefix(Bytes name, size_t limit) {
    Bytes none = {(const uint8_t *)"", 0};
    if (memchr(name.data, 0, name.len)) return none;
#ifdef _WIN32
    int fd = slop_open_read(name, 0);
#else
    int fd = slop_open_read(name, O_NONBLOCK);
#endif
    if (fd < 0) return none;
    struct stat st;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode) || st.st_size <= 0 || !limit) {
        close(fd);
        return none;
    }
    if ((uintmax_t)st.st_size < limit) limit = (size_t)st.st_size;
    uint8_t *bytes = slop_alloc_bytes(limit);
    size_t len = 0;
    while (len < limit) {
        size_t want = limit - len;
        ssize_t n = read(fd, bytes + len, want > INT_MAX ? INT_MAX : want);
        if (n > 0) len += (size_t)n;
        else if (!n) break;
        else if (errno != EINTR) { len = 0; break; }
    }
    close(fd);
    return (Bytes){bytes, len};
}

static inline Bytes slop_read_file(Bytes name, bool map) {
    slop_init_collections();
    if (name.len == 1 && name.data[0] == '-') {
        if (slop_stdin_finished()) return (Bytes){(const uint8_t *)"", 0};
        Bytes input = read_stdin(PTRDIFF_MAX);
        slop_stdin_eof = true;
        return slop_keep_input((uint8_t *)input.data, input.len, false);
    }
    int fd = slop_open_read(name, 0);
    if (fd < 0) {
        int saved = errno;
        sl_err_bytes(name);
        fprintf(stderr, ": %s\n", strerror(saved));
        exit(2);
    }
    struct stat st;
    size_t cap = 4096, len = 0;
    if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 0) {
        require((uintmax_t)st.st_size < PTRDIFF_MAX, "input too large");
#ifdef _WIN32
        (void)map; // A view can always use the shared buffered read path.
#else
        if (map) {
            size_t size = (size_t)st.st_size;
            void *p = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
            if (p != MAP_FAILED) {
                close(fd);
                return slop_keep_input(p, size, true);
            }
        }
#endif
        cap = (size_t)st.st_size + 1;
    }
    uint8_t *bytes = malloc(cap);
    require(bytes != NULL, "out of memory");
    for (;;) {
        if (len == cap) {
            require(cap <= PTRDIFF_MAX / 2, "input too large");
            cap *= 2;
            uint8_t *next = realloc(bytes, cap);
            if (!next) free(bytes);
            require(next != NULL, "out of memory");
            bytes = next;
        }
        size_t want = cap - len;
        ssize_t n = read(fd, bytes + len, want > INT_MAX ? INT_MAX : want);
        if (n > 0) len += (size_t)n;
        else if (!n) break;
        else if (errno != EINTR) {
            int saved = errno;
            close(fd);
            free(bytes);
            sl_err_bytes(name);
            fprintf(stderr, ": %s\n", strerror(saved));
            exit(2);
        }
    }
    close(fd);
    return slop_keep_input(bytes, len, false);
}

static inline Bytes sl_read_file(Bytes path) { return slop_read_file(path, false); }
// Opt-in file view. Its backing file must remain unchanged for the command.
static inline Bytes sl_map_file(Bytes path) { return slop_read_file(path, true); }
#endif
#ifndef _WIN32
#include "file_info.h"
#endif
#include "stream.h"
#ifndef SLOP_WASM_TARGET
#include "durable.h"
#ifdef _WIN32
#include "win32_staging.h"
#include "win32_process.h"
#ifdef SLOP_SAVED_STATE
#error "Slop saved states require 64-bit Linux"
#endif
#include "win32_unavailable.h"
#else
#include "file_sink.h"
#include "process.h"
#include "workers.h"
#include "supervised_chunks.h"
#include "copies.h"
#ifdef SLOP_SAVED_STATE
#include "saved_state.h"
#endif
#endif
#include "directory.h"
#endif
#endif
