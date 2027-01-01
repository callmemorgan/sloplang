// Local, disposable compiler cache. This host layer only handles files,
// identity, corruption checks and atomic publication. Slop decides which
// functions are reusable. A private cache still requires a trusted owner.
#ifndef _WIN32
#include <dlfcn.h>
#endif
#include <sys/stat.h>
#if defined(__linux__) || defined(__APPLE__)
#include <dirent.h>
#include <sys/file.h>
#include <time.h>
#endif

#define SLOP_CACHE_LIMIT (64u * 1024 * 1024)
#define SLOP_CACHE_MAGIC "SlopC02\n"
#define SLOP_CACHE_HEADER 136u

typedef struct {
#ifdef _WIN32
    HANDLE dir;
#else
    int dir;
#endif
    char name[64];
    Bytes image, reason;
} SlopDisk;

// Use the system BLAKE2s implementation if available. The digest and
// file format are identical with only the checked-in Slop implementation.
static Bytes slop_cache_digest(Bytes data) {
#if !defined(SLOP_PORTABLE_CACHE) && !defined(_WIN32)
    struct ossl_lib_ctx_st;
    typedef int (*Digest)(struct ossl_lib_ctx_st *, const char *, const char *,
                          const void *, size_t, unsigned char *, size_t *);
    static Digest digest;
    static bool tried;
    if (!tried) {
        tried = true;
        void *lib = dlopen("libcrypto.so.3", RTLD_LOCAL | RTLD_NOW);
        if (lib) {
            void *symbol = dlsym(lib, "EVP_Q_digest");
            _Static_assert(sizeof digest == sizeof symbol, "incompatible function pointer");
            memcpy(&digest, &symbol, sizeof digest);
        }
    }
    uint8_t bytes[32];
    size_t size = 0;
    if (digest && digest(NULL, "BLAKE2S-256", NULL, data.data, data.len, bytes, &size) && size == 32) {
        uint8_t *text = slop_alloc_bytes(64);
        const char hex[] = "0123456789abcdef";
        for (size_t i = 0; i < size; ++i) {
            text[2*i] = (uint8_t)hex[bytes[i] / 16];
            text[2*i+1] = (uint8_t)hex[bytes[i] % 16];
        }
        return (Bytes){text, 64};
    }
#endif
    return sl_focus_digest(data);
}

// Identify this compiler and the slot for this source. The hash only chooses
// the slot. Full paths, inputs, mode and declaration bytes are checked again
// by Slop before any reuse.
static bool slop_cache_slot(SlopDisk *disk, Compiler *unit) {
    FileMapping exe = sl_try_mapping(sl_compiler_image());
    if (exe.error || !exe.data.len) return false;
    disk->image = slop_cache_digest(exe.data);
    Bytes key = unit->f_config.f_compiler ? SL_BYTES("compiler") : sl_real_path(unit->f_config.f_file);
    if (!key.len) return false;
    snprintf(disk->name, sizeof disk->name, "slopc-%zx.cache", slop_key_hash(key));
    return true;
}

static void slop_cache_accept(SlopDisk *disk, Compiler *unit, const uint8_t *data, size_t len) {
    // Version 1 interleaved dependency bytes with the import graph.
    if (!memcmp(data, "SlopC01\n", 8)) {
        disk->reason = SL_BYTES("format_changed");
        return;
    }
    if (memcmp(data, SLOP_CACHE_MAGIC, 8)) return;
    if (memcmp(data+8, disk->image.data, 64)) {
        disk->reason = SL_BYTES("compiler_changed");
        return;
    }
    Bytes payload = {data + SLOP_CACHE_HEADER, len - SLOP_CACHE_HEADER};
    if (memcmp(data+72, slop_cache_digest(payload).data, 64)) return;
    disk->reason = SL_BYTES("loaded");
    unit->f_disk_prior = payload;
}

#ifdef _WIN32
#include "win32_cache.h"
#else
static bool slop_private(const struct stat *info) {
    return info->st_uid == geteuid() && !(info->st_mode & 0077);
}

static bool slop_cache_file(const struct stat *info) {
    // A concurrent rename can unlink our already-open, complete snapshot.
    // Reject additional hard links, but allow that descriptor to have none.
    return S_ISREG(info->st_mode) && info->st_nlink <= 1 && slop_private(info);
}

