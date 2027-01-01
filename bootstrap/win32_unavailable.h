#ifndef SLOP_WIN32_UNAVAILABLE_H
#define SLOP_WIN32_UNAVAILABLE_H

// Slop emits all functions in an imported module, including services that
// the caller never uses. Keep their signatures and report failure at the
// operation that would first acquire a resource.
#include <errno.h>

// Plain bytes pass through unpack. Never return a compressed stream as if
// it had been decoded.
static inline Bytes sl_unpack(Bytes src) {
    const uint8_t *p = src.data;
    if (src.len >= 2 && p[0] == 0x1f && p[1] == 0x8b) slop_fail_check("gzip decoder unavailable");
    if (src.len >= 4 && (!memcmp(p, "\x28\xb5\x2f\xfd", 4) ||
        ((p[0] & 0xf0) == 0x50 && !memcmp(p + 1, "\x2a\x4d\x18", 3))))
        slop_fail_check("zstd decoder unavailable");
    return src;
}

typedef struct SlFileSink *FileSink;

static inline FileSink sl_0N_file_stage(Bytes path) {
    (void)path;
    return NULL;
}

static inline size_t sl_0N_file_stage_error(FileSink sink) {
    (void)sink;
    return ENOTSUP;
}

static inline size_t sl_0N_file_stage_write(FileSink sink, Bytes data) {
    (void)sink; (void)data;
    return ENOTSUP;
}

static inline size_t sl_0N_file_stage_finish(FileSink sink, bool commit) {
    (void)sink; (void)commit;
    return 2u * ENOTSUP; // The publication bit stays clear.
}

// capture encodes LaunchError in its result. Batch and pool operations
// report an admission failure directly as an errno.
enum { SLOP_LAUNCH = 512, SLOP_JOB_LIMIT = 32 };

static inline size_t sl_0N_proc_capture_for(Strings args, size_t count, Bytes input,
                                          Buffer output, Buffer errors, size_t timeout) {
    (void)args; (void)count; (void)input; (void)timeout;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    return SLOP_LAUNCH + ENOTSUP;
}

static inline size_t sl_0N_proc_capture(Strings args, size_t count, Bytes input,
                                      Buffer output, Buffer errors) {
    return sl_0N_proc_capture_for(args, count, input, output, errors, 0);
}

static inline size_t sl_0N_proc_capture_in(Bytes dir, Strings args, size_t count, Bytes input,
                                         Buffer output, Buffer errors, size_t timeout) {
    (void)dir;
    return sl_0N_proc_capture_for(args, count, input, output, errors, timeout);
}

static inline size_t sl_0N_proc_batch(Strings args, Words ends, Strings feeds, size_t timeout,
                                    Words results, Strings output, Strings errors) {
    (void)args; (void)ends; (void)feeds; (void)timeout;
    (void)results; (void)output; (void)errors;
    return ENOTSUP;
}

static inline size_t sl_0N_proc_batch_in(Strings args, Words ends, Strings feeds,
                                       Words selected, Strings dirs, size_t timeout,
                                       Words results, Strings output, Strings errors) {
    (void)selected; (void)dirs;
    return sl_0N_proc_batch(args, ends, feeds, timeout, results, output, errors);
}

static inline size_t sl_0N_proc_pool_open(Words key, size_t limit) {
    (void)key; (void)limit;
    return ENOTSUP;
}

static inline size_t sl_0N_proc_pool_submit(Words key, size_t id, Strings args, size_t count,
                                          Bytes input, size_t timeout) {
    (void)key; (void)id; (void)args; (void)count; (void)input; (void)timeout;
    return ENOTSUP;
}

static inline size_t sl_0N_proc_pool_wait(Words key, size_t request, bool block, Words result,
                                        Buffer output, Buffer errors) {
    (void)key; (void)request; (void)block; (void)result; (void)output; (void)errors;
    return ENOTSUP;
}

