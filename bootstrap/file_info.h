#ifndef SLOP_FILE_INFO_H
#define SLOP_FILE_INFO_H

static inline size_t sl_unix_seconds(void) {
    struct timespec now;
    require(clock_gettime(CLOCK_REALTIME, &now) == 0, "real-time clock unavailable");
    uintmax_t seconds = now.tv_sec > 0 ? (uintmax_t)now.tv_sec : 0;
    return seconds > SIZE_MAX ? SIZE_MAX : (size_t)seconds;
}

#ifndef SLOP_WASM_TARGET
static inline char *slop_path_name(Bytes path) {
    if (sl_contains(path, 0)) {
        errno = EINVAL;
        return NULL;
    }
    char *name = malloc(add(path.len, 1));
    if (name) {
        memcpy(name, path.data, path.len);
        name[path.len] = 0;
    }
    return name;
}

static inline Bytes sl_real_path(Bytes path) {
    Bytes empty = {(const uint8_t *)"", 0};
    char *name = slop_path_name(path);
    if (!name) return empty;
    char *full = realpath(name, NULL);
    free(name);
    if (!full) return empty;
    Bytes result = slop_copy_bytes((const uint8_t *)full, strlen(full));
    free(full);
    return result;
}

// One lookup of the entry itself, including a dangling symlink. Publish
// the result only when all required fields can be represented.
static inline size_t sl_stat_path(Bytes path, Words result) {
    if (result->len < 3) return EINVAL;
    char *name = slop_path_name(path);
    if (!name) return (size_t)errno;
    struct stat st;
    int error = lstat(name, &st) < 0 ? errno : 0;
    free(name);
    if (error) return (size_t)error;
    if (st.st_size < 0 || (uintmax_t)st.st_size > SIZE_MAX) return EOVERFLOW;
    result->data[0] = (size_t)st.st_mode;
    result->data[1] = (size_t)st.st_size;
    result->data[2] = slop_file_mtime(&st);
    if (result->len >= 4) result->data[3] = slop_file_mtime_ns(&st);
    return 0;
}

typedef struct { Bytes data; size_t error; } FileMapping;

// A mapped file must stay unchanged while its bytes or any slices are
// in use. Copy small files to avoid retaining a mapping for each one.
static inline FileMapping sl_try_mapping(Bytes path) {
    Bytes empty = {(const uint8_t *)"", 0};
    if (sl_contains(path, 0)) return (FileMapping){empty, EINVAL};
    slop_init_collections();
    int fd = slop_open_read(path, O_NONBLOCK);
    if (fd < 0) return (FileMapping){empty, (size_t)errno};

    struct stat st;
    size_t size = 0;
    int error = 0;
    if (fstat(fd, &st) < 0) error = errno;
    else if (!S_ISREG(st.st_mode)) error = S_ISDIR(st.st_mode) ? EISDIR : EINVAL;
    else if ((uintmax_t)st.st_size > PTRDIFF_MAX) error = EOVERFLOW;
    else size = (size_t)st.st_size;

    uint8_t *data = NULL;
    bool mapped = false;
    if (size >= 4096) {
        void *base = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
        if (base == MAP_FAILED) error = errno;
        else {
            data = base;
            mapped = true;
        }
    } else if (size) {
        data = malloc(size);
        if (!data) error = ENOMEM;
        size_t used = 0;
        while (!error && used < size) {
            ssize_t n = read(fd, data + used, size - used);
            if (n > 0) used += (size_t)n;
            else if (!n) error = EIO;
            else if (errno != EINTR) error = errno;
        }
    } else if (!error) {
        // procfs reports a size of zero for files that hold data. Some of
        // them, such as pagemap, are practically endless.
        uint8_t chunk[8192];
        size_t cap = 0;
        ssize_t n;
        while (!error && (n = read(fd, chunk, sizeof chunk)) != 0) {
            if (n > 0 && size >= 64 << 20) error = EFBIG;
            else if (n > 0) {
                data = slop_grow_array(data, &cap, add(size, (size_t)n), 1);
                memcpy(data + size, chunk, (size_t)n);
                size += (size_t)n;
            } else if (errno != EINTR) error = errno;
        }
    }
    if (close(fd) < 0 && !error) error = errno;
    if (error) {
        slop_release_input(data, mapped ? size : 0);
        return (FileMapping){empty, (size_t)error};
    }
    Bytes bytes = size ? slop_keep_input(data, size, mapped) : empty;
    return (FileMapping){bytes, 0};
}

static inline Bytes sl_mapping_bytes(FileMapping m) { return m.data; }
static inline size_t sl_mapping_error(FileMapping m) { return m.error; }
#endif
#endif
