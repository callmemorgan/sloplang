#ifndef SLOP_WIN32_STAGING_H
#define SLOP_WIN32_STAGING_H

// New files and directories on Windows. Every operation is relative to the
// handle of the parent directory, and a staged file is renamed or deleted
// through its own handle. No step looks a temporary name up again.
#include <aclapi.h>
#include <bcrypt.h>
#include <sddl.h>

static inline int slop_win_nt_error(NTSTATUS rc) { return rc ? slop_win_error(RtlNtStatusToDosError(rc)) : 0; }

// Win32 gives some leaves a second meaning. The native calls below do not,
// and would create a file that few programs could open or delete.
static inline bool slop_win_leaf(const wchar_t *leaf) {
    size_t n = wcslen(leaf), stem = wcscspn(leaf, L".");
    if (!n || leaf[n-1] == L'.' || leaf[n-1] == L' ') return false;
    for (size_t i = 0; i < n; ++i) if (leaf[i] < 32 || wcschr(L"<>:\"/\\|?*", leaf[i])) return false;
    while (stem && leaf[stem-1] == L' ') --stem;
    static const wchar_t *const devices[] = {L"CON", L"PRN", L"AUX", L"NUL", L"CONIN$", L"CONOUT$"};
    for (size_t i = 0; i < sizeof devices / sizeof *devices; ++i)
        if (stem == wcslen(devices[i]) && !_wcsnicmp(leaf, devices[i], stem)) return false;
    return !(stem == 4 && (!_wcsnicmp(leaf, L"COM", 3) || !_wcsnicmp(leaf, L"LPT", 3)) &&
             wcschr(L"0123456789\u00b9\u00b2\u00b3", leaf[3]));
}

// Split a path into the handle of its parent and its last name. Like every
// pinned lookup, this refuses a parent that is reached through a link.
static int slop_win_parent(Bytes path, HANDLE *dir, wchar_t **leaf) {
    wchar_t *name = slop_win_wide(path);
    if (!name) return errno;
    size_t at = wcslen(name);
    while (at && name[at-1] != L'/' && name[at-1] != L'\\' && name[at-1] != L':') --at;
    size_t bytes = path.len;
    while (bytes && path.data[bytes-1] != '/' && path.data[bytes-1] != '\\' && path.data[bytes-1] != ':') --bytes;
    if (!slop_win_leaf(name + at)) { free(name); return EINVAL; }
    BY_HANDLE_FILE_INFORMATION info;
    int error = slop_win_pin_as(bytes ? (Bytes){path.data, bytes} : (Bytes){(const uint8_t *)".", 1}, 0, FILE_TRAVERSE, dir, &info);
    if (!error && !(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) {
        CloseHandle(*dir);
        error = ENOTDIR;
    }
    if (error) { free(name); return error; }
    wmemmove(name, name + at, wcslen(name + at) + 1);
    *leaf = name;
    return 0;
}

// The counterparts of modes 0600 and 0700: only this user and the system
// itself get access, and nothing is inherited from the parent.
static PSID slop_win_user(void) {
    static _Alignas(8) uint8_t space[sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE];
    static bool known;
    if (!known) {
        HANDLE token;
        DWORD size;
        if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) return NULL;
        known = GetTokenInformation(token, TokenUser, space, sizeof space, &size);
        CloseHandle(token);
    }
    return known ? ((TOKEN_USER *)(void *)space)->User.Sid : NULL;
}

static PSECURITY_DESCRIPTOR slop_win_private_access(bool directory) {
    static PSECURITY_DESCRIPTOR saved[2];
    if (saved[directory]) return saved[directory];
    LPWSTR user;
    wchar_t text[3 * SECURITY_MAX_SID_SIZE + 512];
    if (!slop_win_user() || !ConvertSidToStringSidW(slop_win_user(), &user)) return NULL;
    const wchar_t *inherit = directory ? L"OICI" : L"";
    int n = swprintf(text, sizeof text / sizeof *text, L"O:%lsD:P(A;%ls;FA;;;%ls)(A;%ls;FA;;;SY)", user, inherit, user, inherit);
    LocalFree(user);
    if (n <= 0 || !ConvertStringSecurityDescriptorToSecurityDescriptorW(text, SDDL_REVISION_1, &saved[directory], NULL))
        saved[directory] = NULL;
    return saved[directory];
}

