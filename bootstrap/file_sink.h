#ifndef SLOP_FILE_SINK_H
#define SLOP_FILE_SINK_H

#include "staging.h"
#if defined(__linux__)
#include <sys/syscall.h>
#include "descriptors.h"
#endif

// All aliases share a single staging file and terminal result. Keep the
// cleanup record first: the arena calls release and frees this allocation.
typedef struct SlFileSink {
    SlopExternalBytes resource;
    int dir, fd, error;
    char *name;
    const char *leaf;
    char tmp[32];
    bool staged, finished, commit, may_exist;
} *FileSink;

static inline int slop_publish_new(int dir, const char *tmp, const char *leaf) {
#if defined(__linux__) && defined(SYS_renameat2) && defined(_GNU_SOURCE)
    // Linux RENAME_NOREPLACE. A normal rename could overwrite a file
    // created between the preliminary check and this operation.
    return (int)syscall(SYS_renameat2, dir, tmp, dir, leaf, 1u);
#elif defined(__APPLE__) && defined(RENAME_EXCL)
    return renameatx_np(dir, tmp, dir, leaf, RENAME_EXCL);
#else
    (void)dir;
    (void)tmp;
    (void)leaf;
    errno = ENOTSUP;
    return -1;
#endif
}

// Bit zero distinguishes a failure before publication from a failure
// where the destination may be visible. Keep the first I/O failure.
// Never retry a close or publish. A second identical finish is a query.
static inline size_t sl_0N_file_stage_finish(FileSink sink, bool commit) {
    slop_parent_only();
    if (sink->finished && sink->commit != commit)
        return 2u * (size_t)(commit ? ECANCELED : EALREADY);
    if (!sink->finished) {
        sink->finished = true;
        sink->commit = commit;
        if (sink->fd >= 0 && close(sink->fd) < 0 && !sink->error) sink->error = errno;
        sink->fd = -1;
        if (commit && !sink->error && sink->staged) {
            if (slop_publish_new(sink->dir, sink->tmp, sink->leaf) == 0) {
                sink->staged = false;
                sink->may_exist = true; // A subsequent directory close can still fail.
            } else {
                sink->error = errno;
                sink->may_exist = errno == EIO || errno == EINTR;
            }
        }
        if (sink->staged) {
            int rc;
            do { rc = unlinkat(sink->dir, sink->tmp, 0); } while (rc < 0 && errno == EINTR);
            if (rc < 0 && !sink->error) sink->error = errno;
            sink->staged = false;
        }
        if (sink->dir >= 0 && close(sink->dir) < 0 && !sink->error) sink->error = errno;
        sink->dir = -1;
        free(sink->name);
        sink->name = NULL;
        sink->leaf = NULL;
    }
    return sink->error ? 2u * (size_t)sink->error + sink->may_exist : 0;
}

static void slop_release_sink(uint8_t *storage, size_t size) {
    (void)size;
    FileSink sink = (FileSink)(void *)storage;
    if (!sink->finished) (void)sl_0N_file_stage_finish(sink, false);
}

static inline int slop_stage_open(FileSink sink, Bytes path) {
#if (defined(__linux__) && defined(SYS_renameat2) && defined(_GNU_SOURCE)) || \
    (defined(__APPLE__) && defined(RENAME_EXCL))
    if (!path.len) return EINVAL;
    sink->name = slop_path_name(path);
    if (!sink->name) return errno;
    char *slash = strrchr(sink->name, '/');
    const char *parent = !slash ? "." : slash == sink->name ? "/" : sink->name;
    sink->leaf = slash ? slash + 1 : sink->name;
    if (slash) *slash = 0;
    if (!*sink->leaf || !strcmp(sink->leaf, ".") || !strcmp(sink->leaf, "..")) return EINVAL;
    sink->dir = open(parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (sink->dir < 0) return errno;
    struct stat st;
    if (fstatat(sink->dir, sink->leaf, &st, AT_SYMLINK_NOFOLLOW) == 0) return EEXIST;
    if (errno != ENOENT) return errno;
    sink->fd = slop_record_temp(sink->dir, sink->leaf, ".slop-out-", sink->tmp);
    if (sink->fd < 0) return errno;
    sink->staged = true;
    sink->fd = slop_above_stdio(sink->fd);
    return sink->fd < 0 ? errno : 0;
#else
    (void)sink;
    (void)path;
    return ENOTSUP;
#endif
}

static inline FileSink sl_0N_file_stage(Bytes path) {
    slop_parent_only();
    slop_init_collections();
    FileSink sink = slop_zero_array(1, sizeof *sink);
    sink->dir = sink->fd = -1;
    sink->resource = (SlopExternalBytes){
        slop_current_arena->external, (uint8_t *)sink, 0, slop_release_sink
    };
    slop_current_arena->external = &sink->resource;
    sink->error = slop_stage_open(sink, path);
    if (sink->error) (void)sl_0N_file_stage_finish(sink, false);
    return sink;
}

static inline size_t sl_0N_file_stage_error(FileSink sink) { return (size_t)sink->error; }

static inline size_t sl_0N_file_stage_write(FileSink sink, Bytes data) {
    slop_parent_only();
    if (sink->finished) return EBADF;
    for (size_t at = 0; !sink->error && at < data.len;) {
        size_t n = data.len - at;
        if (n > 65536) n = 65536;
        ssize_t count = write(sink->fd, data.data + at, n);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) sink->error = count < 0 ? errno : EIO;
        else at += (size_t)count;
    }
    return (size_t)sink->error;
}

#endif
