// Host services for a compiler whose tables and driver are written in Slop.
// The parser and compiler have different permissions on one request.
#include <float.h>
#include <setjmp.h>
#include "compiler_image.h"
typedef ty_CompilerState Compiler;
typedef ty_CompilerState Parser;
typedef struct { size_t start, count; } Mark;

#ifdef SLOP_DISK_CACHE
static Bytes slop_cache_digest(Bytes);
#endif

static Compiler current_unit, checked_base;
static jmp_buf failed_request;
static inline const Compiler *sl_baseline(void) { return &checked_base; }
static inline Bytes sl_token_tag(Token token) {
    return (Bytes){(const uint8_t *)token.kind, strlen(token.kind)};
}
static inline size_t sl_token_end(Token token) { return token.end; }
static inline Mark sl_make_mark(size_t start, size_t count) { return (Mark){start, count}; }
static inline size_t sl_mark_start(Mark mark) { return mark.start; }
static inline size_t sl_mark_count(Mark mark) { return mark.count; }
static inline size_t sl_word_limit(void) { return PTRDIFF_MAX / sizeof(size_t); }
static inline size_t sl_utf8_bad_end(Bytes s) {
    size_t end;
    utf8_error_range(s, &end);
    return end;
}

static inline void sl_ensure(bool test, Bytes message) {
    if (test) return;
    fputs("bootstrap failure: ", stderr);
    sl_err_line(message);
    exit(2);
}

static _Noreturn void sl_reject(void) {
    if (current_unit.f_config.f_session) longjmp(failed_request, 1);
    exit(1);
}
static _Noreturn void sl_stop_usage(void) { exit(2); }

// These operations borrow the request only for the duration of a call.
static void sl_parse_input(Compiler *);
static void sl_scan_into_tree(Parser *, Bytes, size_t, size_t, size_t);
static void sl_token_failure(Parser *, Bytes, size_t, size_t, Bytes);
// Keep generated locals in a separate frame from the setjmp checkpoint.
#if defined(__GNUC__) || defined(__clang__)
static void sl_run_request(Compiler *) __attribute__((noinline));
#endif

static inline Bytes sl_input_bytes(void) {
    Bytes data = read_stdin(SIZE_MAX);
    return slop_keep_input((uint8_t *)data.data, data.len, false);
}
#ifdef _WIN32
static inline bool sl_is_directory(Bytes path) {
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE pin;
    if (slop_win_pin(path, false, &pin, &info)) return false;
    CloseHandle(pin);
    return (info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != 0;
}

// The compiler already resolved the name against its allowed root. Check
// the canonical spelling on the readable handle and never reopen by name.
static inline ty_SourceRead sl_checked_read(Bytes path, bool overlay) {
    ty_SourceRead result = {.f_data = SL_BYTES("")};
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE pin;
    int error = slop_win_pin(path, true, &pin, &info);
    if (error) {
        result.f_fault = error == ENOENT ? 1 : error == EISDIR || error == ELOOP ? 2 : 3;
        return result;
    }
    if (!equal(slop_win_final_path(pin), path)) result.f_fault = 4;
    else if (!overlay) {
        FileMapping read = slop_win_snapshot(pin, &info);
        if (read.error) result.f_fault = 5;
        else result.f_data = read.data;
    }
    if (!CloseHandle(pin) && !result.f_fault) result.f_fault = 5;
    return result;
}
#else
static inline bool sl_is_directory(Bytes path) {
    char *name = slop_path_name(path);
    struct stat info;
    bool ok = name && !stat(name, &info) && S_ISDIR(info.st_mode);
    free(name);
    return ok;
}

// Read only the regular file we resolved. A substitution between stat
// and open must neither block on a pipe nor change the file we consume.
static inline ty_SourceRead sl_checked_read(Bytes path, bool overlay) {
    ty_SourceRead result = {.f_data = SL_BYTES(""), .f_fault = 1};
    struct stat wanted, actual;
    char *name = slop_path_name(path);
    int fd = -1;
    if (!name || stat(name, &wanted)) goto done;
    result.f_fault = 2;
    if (!S_ISREG(wanted.st_mode)) goto done;
    result.f_fault = 3;
    fd = open(name, O_RDONLY | O_NONBLOCK | O_NOCTTY);
    if (fd < 0) goto done;
    char *resolved = realpath(name, NULL);
    bool same = resolved && !strcmp(resolved, name) && !fstat(fd, &actual) &&
                actual.st_dev == wanted.st_dev && actual.st_ino == wanted.st_ino;
    free(resolved);
    result.f_fault = 4;
    if (!same) goto done;
    result.f_fault = 0;
    if (overlay) goto done;
    size_t len = 0, cap = 0;
    uint8_t *data = NULL;
    for (;;) {
        if (len == cap) data = slop_grow_array(data, &cap, add(len, 4096), 1);
        ssize_t n = read(fd, data + len, cap - len);
        if (n > 0) len += (size_t)n;
        else if (!n) break;
        else if (errno != EINTR) {
            free(data);
            result.f_fault = 5;
            goto done;
        }
    }
    result.f_data = slop_keep_input(data, len, false);
done:
    if (fd >= 0) close(fd);
    free(name);
    return result;
}
#endif

// Parse in the startup C locale. A hexadecimal literal preserves binary64.
static inline Bytes sl_hex_real(Bytes src) {
    _Static_assert(FLT_RADIX == 2 && DBL_MANT_DIG == 53 && DBL_MAX_EXP == 1024 &&
                   DBL_MIN_EXP == -1021, "Slop requires binary64 doubles");
    char *decimal = (char *)slop_alloc_bytes(add(src.len, 1));
    memcpy(decimal, src.data, src.len);
    decimal[src.len] = 0;
    char *end = NULL;
    double value = strtod(decimal, &end);
    if (end == decimal || end != decimal + src.len || !isfinite(value)) return SL_BYTES("");
    char hex[64];
    int n = snprintf(hex, sizeof hex, "((double)%.13a)", value);
    require(n > 0 && (size_t)n < sizeof hex, "cannot format floating literal");
    return slop_copy_bytes((const uint8_t *)hex, (size_t)n);
}

static inline size_t sl_read_octet(void) {
    int ch = fgetc(stdin);
    require(ch != EOF || !ferror(stdin), "session input error");
    return ch == EOF ? 256 : (size_t)ch;
}

// Compiler-private write. Slop checks field types and exclusive access.
#define SL_STATE_SLOT(T, v, i) (((T *)(v).data)[slop_vec_index((v).len, (i))])
