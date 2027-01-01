#ifndef SLOP_WIN32_DIR_H
#define SLOP_WIN32_DIR_H

// The few POSIX directory calls that path_tree.h and path_ignore.h use, so
// that Windows shares their walker and their ignore rules. Every lookup
// starts at the handle of its directory and never at a full name. The names
// that the C library also has are macros until the end of path_tree.h.
enum { AT_FDCWD_HANDLE = -100 };
#define AT_FDCWD AT_FDCWD_HANDLE
#define AT_SYMLINK_NOFOLLOW 0x100
#define F_DUPFD_CLOEXEC 1030
// Bits that the C library leaves alone. It ignores none of its own, so
// slop_win_openat never passes these on.
#define O_DIRECTORY 0x01000000
#define O_NOFOLLOW 0x02000000
#define O_CLOEXEC 0x04000000
#define O_NONBLOCK 0x08000000
#define O_NOCTTY 0x10000000
#ifndef S_IFLNK
#define S_IFLNK 0120000
#endif
#ifndef S_ISLNK
#define S_ISLNK(mode) (((mode) & S_IFMT) == S_IFLNK)
#endif

typedef struct {
    uint64_t st_dev, st_ino;
    int64_t st_size, st_blocks, st_mtime;
    size_t st_nlink, st_mode;
    struct timespec st_mtim;
} SlopWinStat;

static inline int slop_win_fail(int error) {
    errno = error;
    return -1;
}

static int slop_win_status(HANDLE file, SlopWinStat *out) {
    BY_HANDLE_FILE_INFORMATION info;
    FILE_STANDARD_INFO size;
    if (!GetFileInformationByHandle(file, &info) ||
        !GetFileInformationByHandleEx(file, FileStandardInfo, &size, sizeof size))
        return slop_win_fail(slop_win_error(GetLastError()));
    uint64_t ticks = slop_win_ticks(info.ftLastWriteTime);
    *out = (SlopWinStat){.st_dev = info.dwVolumeSerialNumber,
                         .st_ino = (uint64_t)info.nFileIndexHigh << 32 | info.nFileIndexLow,
                         .st_size = (int64_t)slop_win_size(&info), .st_blocks = size.AllocationSize.QuadPart / 512,
                         .st_nlink = info.nNumberOfLinks, .st_mode = slop_win_mode(info.dwFileAttributes),
                         .st_mtime = (int64_t)(ticks / 10000000)};
    if (S_ISDIR(out->st_mode)) out->st_size = 0;
    out->st_mtim = (struct timespec){.tv_sec = (time_t)out->st_mtime, .tv_nsec = (long)(ticks % 10000000 * 100)};
    // NTFS identities fit 64 bits. ReFS needs 128, so mix the upper half in.
    FILE_ID_INFO id;
    if (GetFileInformationByHandleEx(file, FileIdInfo, &id, sizeof id)) {
        uint64_t part[2];
        memcpy(part, &id.FileId, sizeof part);
        out->st_dev = id.VolumeSerialNumber;
        out->st_ino = part[0] ^ part[1] * UINT64_C(0x9E3779B97F4A7C15);
    }
    return 0;
}