static void slop_cache_read(SlopDisk *disk, Compiler *unit) {
    disk->reason = SL_BYTES("unavailable");
    char *path = slop_path_name(unit->f_config.f_cache_dir);
    if (!path) return;
    size_t n = strlen(path);
    while (n > 1 && path[n-1] == '/') path[--n] = 0;
    if (mkdir(path, 0700) && errno != EEXIST) { free(path); return; }
    int dir = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    free(path);
    if (dir < 0) return;
    disk->dir = dir;
    struct stat st;
    if (fstat(dir, &st) || !slop_private(&st)) return;
    if (!slop_cache_slot(disk, unit)) return;
    int fd = openat(dir, disk->name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        if (errno == ENOENT) {
            unit->f_disk_enabled = true;
            disk->reason = SL_BYTES("empty");
        }
        return;
    }
    if (fstat(fd, &st) || !slop_cache_file(&st)) { close(fd); return; }
    unit->f_disk_enabled = true;
    disk->reason = SL_BYTES("corrupt");
    if (st.st_size <= SLOP_CACHE_HEADER || st.st_size > SLOP_CACHE_LIMIT) { close(fd); return; }
    // Read a bounded snapshot. A concurrent writer only renames complete files.
    size_t len = (size_t)st.st_size;
    uint8_t *data = slop_alloc_bytes(len);
    size_t pos = 0;
    while (pos < len) {
        ssize_t got = read(fd, data + pos, len - pos);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) break;
        pos += (size_t)got;
    }
    close(fd);
    if (pos == len) slop_cache_accept(disk, unit, data, len);
}
#endif

#if defined(__linux__) || defined(__APPLE__)
static bool slop_cache_put(int fd, Bytes data) {
    size_t pos = 0;
    while (pos < data.len) {
        ssize_t n = write(fd, data.data + pos, data.len - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        pos += (size_t)n;
    }
    return true;
}

// The old .slop- prefix is also used by durable record writers. Only the
// cache owns this namespace. A stopped writer can be older than the cutoff,
// so take its lock before deciding that the file has been abandoned.
#define SLOP_CACHE_TEMP ".slopc-"
static void slop_cache_sweep(int dir) {
    time_t now = time(NULL);
    if (now < 86400) return;
    int fd = openat(dir, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd < 0) return;
    DIR *files = fdopendir(fd);
    if (!files) { close(fd); return; }
    struct dirent *item;
    while ((item = readdir(files))) {
        const char *name = item->d_name;
        size_t prefix = sizeof SLOP_CACHE_TEMP - 1;
        if (strncmp(name, SLOP_CACHE_TEMP, prefix) ||
            strspn(name + prefix, "0123456789abcdef") != 16 ||
            strcmp(name + prefix + 16, ".tmp")) continue;
        struct stat st, locked;
        if (fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW) || !slop_cache_file(&st) ||
            st.st_mtime > now - 86400) continue;
        int candidate = openat(dir, name, O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC);
        if (candidate < 0) continue;
        if (!flock(candidate, LOCK_EX | LOCK_NB) && !fstat(candidate, &locked) &&
            locked.st_dev == st.st_dev && locked.st_ino == st.st_ino &&
            locked.st_mtime <= now - 86400 && slop_cache_file(&locked) && locked.st_nlink == 1)
            unlinkat(dir, name, 0);
        close(candidate);
    }
    closedir(files);
}

static bool slop_cache_publish(SlopDisk *disk, Bytes payload) {
    if (!payload.len || payload.len > SLOP_CACHE_LIMIT - SLOP_CACHE_HEADER) return false;
    int dir = disk->dir;
    Bytes sum = slop_cache_digest(payload);
    char tmp[32];
    slop_cache_sweep(dir);
    int fd = slop_record_temp(dir, disk->name, SLOP_CACHE_TEMP, tmp);
    if (fd < 0) return false;
    // Keep the lock across close and rename, including a delayed close error.
    int guard = fcntl(fd, F_DUPFD_CLOEXEC, 0);
    bool ok = guard >= 0 && !flock(guard, LOCK_EX | LOCK_NB);
    ok = ok && slop_cache_put(fd, SL_BYTES(SLOP_CACHE_MAGIC)) &&
         slop_cache_put(fd, disk->image) && slop_cache_put(fd, sum) &&
         slop_cache_put(fd, payload);
    if (close(fd)) ok = false;
    struct stat st;
    if (!fstatat(dir, disk->name, &st, AT_SYMLINK_NOFOLLOW)) {
        if (!slop_cache_file(&st)) ok = false;
    } else if (errno != ENOENT) ok = false;
    ok = ok && !renameat(dir, tmp, dir, disk->name);
    if (!ok) unlinkat(dir, tmp, 0);
    if (guard >= 0) close(guard);
    return ok;
}
#elif !defined(_WIN32)
static bool slop_cache_publish(SlopDisk *disk, Bytes payload) {
    (void)disk;
    (void)payload;
    return false;
}
#endif

static void slop_cache_close(SlopDisk *disk, Compiler *unit, bool accepted) {
    bool written = accepted && unit->f_disk_enabled && !unit->f_disk_hit &&
                   slop_cache_publish(disk, unit->f_disk_output);
#ifdef _WIN32
    if (disk->dir) CloseHandle(disk->dir);
#else
    if (disk->dir >= 0) close(disk->dir);
#endif
    if (accepted && unit->f_config.f_cache_stats) sl_disk_status(unit, disk->reason, written);
}
