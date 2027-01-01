#ifndef SLOP_INSPECT_H
#define SLOP_INSPECT_H

// Keep the reason separate from errno. ENOENT while acquiring the path
// means MissingPath, but a missing /proc after that is an inspection error.
enum { SLOP_MISSING = 1, SLOP_WRONG_KIND = 2, SLOP_INSPECT_ERROR = 3 };

#if defined(__APPLE__) && defined(O_SYMLINK) && __MAC_OS_X_VERSION_MAX_ALLOWED >= 130000
#define SLOP_DARWIN_LINKS
#endif

#if (defined(__linux__) && defined(O_PATH)) || defined(SLOP_DARWIN_LINKS)
static inline int slop_pin_at(int dir, const char *name, int flags) {
    int child;
#ifdef SLOP_DARWIN_LINKS
    // O_EVTONLY opens a vnode for inspection. Only the final component
    // may be a symlink, and freadlink reads that same descriptor.
    flags |= O_EVTONLY | O_CLOEXEC | O_NONBLOCK | (flags & O_DIRECTORY ? O_NOFOLLOW : O_SYMLINK);
    do { child = openat(dir, name, flags); }
#else
    do { child = openat(dir, name, O_PATH | O_NOFOLLOW | O_CLOEXEC | flags); }
#endif
    while (child < 0 && errno == EINTR);
    return child;
}

#ifdef SLOP_DARWIN_LINKS
// An event-only descriptor cannot supply bytes. Keep both it and the
// directory pinned until the readable descriptor has the same identity.
// Leave links and special files unopened for the usual kind diagnostic.
static inline int slop_darwin_reader(int dir, const char *name, int pin) {
    struct stat entry, actual;
    int fd = -1, error = 0;
    if (fstat(pin, &entry) < 0) error = errno;
    else if (!S_ISREG(entry.st_mode)) return pin;
    else {
        do { fd = openat(dir, name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NOCTTY | O_NONBLOCK); }
        while (fd < 0 && errno == EINTR);
        if (fd < 0 || fstat(fd, &actual) < 0) error = errno;
        else if (!S_ISREG(actual.st_mode) || entry.st_dev != actual.st_dev ||
                 entry.st_ino != actual.st_ino) error = ESTALE;
    }
    if (close(pin) < 0 && !error) error = errno;
    if (!error) return fd;
    if (fd >= 0) close(fd);
    errno = error;
    return -1;
}
#endif

// Pin each component before looking up the next one. O_PATH lets us
// examine a FIFO, device or link without opening it for data transfer.
// This allows absolute paths and .., so it does not confine a caller.
static inline int slop_inspect_path(Bytes path, size_t *kind, bool reading) {
    if (!path.len) { errno = EINVAL; return -1; }
    char *name = slop_path_name(path);
    if (!name) return -1;
    char *part = name;
    int dir = AT_FDCWD;
    int error = 0;
    if (*part == '/') {
        dir = slop_pin_at(dir, "/", O_DIRECTORY);
        if (dir < 0) error = errno;
        while (*part == '/') ++part;
    }
    while (!error) {
        char *slash = strchr(part, '/');
        if (slash) *slash = 0;
        const char *leaf = *part ? part : ".";
        int next = slop_pin_at(dir, leaf, slash ? O_DIRECTORY : 0);
        if (next < 0) {
            error = errno;
            if (error == ENOENT) *kind = SLOP_MISSING;
            if (error == ENOTDIR || error == ELOOP) *kind = SLOP_WRONG_KIND;
        }
#ifdef SLOP_DARWIN_LINKS
        if (reading && !slash && next >= 0) {
            next = slop_darwin_reader(dir, leaf, next);
            if (next < 0) error = errno;
        }
#else
        (void)reading;
#endif
        if (dir != AT_FDCWD && close(dir) < 0 && !error) error = errno;
        dir = next;
        if (!slash) break;
        part = slash+1;
        while (*part == '/') ++part;
    }
    free(name);
    if (error) {
        if (dir >= 0) close(dir);
        errno = error;
        return -1;
    }
    return dir;
}