// Take a name apart from its directory only if it stays below it. Anything
// else, such as the target of a .git file, is a full path.
static int slop_win_at(int dir, const char *name, unsigned mode, ACCESS_MASK access, HANDLE *pin) {
    BY_HANDLE_FILE_INFORMATION info;
    size_t n = strlen(name);
    bool below = n && name[0] != '/' && name[0] != '\\' && name[1] != ':';
    for (const char *s = name; below && s; s = strchr(s, '/')) {
        if (*s == '/') ++s;
        if (s[0] == '.' && s[1] == '.' && (!s[2] || s[2] == '/')) below = false;
    }
    if (dir == AT_FDCWD || (!below && (name[0] == '/' || name[0] == '\\' || (n && name[1] == ':'))))
        return slop_win_pin_as((Bytes){(const uint8_t *)name, n}, mode, access, pin, &info);
    HANDLE root = (HANDLE)_get_osfhandle(dir);
    if (root == INVALID_HANDLE_VALUE) return EBADF;
    if (!below) {
        wchar_t base[32768];
        DWORD size = GetFinalPathNameByHandleW(root, base, 32768, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
        if (size < 7 || size >= 32768 || base[5] != L':') return EINVAL;
        char *text = slop_win_utf8(base + 4, true);
        if (!text) return errno;
        size_t start = strlen(text);
        char *full = realloc(text, start + n + 2);
        if (!full) { free(text); return ENOMEM; }
        full[start] = '/';
        memcpy(full + start + 1, name, n + 1);
        int error = slop_win_pin_as((Bytes){(const uint8_t *)full, start + n + 1}, mode, access, pin, &info);
        free(full);
        return error;
    }
    wchar_t *wide = slop_win_wide((Bytes){(const uint8_t *)name, n});
    if (!wide) return errno;
    for (wchar_t *s = wide; *s; ++s) if (*s == L'/') *s = L'\\';
    HANDLE copy;
    int error = 0;
    if (wcschr(wide, L':')) error = EINVAL;
    else if (!DuplicateHandle(GetCurrentProcess(), root, GetCurrentProcess(), &copy, 0, FALSE, DUPLICATE_SAME_ACCESS))
        error = slop_win_error(GetLastError());
    else error = slop_win_descend(copy, wide, mode, access, pin, &info);
    free(wide);
    return error;
}

static inline int slop_win_descriptor(HANDLE file) {
    int fd = _open_osfhandle((intptr_t)file, _O_RDONLY | _O_NOINHERIT | _O_BINARY);
    if (fd < 0) CloseHandle(file);
    else if (fd <= 2) { _close(fd); return slop_win_fail(EBADF); }
    return fd;
}

static int openat(int dir, const char *name, int flags) {
    HANDLE file;
    SlopWinStat info;
    // Below the root of a walk, only a walk that follows links gets a name
    // with several components. Above it, no link is followed.
    unsigned mode = flags & O_NOFOLLOW ? 0 : dir == AT_FDCWD ? SLOP_PIN_FOLLOW : SLOP_PIN_FOLLOW_ALL;
    int error = slop_win_at(dir, name, mode, FILE_READ_DATA | (flags & O_DIRECTORY ? FILE_TRAVERSE : 0), &file);
    if (error) return slop_win_fail(error);
    if (flags & O_DIRECTORY && (slop_win_status(file, &info) || !S_ISDIR(info.st_mode))) {
        CloseHandle(file);
        return slop_win_fail(ENOTDIR);
    }
    return slop_win_descriptor(file);
}

static int fstatat(int dir, const char *name, SlopWinStat *out, int flags) {
    HANDLE file;
    unsigned mode = flags & AT_SYMLINK_NOFOLLOW ? SLOP_PIN_LINK :
                    dir == AT_FDCWD ? SLOP_PIN_FOLLOW : SLOP_PIN_FOLLOW_ALL;
    int error = slop_win_at(dir, name, mode, 0, &file);
    if (error) return slop_win_fail(error);
    int rc = slop_win_status(file, out);
    CloseHandle(file);
    return rc;
}

static inline int slop_win_fstat(int fd, SlopWinStat *out) {
    HANDLE file = (HANDLE)_get_osfhandle(fd);
    return file == INVALID_HANDLE_VALUE ? slop_win_fail(EBADF) : slop_win_status(file, out);
}

static inline int fcntl(int fd, int command, int lowest) {
    HANDLE copy;
    (void)lowest;
    if (command != F_DUPFD_CLOEXEC) return slop_win_fail(EINVAL);
    if (!DuplicateHandle(GetCurrentProcess(), (HANDLE)_get_osfhandle(fd), GetCurrentProcess(), &copy, 0, FALSE,
                         DUPLICATE_SAME_ACCESS)) return slop_win_fail(slop_win_error(GetLastError()));
    return slop_win_descriptor(copy);
}

static inline char *slop_win_getcwd(void) {
    wchar_t *wide = slop_win_cwd();
    char *cwd = wide ? slop_win_utf8(wide, true) : NULL;
    free(wide);
    size_t n = cwd ? strlen(cwd) : 0;
    if (n && cwd[n-1] == '/') cwd[n-1] = 0; // A drive, which every path starts with.
    return cwd;
}

static inline char *slop_win_realpath(const char *path) {
    HANDLE file;
    if (slop_win_at(AT_FDCWD, path, SLOP_PIN_FOLLOW, 0, &file)) return NULL;
    wchar_t *wide = malloc(32768 * sizeof *wide);
    char *full = NULL;
    DWORD n = wide ? GetFinalPathNameByHandleW(file, wide, 32768, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS) : 0;
    if (n >= 7 && n < 32768 && wide[5] == L':') full = slop_win_utf8(wide + 4, true);
    free(wide);
    CloseHandle(file);
    return full;
}

enum { DT_UNKNOWN_KIND, DT_DIR_KIND = 4, DT_REG_KIND = 8, DT_LNK_KIND = 10 };
#define DT_UNKNOWN DT_UNKNOWN_KIND
#define DT_DIR DT_DIR_KIND
#define DT_REG DT_REG_KIND
#define DT_LNK DT_LNK_KIND
struct dirent { unsigned char d_type; char d_name[3 * 256 + 1]; };
typedef struct {
    int fd;
    bool started;
    size_t next, filled;
    struct dirent entry;
    _Alignas(8) uint8_t block[32768];
} DIR;

static inline DIR *fdopendir(int fd) {
    DIR *dir = malloc(sizeof *dir);
    if (!dir) { errno = ENOMEM; return NULL; }
    dir->fd = fd;
    dir->started = false;
    dir->next = dir->filled = 0;
    return dir;
}

static inline void rewinddir(DIR *dir) {
    dir->started = false;
    dir->next = dir->filled = 0;
}

static inline int closedir(DIR *dir) {
    int fd = dir->fd;
    free(dir);
    return _close(fd);
}

// A name can hold half of a surrogate pair, which UTF-8 cannot express. Keep
// its three bytes, so that the name is distinct and every lookup of it fails.
static void slop_win_entry(struct dirent *entry, const wchar_t *name, size_t n) {
    char *out = entry->d_name;
    for (size_t i = 0; i < n && i < 256; ++i) {
        uint32_t c = name[i];
        if (c >= 0xd800 && c < 0xdc00 && i + 1 < n && name[i+1] >= 0xdc00 && name[i+1] < 0xe000)
            c = 0x10000 + ((c - 0xd800) << 10) + (name[++i] - 0xdc00u);
        else if (c >= 0xd800 && c < 0xe000) entry->d_type = DT_UNKNOWN;
        if (c < 0x80) *out++ = (char)c;
        else {
            if (c < 0x800) *out++ = (char)(0xc0 | c >> 6);
            else {
                if (c < 0x10000) *out++ = (char)(0xe0 | c >> 12);
                else {
                    *out++ = (char)(0xf0 | c >> 18);
                    *out++ = (char)(0x80 | (c >> 12 & 63));
                }
                *out++ = (char)(0x80 | (c >> 6 & 63));
            }
            *out++ = (char)(0x80 | (c & 63));
        }
    }
    *out = 0;
}

static const struct dirent *readdir(DIR *dir) {
    if (dir->next >= dir->filled) {
        HANDLE file = (HANDLE)_get_osfhandle(dir->fd);
        if (!GetFileInformationByHandleEx(file, dir->started ? FileIdBothDirectoryInfo : FileIdBothDirectoryRestartInfo,
                                          dir->block, sizeof dir->block)) {
            DWORD error = GetLastError();
            if (error != ERROR_NO_MORE_FILES && (dir->started || error != ERROR_FILE_NOT_FOUND))
                errno = slop_win_error(error);
            return NULL;
        }
        dir->started = true;
        dir->next = 0;
        dir->filled = sizeof dir->block;
    }
    const FILE_ID_BOTH_DIR_INFO *row = (const void *)(dir->block + dir->next);
    DWORD attributes = row->FileAttributes;
    // For a reparse point, EaSize holds the tag. Look twice at any other kind.
    if (attributes & FILE_ATTRIBUTE_REPARSE_POINT)
        dir->entry.d_type = IsReparseTagNameSurrogate(row->EaSize) ? DT_LNK : DT_UNKNOWN;
    else dir->entry.d_type = attributes & FILE_ATTRIBUTE_DIRECTORY ? DT_DIR :
                             attributes & FILE_ATTRIBUTE_DEVICE ? DT_UNKNOWN : DT_REG;
    slop_win_entry(&dir->entry, row->FileName, row->FileNameLength / sizeof *row->FileName);
    dir->next = row->NextEntryOffset ? dir->next + row->NextEntryOffset : dir->filled;
    return &dir->entry;
}

static inline long slop_win_processors(void) { return (long)GetActiveProcessorCount(ALL_PROCESSOR_GROUPS); }
#define _SC_NPROCESSORS_ONLN 84
#define sysconf(name) slop_win_processors()
#define open(name, flags) openat(AT_FDCWD, name, flags)
#define fstat(fd, out) slop_win_fstat(fd, out)
#define getcwd(buffer, size) slop_win_getcwd()
#define realpath(name, out) slop_win_realpath(name)
#define flockfile(file) _lock_file(file)
#define funlockfile(file) _unlock_file(file)
#endif
