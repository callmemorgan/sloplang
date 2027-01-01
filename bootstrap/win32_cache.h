// The compiler cache on Windows, included by cache.h. It has the same layout
// and rules as elsewhere, with an access list in place of a file mode.
#include "win32_staging.h"

// An open handle without a name left is fine, but a second name is not.
static bool slop_cache_file(HANDLE file, BY_HANDLE_FILE_INFORMATION *info) {
    return GetFileInformationByHandle(file, info) && info->nNumberOfLinks <= 1 &&
           !(info->dwFileAttributes & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY)) &&
           slop_win_private(file);
}

static int slop_cache_open(HANDLE dir, const char *name, ACCESS_MASK access, HANDLE *file) {
    wchar_t *leaf = slop_win_wide((Bytes){(const uint8_t *)name, strlen(name)});
    if (!leaf) return errno;
    int error = slop_win_child(dir, leaf, wcslen(leaf), access | READ_CONTROL, FILE_OPEN_REPARSE_POINT, file);
    free(leaf);
    return error;
}

static void slop_cache_read(SlopDisk *disk, Compiler *unit) {
    disk->reason = SL_BYTES("unavailable");
    Bytes path = unit->f_config.f_cache_dir;
    while (path.len > 1 && (path.data[path.len-1] == '/' || path.data[path.len-1] == '\\')) --path.len;
    HANDLE parent, dir, file;
    wchar_t *leaf;
    BY_HANDLE_FILE_INFORMATION info;
    if (slop_win_parent(path, &parent, &leaf)) return;
    int error = slop_win_create(parent, leaf, true, &dir);
    if (error == EEXIST)
        error = slop_win_child(parent, leaf, wcslen(leaf), FILE_TRAVERSE | FILE_LIST_DIRECTORY | READ_CONTROL,
                               FILE_OPEN_REPARSE_POINT, &dir);
    CloseHandle(parent);
    free(leaf);
    if (error) return;
    disk->dir = dir;
    if (!GetFileInformationByHandle(dir, &info) || !(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) ||
        (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) || !slop_win_private(dir) ||
        !slop_cache_slot(disk, unit)) return;
    error = slop_cache_open(dir, disk->name, FILE_READ_DATA, &file);
    if (error) {
        if (error == ENOENT) {
            unit->f_disk_enabled = true;
            disk->reason = SL_BYTES("empty");
        }
        return;
    }
    if (slop_cache_file(file, &info)) {
        unit->f_disk_enabled = true;
        disk->reason = SL_BYTES("corrupt");
        uint64_t size = slop_win_size(&info);
        if (size > SLOP_CACHE_HEADER && size <= SLOP_CACHE_LIMIT) {
            FileMapping data = slop_win_snapshot(file, &info);
            if (!data.error) slop_cache_accept(disk, unit, data.data.data, data.data.len);
        }
    }
    CloseHandle(file);
}

// Lock one byte far beyond the end. Windows enforces locks, and this one must
// not stop a reader once the file has its final name.
static bool slop_cache_lock(HANDLE file) {
    OVERLAPPED at = {.OffsetHigh = 0x40000000};
    return LockFileEx(file, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &at);
}

// Remove temporary files from writers that stopped over a day ago.
#define SLOP_CACHE_TEMP ".slopc-"
static void slop_cache_sweep(HANDLE dir) {
    FILETIME stamp;
    GetSystemTimeAsFileTime(&stamp);
    const uint64_t day = UINT64_C(864000000000);
    uint64_t now = slop_win_ticks(stamp);
    if (now < day) return;
    _Alignas(8) uint8_t block[8192];
    FILE_INFO_BY_HANDLE_CLASS kind = FileIdBothDirectoryRestartInfo;
    for (; GetFileInformationByHandleEx(dir, kind, block, sizeof block); kind = FileIdBothDirectoryInfo) {
        for (size_t at = 0;;) {
            const FILE_ID_BOTH_DIR_INFO *row = (const void *)(block + at);
            char name[64];
            size_t n = row->FileNameLength / sizeof(wchar_t), prefix = sizeof SLOP_CACHE_TEMP - 1;
            for (size_t i = 0; i < n && n < sizeof name; ++i)
                name[i] = row->FileName[i] < 128 ? (char)row->FileName[i] : '?';
            name[n < sizeof name ? n : 0] = 0;
            HANDLE file;
            BY_HANDLE_FILE_INFORMATION info;
            if (!strncmp(name, SLOP_CACHE_TEMP, prefix) && strspn(name + prefix, "0123456789abcdef") == 16 &&
                !strcmp(name + prefix + 16, ".tmp") && !slop_cache_open(dir, name, FILE_READ_DATA | DELETE, &file)) {
                if (slop_cache_lock(file) && slop_cache_file(file, &info) &&
                    slop_win_ticks(info.ftLastWriteTime) <= now - day) slop_win_discard(file);
                CloseHandle(file);
            }
            if (!row->NextEntryOffset) break;
            at += row->NextEntryOffset;
        }
    }
}

static bool slop_cache_publish(SlopDisk *disk, Bytes payload) {
    if (!payload.len || payload.len > SLOP_CACHE_LIMIT - SLOP_CACHE_HEADER) return false;
    Bytes sum = slop_cache_digest(payload);
    slop_cache_sweep(disk->dir);
    wchar_t *leaf = slop_win_wide((Bytes){(const uint8_t *)disk->name, strlen(disk->name)}), tmp[32];
    HANDLE file, old;
    if (!leaf || slop_win_record_temp(disk->dir, leaf, L"" SLOP_CACHE_TEMP, tmp, &file)) { free(leaf); return false; }
    bool ok = slop_cache_lock(file) && !slop_win_write(file, SL_BYTES(SLOP_CACHE_MAGIC)) &&
              !slop_win_write(file, disk->image) && !slop_win_write(file, sum) && !slop_win_write(file, payload);
    BY_HANDLE_FILE_INFORMATION info;
    int error = slop_cache_open(disk->dir, disk->name, 0, &old);
    if (!error) {
        if (!slop_cache_file(old, &info)) ok = false;
        CloseHandle(old);
    } else if (error != ENOENT) ok = false;
    ok = ok && !slop_win_publish(file, disk->dir, leaf, true);
    if (!ok) slop_win_discard(file);
    CloseHandle(file);
    free(leaf);
    return ok;
}