// True if this user owns the object and nobody else can use it, apart from
// the system and the administrators, who can take any file over anyway.
static bool slop_win_private(HANDLE file) {
    PSID owner = NULL, user = slop_win_user();
    PACL access = NULL;
    PSECURITY_DESCRIPTOR descriptor = NULL;
    if (!user || GetSecurityInfo(file, SE_FILE_OBJECT, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                                 &owner, NULL, &access, NULL, &descriptor)) return false;
    bool ok = owner && access && EqualSid(owner, user);
    for (DWORD i = 0; ok && i < access->AceCount; ++i) {
        ACE_HEADER *rule;
        ok = GetAce(access, i, (void **)&rule);
        if (!ok || rule->AceType == ACCESS_DENIED_ACE_TYPE) continue;
        PSID who = &((ACCESS_ALLOWED_ACE *)(void *)rule)->SidStart;
        ok = rule->AceType == ACCESS_ALLOWED_ACE_TYPE &&
             (EqualSid(who, user) || IsWellKnownSid(who, WinLocalSystemSid) ||
              IsWellKnownSid(who, WinBuiltinAdministratorsSid));
    }
    LocalFree(descriptor);
    return ok;
}

// Create a private file or directory. An existing name of any kind, even a
// dangling link, is an error.
static int slop_win_create(HANDLE dir, const wchar_t *leaf, bool directory, HANDLE *file) {
    PSECURITY_DESCRIPTOR access = slop_win_private_access(directory);
    if (!access) return EACCES;
    USHORT bytes = (USHORT)(wcslen(leaf) * sizeof *leaf);
    UNICODE_STRING name = {bytes, bytes, (wchar_t *)leaf};
    OBJECT_ATTRIBUTES attrs;
    InitializeObjectAttributes(&attrs, &name, OBJ_CASE_INSENSITIVE, dir, access);
    IO_STATUS_BLOCK status;
    return slop_win_nt_error(NtCreateFile(
        file, (directory ? FILE_TRAVERSE | FILE_LIST_DIRECTORY : FILE_WRITE_DATA | FILE_APPEND_DATA) |
              READ_CONTROL | DELETE | FILE_READ_ATTRIBUTES | FILE_WRITE_ATTRIBUTES | SYNCHRONIZE,
        &attrs, &status, NULL, FILE_ATTRIBUTE_NORMAL, directory ? FILE_SHARE_READ | FILE_SHARE_WRITE : 0, FILE_CREATE,
        FILE_SYNCHRONOUS_IO_NONALERT | FILE_OPEN_REPARSE_POINT |
        (directory ? FILE_DIRECTORY_FILE : FILE_NON_DIRECTORY_FILE), NULL, 0));
}

static int slop_win_record_temp(HANDLE dir, const wchar_t *leaf, const wchar_t *prefix, wchar_t tmp[32], HANDLE *file) {
    for (int i = 0; i < 16; ++i) {
        uint64_t nonce;
        if (BCryptGenRandom(NULL, (PUCHAR)&nonce, sizeof nonce, BCRYPT_USE_SYSTEM_PREFERRED_RNG)) return EIO;
        swprintf(tmp, 32, L"%ls%016llx.tmp", prefix, (unsigned long long)nonce);
        if (!_wcsicmp(tmp, leaf)) continue;
        int error = slop_win_create(dir, tmp, false, file);
        if (error != EEXIST) return error;
    }
    return EEXIST;
}

// Give an open file its final name in the same directory. Without replace,
// an existing name makes this fail, with no moment when both can win.
static int slop_win_publish(HANDLE file, HANDLE dir, const wchar_t *leaf, bool replace) {
    size_t n = wcslen(leaf) * sizeof *leaf;
    // The older layout starts with a byte, the newer one with a word of flags.
    struct Rename { ULONG flags; HANDLE root; ULONG length; WCHAR name[]; } *request;
    size_t size = sizeof *request + n + sizeof *leaf;
    request = calloc(1, size);
    if (!request) return ENOMEM;
    request->root = dir;
    request->length = (ULONG)n;
    memcpy(request->name, leaf, n);
    IO_STATUS_BLOCK status;
    NTSTATUS rc = -1;
    enum { RENAME = 10, RENAME_EX = 65, REPLACE_POSIX = 3 };
    if (replace) {
        // Succeeds even while another process reads the old file.
        request->flags = REPLACE_POSIX;
        rc = NtSetInformationFile(file, &status, request, (ULONG)size, (FILE_INFORMATION_CLASS)RENAME_EX);
        request->flags = 1;
    }
    if (rc) rc = NtSetInformationFile(file, &status, request, (ULONG)size, (FILE_INFORMATION_CLASS)RENAME);
    free(request);
    return slop_win_nt_error(rc);
}

