// Local, disposable compiler cache. This host layer only handles files,
// identity, corruption checks and atomic publication. Slop decides which
// functions are reusable. A private cache still requires a trusted owner.
#include <dlfcn.h>
#include <sys/stat.h>

#define SLOP_CACHE_LIMIT (64u * 1024 * 1024)
#define SLOP_CACHE_MAGIC "SlopC02\n"
#define SLOP_CACHE_HEADER 136u

typedef struct {
    int dir;
    char name[64];
    Bytes image, reason;
} SlopDisk;

// Use the system BLAKE2s implementation if available. The digest and
// file format are identical with only the checked-in Slop implementation.
static Bytes slop_cache_digest(Bytes data) {
#ifndef SLOP_PORTABLE_CACHE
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
    FileMapping exe = sl_try_mapping(SL_BYTES("/proc/self/exe"));
    if (exe.error || !exe.data.len) return;
    disk->image = slop_cache_digest(exe.data);
    // This hash only chooses the slot. Full paths, inputs, mode and
    // declaration bytes are checked again by Slop before any reuse.
    Bytes key = unit->f_config.f_compiler ? SL_BYTES("compiler") : sl_real_path(unit->f_config.f_file);
    if (!key.len) return;
    snprintf(disk->name, sizeof disk->name, "slopc-%zx.cache", slop_key_hash(key));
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
    if (pos != len) return;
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

static bool slop_cache_publish(SlopDisk *disk, Bytes payload) {
    if (!payload.len || payload.len > SLOP_CACHE_LIMIT - SLOP_CACHE_HEADER) return false;
    int dir = disk->dir;
    Bytes sum = slop_cache_digest(payload);
    // An interrupted writer may have left a temporary file. A fresh name
    // avoids PID reuse without removing a different writer's in-flight data.
    char tmp[32];
#if defined(__linux__)
    int fd = slop_record_temp(dir, disk->name, tmp);
#else
    int fd = -1;
#endif
    if (fd < 0) return false;
    bool ok = slop_cache_put(fd, SL_BYTES(SLOP_CACHE_MAGIC)) &&
              slop_cache_put(fd, disk->image) && slop_cache_put(fd, sum) &&
              slop_cache_put(fd, payload);
    if (close(fd)) ok = false;
    struct stat st;
    if (!fstatat(dir, disk->name, &st, AT_SYMLINK_NOFOLLOW)) {
        if (!slop_cache_file(&st)) ok = false;
    } else if (errno != ENOENT) ok = false;
    if (ok && !renameat(dir, tmp, dir, disk->name)) return true;
    unlinkat(dir, tmp, 0);
    return false;
}

static void slop_cache_close(SlopDisk *disk, Compiler *unit, bool accepted) {
    bool written = accepted && unit->f_disk_enabled && !unit->f_disk_hit &&
                   slop_cache_publish(disk, unit->f_disk_output);
    if (disk->dir >= 0) close(disk->dir);
    if (accepted && unit->f_config.f_cache_stats) sl_disk_status(unit, disk->reason, written);
}
