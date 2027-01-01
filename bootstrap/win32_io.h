#ifndef SLOP_WIN32_IO_H
#define SLOP_WIN32_IO_H

static inline int slop_win_error(DWORD error) {
    switch (error) {
    case ERROR_FILE_NOT_FOUND: case ERROR_PATH_NOT_FOUND: case ERROR_INVALID_DRIVE: return ENOENT;
    case ERROR_DIRECTORY: return ENOTDIR;
    case ERROR_ACCESS_DENIED: case ERROR_SHARING_VIOLATION: return EACCES;
    case ERROR_TOO_MANY_OPEN_FILES: return EMFILE;
    case ERROR_INVALID_NAME: case ERROR_INVALID_PARAMETER: return EINVAL;
    case ERROR_FILENAME_EXCED_RANGE: return ENAMETOOLONG;
    case ERROR_NOT_ENOUGH_MEMORY: case ERROR_OUTOFMEMORY: return ENOMEM;
    default: return EIO;
    }
}

static inline Bytes slop_win_text(const wchar_t *wide, bool path) {
    char *text = slop_win_utf8(wide, path);
    if (!text) return (Bytes){(const uint8_t *)"", 0};
    slop_init_collections();
    return slop_keep_input((uint8_t *)text, strlen(text), false);
}

static inline Bytes sl_env_value(Bytes name) {
    Bytes empty = {(const uint8_t *)"", 0};
    if (sl_contains(name, '=')) return empty;
    wchar_t *key = slop_win_wide(name);
    if (!key) return empty;
    DWORD cap = GetEnvironmentVariableW(key, NULL, 0);
    if (!cap) { free(key); return empty; }
    wchar_t *value = malloc((size_t)cap * sizeof *value);
    require(value != NULL, "out of memory");
    DWORD n = GetEnvironmentVariableW(key, value, cap);
    Bytes result = n && n < cap ? slop_win_text(value, false) : empty;
    free(value);
    free(key);
    return result;
}

static inline wchar_t *slop_win_cwd(void) {
    DWORD cap = GetCurrentDirectoryW(0, NULL);
    if (!cap) return NULL;
    wchar_t *cwd = malloc((size_t)cap * sizeof *cwd);
    if (!cwd) return NULL;
    DWORD n = GetCurrentDirectoryW(cap, cwd);
    if (n && n < cap) return cwd;
    free(cwd);
    return NULL;
}

static inline Bytes sl_working_dir(void) {
    wchar_t *cwd = slop_win_cwd();
    require(cwd != NULL, "cannot determine working directory");
    Bytes result = slop_win_text(cwd, true);
    free(cwd);
    require(result.len != 0, "cannot convert working directory to UTF-8");
    return result;
}

// Start at a drive root, even for relative paths. GetFullPathName would
// collapse link/.. before we could check the link. Only local drive syntax
// is accepted. Never interpret a device path, UNC share or alternate stream.
static int slop_win_absolute(Bytes path, wchar_t **absolute) {
    wchar_t *name = slop_win_wide(path);
    if (!name) return errno;
    for (wchar_t *p = name; *p; ++p) if (*p == L'/') *p = L'\\';
    if (name[0] == L'\\' && name[1] == L'\\') { free(name); return EINVAL; }
    if (name[1] != L':') {
        wchar_t *cwd = slop_win_cwd();
        if (!cwd) { free(name); return EIO; }
        if (cwd[1] != L':') { free(cwd); free(name); return EINVAL; }
        size_t prefix = name[0] == L'\\' ? 2 : wcslen(cwd);
        size_t n = wcslen(name);
        if (prefix + n > 32767) { free(cwd); free(name); return ENAMETOOLONG; }
        wchar_t *full = malloc((prefix + n + 2) * sizeof *full);
        if (!full) { free(cwd); free(name); return ENOMEM; }
        wmemcpy(full, cwd, prefix);
        if (name[0] != L'\\') full[prefix++] = L'\\';
        wmemcpy(full + prefix, name, n + 1);
        free(cwd);
        free(name);
        name = full;
    }
    wchar_t drive = name[0];
    if (!((drive >= L'A' && drive <= L'Z') || (drive >= L'a' && drive <= L'z')) ||
        (name[2] && name[2] != L'\\') || wcschr(name + 2, L':')) {
        free(name);
        return EINVAL;
    }
    if (wcslen(name) > 32767) { free(name); return ENAMETOOLONG; }
    *absolute = name;
    return 0;
}