static inline size_t sl_0N_proc_pool_cancel(Words key, size_t id) {
    (void)key; (void)id;
    return ENOTSUP;
}

static inline size_t sl_0N_proc_pool_close(Words key) {
    (void)key;
    return ENOTSUP;
}

// An empty job needs no isolation. Any nonempty request fails before
// invoking a visitor, appending a reply or confirming an input byte.
typedef Bytes (*SlopCopyVisit)(const void *, size_t);

static inline bool slop_run_copies(size_t count, Buffer out, Words ends,
                                   const void *context, SlopCopyVisit visit) {
    (void)out; (void)ends; (void)context; (void)visit;
    return count == 0;
}

#define SLOP_TRY_CHUNKS(T) \
    static inline T slop_try_sum_chunks(Bytes data, uint8_t delim, size_t jobs, \
                                        const void *context, SlopChunkVisit visit) { \
        (void)delim; (void)jobs; (void)context; (void)visit; \
        if (!data.len) return (T){.tag=1, .data.p_Ok=0}; \
        return (T){.tag=2, .data.p_Err=0}; \
    }

typedef struct { uint32_t tag; size_t value; } SlopCrewRow;

static inline size_t sl_0N_crew_start(size_t workers, size_t rows, bool filter) {
    (void)workers; (void)rows; (void)filter;
    return ENOTSUP;
}

// Only a successful start could produce a team, a ticket or a child.
static _Noreturn void slop_no_crew(void) {
    slop_fail_check("worker processes unavailable on Windows");
}

static inline SlopVec sl_0N_crew_owner(void) { slop_no_crew(); }
static inline SlopVec sl_0N_crew_reserve(size_t key) { (void)key; slop_no_crew(); }
static inline size_t sl_0N_crew_capacity(size_t key) { (void)key; slop_no_crew(); }
static inline size_t sl_0N_crew_available(size_t key) { (void)key; slop_no_crew(); }
static inline size_t sl_0N_crew_pending(size_t key) { (void)key; slop_no_crew(); }
static inline size_t sl_0N_crew_storage(size_t key) { (void)key; slop_no_crew(); }
static inline size_t sl_0N_crew_field(size_t i) { (void)i; slop_no_crew(); }
static inline void sl_0N_crew_stop(size_t key) { (void)key; slop_no_crew(); }
static inline Bytes sl_0N_crew_receive(void) { slop_no_crew(); }
static inline size_t sl_0N_crew_number(void) { slop_no_crew(); }
static inline Bytes sl_0N_crew_rows(size_t key) { (void)key; slop_no_crew(); }
static inline bool sl_0N_crew_hit(size_t i) { (void)i; slop_no_crew(); }
static inline size_t sl_0N_crew_count(Bytes b) { (void)b; slop_no_crew(); }
static inline uint32_t sl_0N_crew_tag(Bytes b, size_t i) { (void)b; (void)i; slop_no_crew(); }
static inline size_t sl_0N_crew_value(Bytes b, size_t i) { (void)b; (void)i; slop_no_crew(); }
static inline size_t sl_0N_crew_room(size_t i, size_t stamp) { (void)i; (void)stamp; slop_no_crew(); }
static inline size_t sl_0N_crew_send(size_t i, size_t stamp) { (void)i; (void)stamp; slop_no_crew(); }
static inline size_t sl_0N_crew_wait(size_t key, size_t ms) { (void)key; (void)ms; slop_no_crew(); }
static inline bool sl_0N_crew_cancel(size_t key, size_t id) { (void)key; (void)id; slop_no_crew(); }
static inline void sl_0N_crew_reply(bool ok, size_t n) { (void)ok; (void)n; slop_no_crew(); }
static inline void sl_0N_crew_mark(size_t i, bool keep) { (void)i; (void)keep; slop_no_crew(); }
static inline bool sl_0N_crew_push(size_t i, size_t stamp, uint32_t tag, size_t value) {
    (void)i; (void)stamp; (void)tag; (void)value;
    slop_no_crew();
}

#endif
