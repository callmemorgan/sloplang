#ifndef SLOP_DURABLE_H
#define SLOP_DURABLE_H

// Replace a small record in an existing, trusted local directory. Anchor
// creation, publication, cleanup and the final sync to one directory fd.
#if defined(__linux__)
#include <sys/random.h>

static inline int slop_sync_record(int fd) {
    while (fsync(fd) < 0) {
        if (errno != EINTR) return errno;
    }
    return 0;
}

static inline int slop_record_temp(int dir, const char *leaf, const char *prefix, char tmp[32]) {
    for (int i = 0; i < 16; ++i) {
        uint64_t nonce;
        ssize_t n;
        do { n = getrandom(&nonce, sizeof nonce, 0); } while (n < 0 && errno == EINTR);
        if (n < 0) return -1;
        if (n != sizeof nonce) { errno = EIO; return -1; }
        snprintf(tmp, 32, "%s%016llx.tmp", prefix, (unsigned long long)nonce);
        if (!strcmp(tmp, leaf)) continue;
        int fd = openat(dir, tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
        if (fd >= 0 || errno != EEXIST) return fd;
    }
    errno = EEXIST;
    return -1;
}

static inline int slop_replace_record(int dir, const char *leaf, Bytes data, bool *published) {
    struct stat st;
    if (fstatat(dir, leaf, &st, AT_SYMLINK_NOFOLLOW) == 0) {
        if (S_ISLNK(st.st_mode)) return ELOOP;
        if (S_ISDIR(st.st_mode)) return EISDIR;
        if (!S_ISREG(st.st_mode)) return EINVAL;
    } else if (errno != ENOENT) return errno;

    char tmp[32];
    int fd = slop_record_temp(dir, leaf, ".slop-", tmp);
    if (fd < 0) return errno;
    int error = 0;
    for (size_t pos = 0; pos < data.len;) {
        ssize_t n = write(fd, data.data + pos, data.len - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) { error = n < 0 ? errno : EIO; break; }
        pos += (size_t)n;
    }
    if (!error) error = slop_sync_record(fd);
    if (close(fd) < 0 && !error) error = errno;
    if (!error) {
        if (renameat(dir, tmp, dir, leaf) == 0) {
            *published = true;
            return slop_sync_record(dir);
        }
        error = errno;
        // An I/O error at the rename boundary can leave the outcome unknown.
        if (error == EIO) *published = true;
    }
    while (unlinkat(dir, tmp, 0) < 0 && errno == EINTR) {}
    return error;
}
#endif

// Zero means success. On error, bit 0 means publication is possible and
// the remaining bits carry errno. Never retry a possibly published write.
static inline size_t sl_0N_file_replace_sync(Bytes path, Bytes data) {
#if defined(__linux__)
    if (!path.len) return 2u * EINVAL;
    char *name = slop_path_name(path);
    if (!name) return 2u * (size_t)errno;
    char *slash = strrchr(name, '/');
    const char *leaf = slash ? slash + 1 : name;
    const char *parent = !slash ? "." : slash == name ? "/" : name;
    if (slash) *slash = 0;
    bool published = false;
    int error = EINVAL;
    if (*leaf && strcmp(leaf, ".") && strcmp(leaf, "..")) {
        int dir = open(parent, O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (dir < 0) error = errno;
        else {
            error = slop_replace_record(dir, leaf, data, &published);
            if (close(dir) < 0 && !error) error = errno;
        }
    }
    free(name);
    return error ? 2u * (size_t)error + published : 0;
#else
    (void)path;
    (void)data;
    return 2u * ENOTSUP;
#endif
}
#endif
