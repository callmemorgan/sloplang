#ifndef SLOP_STAGING_H
#define SLOP_STAGING_H
#if defined(__linux__)
#include <sys/random.h>

// A new file and a durable replacement use distinct temporary prefixes.
// The caller holds the directory until publication or cleanup.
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

#endif
#endif