#ifndef SLOP_DARWIN_LINKS
// Reopen the pinned object through Linux procfs. Never look up the
// supplied name again, even if its directory entry has since changed.
static inline int slop_inspect_reader(int pin, const struct stat *entry) {
    char name[64];
    snprintf(name, sizeof name, "/proc/self/fd/%d", pin);
    int fd;
    do { fd = open(name, O_RDONLY | O_CLOEXEC | O_NOCTTY | O_NONBLOCK); }
    while (fd < 0 && errno == EINTR);
    if (fd < 0) return -1;
    struct stat actual;
    int error = 0;
    if (fstat(fd, &actual) < 0) error = errno;
    else if (!S_ISREG(actual.st_mode) || entry->st_dev != actual.st_dev ||
             entry->st_ino != actual.st_ino) error = ESTALE;
    if (!error) return slop_above_stdio(fd);
    close(fd);
    errno = error;
    return -1;
}
#endif

static inline int slop_inspect_target(int pin, Bytes *target) {
    // readlinkat never appends NUL. A full buffer might be truncated,
    // so retry on the same pinned link, including at an exact boundary.
    for (size_t cap = 256; cap <= INT_MAX; cap *= 2) {
        uint8_t *data = malloc(cap);
        if (!data) return ENOMEM;
        ssize_t n;
#ifdef SLOP_DARWIN_LINKS
        if (__builtin_available(macOS 13.0, *)) {
            do { n = freadlink(pin, (char *)data, cap); } while (n < 0 && errno == EINTR);
        } else {
            free(data);
            return ENOTSUP;
        }
#else
        do { n = readlinkat(pin, "", (char *)data, cap); } while (n < 0 && errno == EINTR);
#endif
        if (n >= 0 && (size_t)n < cap) {
            *target = slop_keep_input(data, (size_t)n, false);
            return 0;
        }
        int error = n < 0 ? errno : 0;
        free(data);
        if (error) return error;
    }
    return EOVERFLOW;
}
#endif

static inline int slop_inspect(Bytes path, Words status, Input input, Bytes *target) {
    size_t kind = SLOP_INSPECT_ERROR;
#ifdef _WIN32
    (void)target;
    int error = ENOTSUP; // Reading a raw reparse-point target is unsupported.
    if (input) {
        input->fd = slop_open_read(path, 0);
        error = input->fd < 0 ? errno : 0;
        if (error == ENOENT) kind = SLOP_MISSING;
        if (error == ENOTDIR || error == EISDIR || error == ELOOP) kind = SLOP_WRONG_KIND;
    }
#elif (defined(__linux__) && defined(O_PATH)) || defined(SLOP_DARWIN_LINKS)
    int pin = slop_inspect_path(path, &kind, input != NULL);
    int error = pin < 0 ? errno : 0;
    if (pin >= 0) {
        struct stat entry;
        if (fstat(pin, &entry) < 0) error = errno;
        else if (input && S_ISREG(entry.st_mode)) {
#ifdef SLOP_DARWIN_LINKS
            input->fd = slop_above_stdio(pin);
            pin = -1;
#else
            input->fd = slop_inspect_reader(pin, &entry);
#endif
            if (input->fd < 0) error = errno;
        }
        else if (target && S_ISLNK(entry.st_mode)) {
            error = slop_inspect_target(pin, target);
        } else {
            kind = SLOP_WRONG_KIND;
            error = S_ISDIR(entry.st_mode) ? EISDIR : S_ISLNK(entry.st_mode) ? ELOOP : EINVAL;
        }
        if (pin >= 0 && close(pin) < 0 && !error) error = errno;
    }
#else
    (void)path;
    (void)input;
    (void)target;
    int error = ENOTSUP;
#endif
    sl_word_set(status, 0, error ? kind : 0);
    sl_word_set(status, 1, (size_t)error);
    return error;
}

static inline Input sl_0N_inspect_regular(Bytes path, Words status) {
    Input input = slop_new_input();
    input->error = slop_inspect(path, status, input, NULL);
    if (input->error) sl_input_close(input);
    return input;
}

static inline Bytes sl_0N_inspect_link(Bytes path, Words status) {
    Bytes target = {(const uint8_t *)"", 0};
    if (slop_inspect(path, status, NULL, &target)) return (Bytes){(const uint8_t *)"", 0};
    return target;
}
#endif