// Each lookup names one child of a pinned handle. FILE_OPEN_REPARSE_POINT
// applies only to the final component of a lookup. Keep the ancestors for
// ".." and return the very handle we inspected, including for data reads.
static int slop_win_pin(Bytes path, bool read_data, HANDLE *pin, BY_HANDLE_FILE_INFORMATION *info) {
    wchar_t *name;
    int error = slop_win_absolute(path, &name);
    if (error) return error;
    size_t depth = 0;
    HANDLE *chain = malloc(wcslen(name) * sizeof *chain);
    if (!chain) { free(name); return ENOMEM; }
    wchar_t root[] = {name[0], L':', L'\\', 0};
    DWORD share = FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE;
    chain[0] = CreateFileW(root, FILE_READ_ATTRIBUTES | FILE_TRAVERSE, share, NULL, OPEN_EXISTING,
                          FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, NULL);
    if (chain[0] == INVALID_HANDLE_VALUE) error = slop_win_error(GetLastError());
    wchar_t *part = name + 2;
    while (!error) {
        while (*part == L'\\') ++part;
        HANDLE current = chain[depth];
        if (GetFileType(current) != FILE_TYPE_DISK) { error = EINVAL; break; }
        if (!GetFileInformationByHandle(current, info)) { error = slop_win_error(GetLastError()); break; }
        if (info->dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) { error = ELOOP; break; }
        if (!*part) break;
        if (!(info->dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) { error = ENOTDIR; break; }
        wchar_t *leaf = part;
        while (*part && *part != L'\\') ++part;
        size_t n = (size_t)(part - leaf);
        if (n == 1 && *leaf == L'.') continue;
        if (n == 2 && leaf[0] == L'.' && leaf[1] == L'.') {
            if (depth) CloseHandle(chain[depth--]);
            continue;
        }
        if (leaf[n-1] == L'.' || leaf[n-1] == L' ') { error = EINVAL; break; }
        USHORT bytes = (USHORT)(n * sizeof *leaf);
        UNICODE_STRING component = {bytes, bytes, leaf};
        OBJECT_ATTRIBUTES attrs;
        InitializeObjectAttributes(&attrs, &component, OBJ_CASE_INSENSITIVE, current, NULL);
        IO_STATUS_BLOCK status;
        HANDLE child;
        ACCESS_MASK access = FILE_READ_ATTRIBUTES | SYNCHRONIZE;
        if (*part) access |= FILE_TRAVERSE;
        else if (read_data) access |= FILE_READ_DATA;
        NTSTATUS rc = NtOpenFile(&child, access, &attrs, &status, share,
                                 FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT |
                                 (*part ? FILE_DIRECTORY_FILE : 0));
        if (rc != 0) { error = slop_win_error(RtlNtStatusToDosError(rc)); break; }
        chain[++depth] = child;
    }
    if (!error && read_data && (info->dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) error = EISDIR;
    if (!error) *pin = chain[depth];
    else if (chain[depth] != INVALID_HANDLE_VALUE) CloseHandle(chain[depth]);
    while (depth) CloseHandle(chain[--depth]);
    free(chain);
    free(name);
    return error;
}

static inline Bytes slop_win_final_path(HANDLE pin) {
    Bytes empty = {(const uint8_t *)"", 0};
    DWORD cap = GetFinalPathNameByHandleW(pin, NULL, 0, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
    if (cap < 8 || cap > 32768) return empty;
    wchar_t *name = malloc((size_t)cap * sizeof *name);
    if (!name) return empty;
    DWORD n = GetFinalPathNameByHandleW(pin, name, cap, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
    Bytes result = empty;
    if (n >= 7 && n < cap && !wcsncmp(name, L"\\\\?\\", 4) && name[5] == L':') {
        // The compiler joins a directory and a leaf with exactly one '/'.
        if (n == 7 && name[6] == L'\\') name[6] = 0;
        result = slop_win_text(name + 4, true);
    }
    free(name);
    return result;
}

static inline Bytes sl_real_path(Bytes path) {
    HANDLE pin;
    BY_HANDLE_FILE_INFORMATION info;
    if (slop_win_pin(path, false, &pin, &info)) return (Bytes){(const uint8_t *)"", 0};
    Bytes result = slop_win_final_path(pin);
    CloseHandle(pin);
    return result;
}

// Transfer ownership to the CRT only after validating the handle. A file
// must never occupy a vacant standard descriptor, even for an instant
// visible to the Slop caller.
static inline int slop_open_read(Bytes path, int flags) {
    if (flags) { errno = EINVAL; return -1; }
    HANDLE pin;
    BY_HANDLE_FILE_INFORMATION info;
    int error = slop_win_pin(path, true, &pin, &info);
    if (error) { errno = error; return -1; }
    int fd = _open_osfhandle((intptr_t)pin, _O_RDONLY | _O_NOINHERIT | _O_BINARY);
    if (fd < 0) { error = errno; CloseHandle(pin); errno = error; return -1; }
    if (fd <= 2) { _close(fd); errno = EBADF; return -1; }
    return fd;
}

static inline size_t sl_unix_seconds(void) {
    time_t now = time(NULL);
    if (now <= 0) return 0;
    return (uintmax_t)now > SIZE_MAX ? SIZE_MAX : (size_t)now;
}

static inline uint64_t slop_win_size(const BY_HANDLE_FILE_INFORMATION *info) {
    return ((uint64_t)info->nFileSizeHigh << 32) | info->nFileSizeLow;
}

static inline size_t sl_stat_path(Bytes path, Words result) {
    if (result->len < 3) return EINVAL;
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE pin;
    int error = slop_win_pin(path, false, &pin, &info);
    if (error) return (size_t)error;
    CloseHandle(pin);
    uint64_t size = slop_win_size(&info);
    if (size > SIZE_MAX) return EOVERFLOW;
    FILETIME stamp = info.ftLastWriteTime;
    uint64_t ticks = ((uint64_t)stamp.dwHighDateTime << 32) | stamp.dwLowDateTime;
    const uint64_t epoch = UINT64_C(116444736000000000);
    ticks = ticks > epoch ? ticks - epoch : 0;
    uint64_t seconds = ticks / 10000000;
    size_t mode = info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY ? 0040777 : 0100666;
    result->data[0] = info.dwFileAttributes & FILE_ATTRIBUTE_READONLY ? mode & ~(size_t)0222 : mode;
    result->data[1] = (size_t)size;
    result->data[2] = seconds > SIZE_MAX ? SIZE_MAX : (size_t)seconds;
    if (result->len >= 4) result->data[3] = (size_t)(ticks % 10000000) * 100;
    return 0;
}

typedef struct { Bytes data; size_t error; } FileMapping;

// Copy from the same pinned file for both the compiler and try_mapping.
// A truncated file cannot leave a successful partial snapshot.
static inline FileMapping slop_win_snapshot(HANDLE pin, const BY_HANDLE_FILE_INFORMATION *info) {
    Bytes empty = {(const uint8_t *)"", 0};
    uint64_t size = slop_win_size(info);
    if (size > PTRDIFF_MAX) return (FileMapping){empty, EOVERFLOW};
    if (!size) return (FileMapping){empty, 0};
    uint8_t *data = malloc((size_t)size);
    if (!data) return (FileMapping){empty, ENOMEM};
    for (size_t used = 0; used < size;) {
        size_t left = (size_t)size - used;
        DWORD got;
        if (!ReadFile(pin, data + used, left > 1048576 ? 1048576 : (DWORD)left, &got, NULL) || !got) {
            free(data);
            return (FileMapping){empty, EIO};
        }
        used += got;
    }
    slop_init_collections();
    return (FileMapping){slop_keep_input(data, (size_t)size, false), 0};
}

static inline FileMapping sl_try_mapping(Bytes path) {
    HANDLE pin;
    BY_HANDLE_FILE_INFORMATION info;
    int error = slop_win_pin(path, true, &pin, &info);
    if (error) return (FileMapping){{(const uint8_t *)"", 0}, (size_t)error};
    FileMapping result = slop_win_snapshot(pin, &info);
    if (!CloseHandle(pin) && !result.error) return (FileMapping){{(const uint8_t *)"", 0}, EIO};
    return result;
}

static inline Bytes sl_mapping_bytes(FileMapping m) { return m.data; }
static inline size_t sl_mapping_error(FileMapping m) { return m.error; }
#endif
