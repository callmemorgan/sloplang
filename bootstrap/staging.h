#ifndef SLOP_STAGING_H
#define SLOP_STAGING_H
#if defined(__linux__) || defined(__APPLE__) || defined(__FreeBSD__) || defined(__OpenBSD__) || defined(__NetBSD__)
#if defined(__GLIBC_PREREQ)
#if !__GLIBC_PREREQ(2, 25)
#define SLOP_OLD_GLIBC
#endif
#endif
#ifdef SLOP_OLD_GLIBC
// glibc before 2.25 has neither sys/random.h nor a getrandom wrapper.
static inline int slop_urandom(uint64_t *nonce) {
    int fd;
    do { fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC); } while (fd < 0 && errno == EINTR);
    if (fd < 0) return -1;
    size_t used = 0;
    while (used < sizeof *nonce) {
        ssize_t n = read(fd, (char *)nonce + used, sizeof *nonce - used);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int error = n ? errno : EIO;
            close(fd);
            errno = error;
            return -1;
        }
        used += (size_t)n;
    }
    return close(fd);
}
#elif defined(__linux__)
#include <sys/random.h>
#endif

// A new file and a durable replacement use distinct temporary prefixes.
// The caller holds the directory until publication or cleanup.
static inline int slop_record_temp(int dir, const char *leaf, const char *prefix, char tmp[32]) {
    for (int i = 0; i < 16; ++i) {
        uint64_t nonce;
#ifdef SLOP_OLD_GLIBC
        if (slop_urandom(&nonce)) return -1;
#elif defined(__linux__)
        ssize_t n;
        do { n = getrandom(&nonce, sizeof nonce, 0); } while (n < 0 && errno == EINTR);
        if (n < 0) return -1;
        if (n != sizeof nonce) { errno = EIO; return -1; }
#else
        arc4random_buf(&nonce, sizeof nonce);
#endif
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