static inline int slop_win_discard(HANDLE file) {
    FILE_DISPOSITION_INFO gone = {TRUE};
    return SetFileInformationByHandle(file, FileDispositionInfo, &gone, sizeof gone) ? 0 : slop_win_error(GetLastError());
}

static int slop_win_write(HANDLE file, Bytes data) {
    for (size_t at = 0; at < data.len;) {
        size_t left = data.len - at;
        DWORD count;
        if (!WriteFile(file, data.data + at, left > 65536 ? 65536 : (DWORD)left, &count, NULL))
            return slop_win_error(GetLastError());
        if (!count) return EIO;
        at += count;
    }
    return 0;
}

// The same protocol as file_sink.h. All aliases share one staged file and
// one result, and the arena cancels whatever nobody finished.
typedef struct SlFileSink {
    SlopExternalBytes resource;
    HANDLE dir, file;
    wchar_t *leaf;
    int error;
    bool finished, commit, may_exist;
} *FileSink;

static inline size_t sl_0N_file_stage_finish(FileSink sink, bool commit) {
    slop_parent_only();
    if (sink->finished && sink->commit != commit)
        return 2u * (size_t)(commit ? ECANCELED : EALREADY);
    if (!sink->finished) {
        sink->finished = true;
        sink->commit = commit;
        bool staged = sink->file != INVALID_HANDLE_VALUE;
        if (commit && !sink->error && staged) {
            sink->error = slop_win_publish(sink->file, sink->dir, sink->leaf, false);
            if (!sink->error) {
                staged = false;
                sink->may_exist = true; // Closing the file can still fail.
            } else sink->may_exist = sink->error == EIO;
        }
        // After an unclear rename, never delete what may be the final file.
        if (staged && !sink->may_exist) {
            int error = slop_win_discard(sink->file);
            if (error && !sink->error) sink->error = error;
        }
        if (sink->file != INVALID_HANDLE_VALUE && !CloseHandle(sink->file) && !sink->error) sink->error = EIO;
        if (sink->dir != INVALID_HANDLE_VALUE && !CloseHandle(sink->dir) && !sink->error) sink->error = EIO;
        sink->file = sink->dir = INVALID_HANDLE_VALUE;
        free(sink->leaf);
        sink->leaf = NULL;
    }
    return sink->error ? 2u * (size_t)sink->error + sink->may_exist : 0;
}

static void slop_release_sink(uint8_t *storage, size_t size) {
    (void)size;
    FileSink sink = (FileSink)(void *)storage;
    if (!sink->finished) (void)sl_0N_file_stage_finish(sink, false);
}

static inline int slop_stage_open(FileSink sink, Bytes path) {
    HANDLE dir, old, file;
    int error = slop_win_parent(path, &dir, &sink->leaf);
    if (error) return error;
    sink->dir = dir;
    error = slop_win_child(dir, sink->leaf, wcslen(sink->leaf), 0, FILE_OPEN_REPARSE_POINT, &old);
    if (!error) { CloseHandle(old); return EEXIST; }
    if (error != ENOENT) return error;
    wchar_t tmp[32];
    error = slop_win_record_temp(dir, sink->leaf, L".slop-out-", tmp, &file);
    if (!error) sink->file = file;
    return error;
}

static inline FileSink sl_0N_file_stage(Bytes path) {
    slop_parent_only();
    slop_init_collections();
    FileSink sink = slop_zero_array(1, sizeof *sink);
    sink->dir = sink->file = INVALID_HANDLE_VALUE;
    sink->resource = (SlopExternalBytes){
        slop_current_arena->external, (uint8_t *)sink, 0, slop_release_sink
    };
    slop_current_arena->external = &sink->resource;
    sink->error = slop_stage_open(sink, path);
    if (sink->error) (void)sl_0N_file_stage_finish(sink, false);
    return sink;
}

static inline size_t sl_0N_file_stage_error(FileSink sink) { return (size_t)sink->error; }

static inline size_t sl_0N_file_stage_write(FileSink sink, Bytes data) {
    slop_parent_only();
    if (sink->finished) return EBADF;
    if (!sink->error) sink->error = slop_win_write(sink->file, data);
    return (size_t)sink->error;
}
#endif
