#ifndef SLOP_WIN32_PROCESS_H
#define SLOP_WIN32_PROCESS_H

// Commands on Windows, with the interface and results of process.h and
// process_pool.h. Each command starts suspended, joins a job object of its
// own and only then runs, so everything it starts belongs to that job too.
// The job ends with its last handle. If this program ends for any reason,
// even Ctrl-C or a crash, the system stops all commands that are running.
// That is why nothing here handles console signals.
#include <bcrypt.h>

enum {
    SLOP_SIGNAL = 256, SLOP_LAUNCH = 512, SLOP_CAPTURE = 8192,
    SLOP_TIMEOUT = 16384, SLOP_OUTPUT_LIMIT = 16385,
    SLOP_STREAM_LIMIT = 1024 * 1024, SLOP_JOB_LIMIT = 32, SLOP_KILLED = 256 + 9
};

// The kernel writes to io and block until a read completes, so a child stays
// in place until both reads and its exit have come back through the port.
typedef struct SlopChild {
    HANDLE process, job, pipe[2], wait, port;
    OVERLAPPED io[2];
    bool reading[2], exited;
    struct SlBuffer data[2];
    size_t start, timeout, result, issue;
    uint8_t block[2][16384];
} SlopChild;

// One port serves one capture, batch or pool at a time.
static bool slop_watching;
enum { SLOP_KEY_EXIT = 2, SLOP_KEY_BITS = 3 };

static VOID CALLBACK slop_child_exit(PVOID context, BOOLEAN fired) {
    (void)fired;
    SlopChild *child = context;
    PostQueuedCompletionStatus(child->port, 0, (ULONG_PTR)child | SLOP_KEY_EXIT, NULL);
}

static void slop_close_pipe(SlopChild *child, int i) {
    if (child->pipe[i]) CloseHandle(child->pipe[i]);
    child->pipe[i] = NULL;
}

// Every read reports through the port, even one that completes at once.
static void slop_read_pipe(SlopChild *child, int i) {
    child->io[i] = (OVERLAPPED){0};
    if (ReadFile(child->pipe[i], child->block[i], sizeof child->block[i], NULL, &child->io[i]) ||
        GetLastError() == ERROR_IO_PENDING) {
        child->reading[i] = true;
        return;
    }
    DWORD error = GetLastError();
    if (error != ERROR_BROKEN_PIPE && !child->issue) child->issue = SLOP_CAPTURE + (size_t)slop_win_error(error);
    slop_close_pipe(child, i);
}

// Take one event from the port. Returns false if none arrived in time.
static bool slop_pump(HANDLE port, DWORD ms) {
    DWORD count = 0;
    ULONG_PTR key = 0;
    OVERLAPPED *io = NULL;
    BOOL ok = GetQueuedCompletionStatus(port, &count, &key, &io, ms);
    if (!key) return false;
    SlopChild *child = (SlopChild *)(key & ~(ULONG_PTR)SLOP_KEY_BITS);
    if (key & SLOP_KEY_EXIT) {
        child->exited = true;
        return true;
    }
    int i = io == &child->io[1];
    child->reading[i] = false;
    if (!ok) {
        DWORD error = GetLastError();
        if (error != ERROR_BROKEN_PIPE && error != ERROR_OPERATION_ABORTED && !child->issue)
            child->issue = SLOP_CAPTURE + (size_t)slop_win_error(error);
        slop_close_pipe(child, i);
        return true;
    }
    Buffer dst = &child->data[i];
    if (count > SLOP_STREAM_LIMIT - dst->len) {
        if (!child->issue) child->issue = SLOP_OUTPUT_LIMIT;
        slop_close_pipe(child, i);
        return true;
    }
    sl_buf_append(dst, (Bytes){child->block[i], count});
    slop_read_pipe(child, i);
    return true;
}

// Use the rules of the C runtime, so that the command's argv has exactly
// these bytes. The name of the program has simpler rules and no escapes.
static int slop_win_command(Strings args, size_t first, size_t count, wchar_t **out) {
    wchar_t *line = malloc(32768 * sizeof *line);
    if (!line) return ENOMEM;
    size_t used = 0;
    int error = 0;
    for (size_t k = 0; k < count && !error; ++k) {
        Bytes arg = sl_text_get(args, first + k);
        wchar_t *text = arg.len ? slop_win_wide(arg) : _wcsdup(L"");
        if (!text) { error = arg.len ? errno : ENOMEM; break; }
        bool quote = !k || !*text || wcspbrk(text, L" \t\n\v\"");
        size_t n = wcslen(text), slashes = 0;
        if (!k && wcschr(text, L'"')) error = EINVAL;
        // Each character takes at most two, and each run of slashes doubles.
        else if (n > 32767 || used + 2 * n + 4 > 32767) {
            size_t size = 3;
            for (size_t i = 0; i < n; ++i) size += text[i] == L'"' || text[i] == L'\\' ? 2 : 1;
            if (n > 32767 || used + size + 1 > 32767) error = E2BIG;
        }
        if (!error) {
            if (k) line[used++] = L' ';
            if (quote) line[used++] = L'"';
            for (size_t i = 0; i < n; ++i) {
                if (text[i] == L'"') {
                    for (; slashes; --slashes) line[used++] = L'\\';
                    line[used++] = L'\\';
                }
                slashes = text[i] == L'\\' ? slashes + 1 : 0;
                line[used++] = text[i];
            }
            if (quote) {
                for (; k && slashes; --slashes) line[used++] = L'\\';
                line[used++] = L'"';
            }
        }
        free(text);
    }
    if (error) { free(line); return error; }
    line[used] = 0;
    *out = line;
    return 0;
}

// The caller names one file. Take exactly that one. If nothing has the name
// and it has no extension, take the same name with .exe. Never search PATH.
// A batch file would run through cmd.exe, which reads its arguments in its
// own way, so refuse those.
static int slop_win_program(Bytes path, wchar_t **out) {
    wchar_t *name;
    int error = slop_win_absolute(path, &name);
    if (error) return error;
    DWORD cap = GetFullPathNameW(name, 0, NULL, NULL);
    // Room for a prefix, .exe and the terminator.
    wchar_t *full = cap ? malloc(((size_t)cap + 16) * sizeof *full) : NULL;
    const wchar_t *leaf = wcsrchr(name, L'\\');
    leaf = leaf ? leaf + 1 : name + 2;
    size_t n = wcslen(leaf);
    if (!full) error = cap ? ENOMEM : EINVAL;
    else if (!n || leaf[n-1] == L'.' || leaf[n-1] == L' ') error = EINVAL;
    else {
        // Past the usual limit, only a name with this prefix works.
        size_t prefix = cap > 250 ? 4 : 0;
        wmemcpy(full, L"\\\\?\\", prefix);
        DWORD size = GetFullPathNameW(name, cap, full + prefix, NULL);
        if (!size || size >= cap) error = EINVAL;
    }
    if (!error) {
        DWORD kind = GetFileAttributesW(full);
        if (kind == INVALID_FILE_ATTRIBUTES && GetLastError() == ERROR_FILE_NOT_FOUND && !wcschr(leaf, L'.')) {
            wcscat(full, L".exe");
            kind = GetFileAttributesW(full);
        }
        const wchar_t *dot = wcsrchr(full, L'.');
        if (kind == INVALID_FILE_ATTRIBUTES) error = slop_win_error(GetLastError());
        else if (kind & FILE_ATTRIBUTE_DIRECTORY) error = EACCES;
        else if (dot && (!_wcsicmp(dot, L".bat") || !_wcsicmp(dot, L".cmd"))) error = ENOTSUP;
    }
    free(name);
    if (error) { free(full); return error; }
    *out = full;
    return 0;
}

// Only the child changes directories. Give programs that read PWD the same
// answer. The system expects the entries sorted without regard to case.
static int slop_win_child_directory(Bytes dir, wchar_t **cwd, wchar_t **env) {
    BY_HANDLE_FILE_INFORMATION info;
    HANDLE pin;
    if (!dir.len) return EINVAL;
    int error = slop_win_pin_as(dir, SLOP_PIN_FOLLOW, 0, &pin, &info);
    if (error) return error;
    Bytes full = info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY ? slop_win_final_path(pin) : (Bytes){0};
    CloseHandle(pin);
    if (!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) return ENOTDIR;
    if (!full.len) return EINVAL;
    wchar_t *path = slop_win_wide(full), *now = GetEnvironmentStringsW();
    size_t size = 0, n = path ? wcslen(path) : 0;
    while (now && now[size]) size += wcslen(now + size) + 1;
    wchar_t *copy = now && path ? malloc((size + n + 8) * sizeof *copy) : NULL;
    *cwd = path ? malloc((n + 2) * sizeof **cwd) : NULL;
    if (!copy || !*cwd) {
        if (now) FreeEnvironmentStringsW(now);
        free(path);
        free(copy);
        free(*cwd);
        *cwd = NULL;
        return ENOMEM;
    }
    size_t used = 0;
    bool placed = false;
    for (const wchar_t *row = now;; row += wcslen(row) + 1) {
        size_t key = *row ? wcscspn(row + 1, L"=") + 1 : 0;
        int order = *row && *row != L'=' ? CompareStringOrdinal(row, (int)key, L"PWD", 3, TRUE) : CSTR_LESS_THAN;
        if (!placed && (!*row || order == CSTR_GREATER_THAN)) {
            placed = true;
            wmemcpy(copy + used, L"PWD=", 4);
            wmemcpy(copy + used + 4, path, n + 1);
            used += n + 5;
        }
        if (!*row) break;
        if (order == CSTR_EQUAL) continue;
        size_t length = wcslen(row) + 1;
        wmemcpy(copy + used, row, length);
        used += length;
    }
    copy[used] = 0;
    FreeEnvironmentStringsW(now);
    for (size_t i = 0; i <= n; ++i) (*cwd)[i] = path[i] == L'/' ? L'\\' : path[i];
    if (n == 2) wcscpy(*cwd + 2, L"\\"); // "C:" alone means another directory.
    free(path);
    *env = copy;
    return 0;
}

// Standard input is a private file, or NUL. Programs such as rg look at the
// kind of handle to decide what to search. The file goes with its last handle.
static int slop_win_input(Bytes input, HANDLE *out) {
    SECURITY_ATTRIBUTES share = {sizeof share, NULL, TRUE};
    if (!input.len) {
        *out = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &share, OPEN_EXISTING, 0, NULL);
        return *out == INVALID_HANDLE_VALUE ? slop_win_error(GetLastError()) : 0;
    }
    wchar_t dir[MAX_PATH + 2], name[MAX_PATH + 64];
    DWORD n = GetTempPathW(MAX_PATH + 2, dir);
    if (!n || n > MAX_PATH + 1) return EIO;
    SECURITY_ATTRIBUTES access = {sizeof access, slop_win_private_access(false), FALSE};
    if (!access.lpSecurityDescriptor) return EACCES;
    HANDLE file = INVALID_HANDLE_VALUE;
    for (int i = 0; i < 16 && file == INVALID_HANDLE_VALUE; ++i) {
        uint64_t nonce;
        if (BCryptGenRandom(NULL, (PUCHAR)&nonce, sizeof nonce, BCRYPT_USE_SYSTEM_PREFERRED_RNG)) return EIO;
        swprintf(name, sizeof name / sizeof *name, L"%ls.slop-in-%016llx.tmp", dir, (unsigned long long)nonce);
        file = CreateFileW(name, GENERIC_READ | GENERIC_WRITE | DELETE, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                           &access, CREATE_NEW, FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_DELETE_ON_CLOSE, NULL);
        if (file == INVALID_HANDLE_VALUE && GetLastError() != ERROR_FILE_EXISTS) break;
    }
    if (file == INVALID_HANDLE_VALUE) return slop_win_error(GetLastError());
    int error = slop_win_write(file, input);
    if (!error && SetFilePointer(file, 0, NULL, FILE_BEGIN)) error = EIO;
    if (!error && !DuplicateHandle(GetCurrentProcess(), file, GetCurrentProcess(), out, GENERIC_READ, TRUE, 0))
        error = slop_win_error(GetLastError());
    CloseHandle(file);
    return error;
}

// Only named pipes support reads that complete later. Both ends exist before
// the command does, and no other process can take part.
static int slop_win_pipe(HANDLE *mine, HANDLE *theirs) {
    uint64_t nonce;
    wchar_t name[64];
    if (BCryptGenRandom(NULL, (PUCHAR)&nonce, sizeof nonce, BCRYPT_USE_SYSTEM_PREFERRED_RNG)) return EIO;
    swprintf(name, 64, L"\\\\.\\pipe\\slop-%lu-%016llx", GetCurrentProcessId(), (unsigned long long)nonce);
    HANDLE pipe = CreateNamedPipeW(name, PIPE_ACCESS_INBOUND | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
                                   PIPE_TYPE_BYTE | PIPE_REJECT_REMOTE_CLIENTS, 1, 65536, 65536, 0, NULL);
    if (pipe == INVALID_HANDLE_VALUE) return slop_win_error(GetLastError());
    *mine = pipe;
    SECURITY_ATTRIBUTES share = {sizeof share, NULL, TRUE};
    pipe = CreateFileW(name, GENERIC_WRITE | FILE_READ_ATTRIBUTES, 0, &share, OPEN_EXISTING, 0, NULL);
    if (pipe == INVALID_HANDLE_VALUE) return slop_win_error(GetLastError());
    *theirs = pipe;
    return 0;
}

static int slop_win_start(SlopChild *child, const wchar_t *program, wchar_t *line, const wchar_t *cwd,
                          wchar_t *env, HANDLE handles[3]) {
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit = {0};
    // A crash must end the command, not wait behind a dialog.
    limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE |
                                             JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION;
    child->job = CreateJobObjectW(NULL, NULL);
    if (!child->job || !SetInformationJobObject(child->job, JobObjectExtendedLimitInformation, &limit, sizeof limit))
        return slop_win_error(GetLastError());
    // The command inherits these three handles and no others.
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 1, 0, &size);
    LPPROC_THREAD_ATTRIBUTE_LIST list = malloc(size);
    if (!list) return ENOMEM;
    if (!InitializeProcThreadAttributeList(list, 1, 0, &size)) { free(list); return EINVAL; }
    STARTUPINFOEXW start = {.StartupInfo = {.cb = sizeof start, .dwFlags = STARTF_USESTDHANDLES,
                            .hStdInput = handles[0], .hStdOutput = handles[1], .hStdError = handles[2]},
                            .lpAttributeList = list};
    PROCESS_INFORMATION made = {0};
    // Without a console of our own, the command must not open a window.
    DWORD flags = CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | EXTENDED_STARTUPINFO_PRESENT |
                  CREATE_NEW_PROCESS_GROUP | (GetConsoleCP() ? 0 : CREATE_NO_WINDOW);
    child->start = sl_monotonic_ms();
    bool ok = UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, handles,
                                        3 * sizeof *handles, NULL, NULL) &&
              CreateProcessW(program, line, NULL, NULL, TRUE, flags, env, cwd, &start.StartupInfo, &made);
    int error = ok ? 0 : slop_win_error(GetLastError());
    if (!ok && GetLastError() == ERROR_BAD_EXE_FORMAT) error = ENOEXEC;
    DeleteProcThreadAttributeList(list);
    free(list);
    if (error) return error;
    child->process = made.hProcess;
    if (!AssignProcessToJobObject(child->job, made.hProcess) ||
        !RegisterWaitForSingleObject(&child->wait, made.hProcess, slop_child_exit, child, INFINITE, WT_EXECUTEONLYONCE) ||
        ResumeThread(made.hThread) == (DWORD)-1) {
        error = slop_win_error(GetLastError());
        // End the wait first, so that no event can name this child later.
        if (child->wait) UnregisterWaitEx(child->wait, INVALID_HANDLE_VALUE);
        child->wait = NULL;
        TerminateProcess(made.hProcess, 1);
    }
    CloseHandle(made.hThread);
    return error;
}

static void slop_free_child(SlopChild *child) {
    if (!child) return;
    HANDLE handles[] = {child->process, child->job, child->pipe[0], child->pipe[1]};
    for (int i = 0; i < 4; ++i) if (handles[i]) CloseHandle(handles[i]);
    free(child->data[0].data);
    free(child->data[1].data);
    free(child);
}

static int slop_launch(SlopChild **out, HANDLE port, Strings args, size_t first, size_t count,
                       Bytes input, size_t timeout, const Bytes *dir) {
    slop_parent_only();
    *out = NULL;
    if (!count || count > 4096 || first > SIZE_MAX - count) return EINVAL;
    Bytes name = sl_text_get(args, first);
    wchar_t *program = NULL, *line = NULL, *cwd = NULL, *env = NULL;
    // Never resolve the program itself against the command's directory.
    if (dir && !(name.len > 2 && name.data[1] == ':' && (name.data[2] == '/' || name.data[2] == '\\'))) return EINVAL;
    HANDLE theirs[3] = {0};
    SlopChild *child = calloc(1, sizeof *child);
    if (!child) return ENOMEM;
    child->port = port;
    child->timeout = timeout;
    int error = slop_win_program(name, &program);
    if (!error) error = slop_win_command(args, first, count, &line);
    if (!error && dir) error = slop_win_child_directory(*dir, &cwd, &env);
    if (!error) error = slop_win_input(input, &theirs[0]);
    for (int i = 0; i < 2 && !error; ++i) {
        error = slop_win_pipe(&child->pipe[i], &theirs[i + 1]);
        if (!error && !CreateIoCompletionPort(child->pipe[i], port, (ULONG_PTR)child, 0))
            error = slop_win_error(GetLastError());
    }
    wchar_t *inherited = !error && !env ? GetEnvironmentStringsW() : NULL;
    if (!error && !env && !inherited) error = ENOMEM;
    if (!error) error = slop_win_start(child, program, line, cwd, env ? env : inherited, theirs);
    if (inherited) FreeEnvironmentStringsW(inherited);
    for (int i = 0; i < 3; ++i) if (theirs[i] && theirs[i] != INVALID_HANDLE_VALUE) CloseHandle(theirs[i]);
    free(program);
    free(line);
    free(cwd);
    free(env);
    if (error) { slop_free_child(child); return error; }
    for (int i = 0; i < 2; ++i) slop_read_pipe(child, i);
    *out = child;
    return 0;
}

// An exit code has 32 bits here, and a status has room for 255. A larger
// code becomes 255, never a remainder that could read as success. Report
// the system's own codes for a crash like the matching signal.
static size_t slop_exit_result(DWORD code) {
    if (code <= 255) return code;
    switch (code) {
    case 0xC0000005: case 0xC00000FD: case 0xC0000006: return SLOP_SIGNAL + 11;
    case 0xC000001D: case 0xC0000096: return SLOP_SIGNAL + 4;
    case 0xC0000094: case 0xC0000095: return SLOP_SIGNAL + 8;
    case 0xC0000409: case 0xC0000374: return SLOP_SIGNAL + 6;
    case 0xC000013A: return SLOP_SIGNAL + 2;
    case 0x80000003: return SLOP_SIGNAL + 5;
    default: return 255;
    }
}

// Wait for the events that still refer to this child. It has stopped, or the
// caller has no more use for its output. Other children keep their events.
static void slop_settle(SlopChild *child) {
    for (int i = 0; i < 2; ++i) if (child->reading[i]) CancelIoEx(child->pipe[i], &child->io[i]);
    while (child->reading[0] || child->reading[1] || !child->exited) {
        slop_pump(child->port, INFINITE);
        for (int i = 0; i < 2; ++i) if (child->reading[i]) CancelIoEx(child->pipe[i], &child->io[i]);
    }
    if (child->wait) UnregisterWaitEx(child->wait, INVALID_HANDLE_VALUE);
    child->wait = NULL;
    for (int i = 0; i < 2; ++i) slop_close_pipe(child, i);
}

// Stop the command and everything it started.
static void slop_stop_child(SlopChild *child, size_t result) {
    TerminateJobObject(child->job, 1);
    size_t kept[] = {child->data[0].len, child->data[1].len};
    slop_settle(child);
    for (int i = 0; i < 2; ++i) if (child->data[i].len > kept[i]) child->data[i].len = kept[i];
    child->result = result;
}

static bool slop_pipe_empty(SlopChild *child, int i) {
    return !child->pipe[i] || (child->reading[i] && !HasOverlappedIoCompleted(&child->io[i]));
}

// The command itself has exited. Read what its pipes hold now, but do not
// wait for a process that it left behind and that could write forever.
static void slop_drain_rest(SlopChild *child) {
    size_t end[2];
    for (int i = 0; i < 2; ++i) {
        DWORD held = 0;
        if (child->pipe[i]) PeekNamedPipe(child->pipe[i], NULL, 0, NULL, &held, NULL);
        end[i] = child->data[i].len + held + (child->reading[i] && HasOverlappedIoCompleted(&child->io[i]) ?
                                              (size_t)child->io[i].InternalHigh : 0);
    }
    for (;;) {
        bool done = true;
        for (int i = 0; i < 2; ++i) if (!slop_pipe_empty(child, i) && child->data[i].len < end[i]) done = false;
        if (done || child->issue || !slop_pump(child->port, 1000)) return;
    }
}

// Collect a command that has ended or must end. A job in a pool may leave a
// process behind when it exits by itself. Otherwise the whole tree stops.
static bool slop_child_ready(SlopChild *child, size_t *delay, bool pooled) {
    if (child->issue) {
        slop_stop_child(child, child->issue);
        return true;
    }
    if (child->exited) {
        DWORD code = 1;
        bool known = GetExitCodeProcess(child->process, &code);
        if (!pooled) TerminateJobObject(child->job, 1);
        slop_drain_rest(child);
        if (child->issue || !known) {
            slop_stop_child(child, child->issue ? child->issue : SLOP_CAPTURE + EIO);
            return true;
        }
        if (pooled) {
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION limit = {0};
            SetInformationJobObject(child->job, JobObjectExtendedLimitInformation, &limit, sizeof limit);
        }
        size_t kept[] = {child->data[0].len, child->data[1].len};
        slop_settle(child);
        for (int i = 0; i < 2; ++i) if (child->data[i].len > kept[i]) child->data[i].len = kept[i];
        child->result = slop_exit_result(code);
        return true;
    }
    if (child->timeout) {
        size_t elapsed = sl_monotonic_ms() - child->start;
        if (elapsed >= child->timeout) {
            slop_stop_child(child, SLOP_TIMEOUT);
            return true;
        }
        if (child->timeout - elapsed < *delay) *delay = child->timeout - elapsed;
    }
    return false;
}

static void slop_collect(SlopChild *child, Buffer output, Buffer errors) {
    for (int i = 0; child && i < 2; ++i) {
        Buffer dst = i ? errors : output;
        if (!dst) continue;
        free(dst->data);
        dst->data = child->data[i].data;
        dst->len = child->data[i].len;
        dst->cap = child->data[i].cap;
        child->data[i] = (struct SlBuffer){0};
    }
    slop_free_child(child);
}

// Handle events without waiting, but let the caller check its clocks even
// while some command writes without a pause.
static bool slop_pump_ready(HANDLE port) {
    int i = 0;
    while (i < 256 && slop_pump(port, 0)) ++i;
    return i != 0;
}

static void slop_await(HANDLE port, SlopChild **jobs, size_t count, size_t *elapsed) {
    bool done[SLOP_JOB_LIMIT] = {false};
    for (;;) {
        size_t delay = 60000, left = 0;
        bool busy = slop_pump_ready(port);
        for (size_t i = 0; i < count; ++i) {
            if (!jobs[i] || done[i]) continue;
            if (slop_child_ready(jobs[i], &delay, false)) {
                if (elapsed) elapsed[i] = sl_monotonic_ms() - jobs[i]->start;
                done[i] = true;
            } else ++left;
        }
        if (!left) return;
        if (!busy) slop_pump(port, (DWORD)delay);
    }
}

static int slop_watch(HANDLE *port) {
    slop_parent_only();
    if (slop_watching) return EBUSY;
    *port = CreateIoCompletionPort(INVALID_HANDLE_VALUE, NULL, 0, 1);
    if (!*port) return slop_win_error(GetLastError());
    slop_watching = true;
    return 0;
}

static void slop_unwatch(HANDLE port) {
    CloseHandle(port);
    slop_watching = false;
}

static inline size_t slop_capture_command(const Bytes *dir, Strings args, size_t count,
                                          Bytes input, Buffer output, Buffer errors, size_t timeout) {
    if (output == errors) return SLOP_LAUNCH + EINVAL;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    HANDLE port;
    int error = slop_watch(&port);
    if (error) return SLOP_LAUNCH + (size_t)error;
    SlopChild *child;
    size_t result;
    error = slop_launch(&child, port, args, 0, count, input, timeout, dir);
    if (error) result = SLOP_LAUNCH + (size_t)error;
    else {
        slop_await(port, &child, 1, NULL);
        result = child->result;
        slop_collect(child, output, errors);
    }
    slop_unwatch(port);
    return result;
}

static inline size_t sl_0N_proc_capture_for(Strings args, size_t count, Bytes input,
                                          Buffer output, Buffer errors, size_t timeout) {
    return slop_capture_command(NULL, args, count, input, output, errors, timeout);
}

static inline size_t sl_0N_proc_capture(Strings args, size_t count, Bytes input,
                                      Buffer output, Buffer errors) {
    return sl_0N_proc_capture_for(args, count, input, output, errors, 0);
}

static inline size_t sl_0N_proc_capture_in(Bytes dir, Strings args, size_t count, Bytes input,
                                         Buffer output, Buffer errors, size_t timeout) {
    return slop_capture_command(&dir, args, count, input, output, errors, timeout);
}

static inline size_t sl_0N_proc_batch_in(Strings args, Words ends, Strings feeds,
                                       Words selected, Strings dirs, size_t timeout,
                                       Words results, Strings output, Strings errors) {
    size_t count = ends->len;
    if (count > SLOP_JOB_LIMIT || ends == results || output == errors ||
        args == output || args == errors || feeds == output || feeds == errors ||
        (selected && (selected->len != count || selected == results ||
                      dirs == output || dirs == errors))) return EINVAL;
    for (size_t i = 0; i < count; ++i)
        if ((i && ends->data[i] < ends->data[i-1]) || (selected && selected->data[i] > 1)) return EINVAL;
    HANDLE port;
    int error = slop_watch(&port);
    if (error) return (size_t)error;
    SlopChild *jobs[SLOP_JOB_LIMIT] = {0};
    size_t elapsed[SLOP_JOB_LIMIT] = {0}, status[SLOP_JOB_LIMIT], first = 0;
    for (size_t i = 0; i < count; ++i) {
        size_t end = ends->data[i];
        bool change = selected && selected->data[i];
        Bytes dir = change ? sl_text_get(dirs, i) : (Bytes){0};
        error = slop_launch(&jobs[i], port, args, first, end - first, sl_text_get(feeds, i), timeout,
                            change ? &dir : NULL);
        status[i] = SLOP_LAUNCH + (size_t)error;
        first = end;
    }
    slop_await(port, jobs, count, elapsed);
    slop_unwatch(port);
    results->len = 0;
    for (size_t i = 0; i < count; ++i) {
        SlopChild *job = jobs[i];
        sl_word_push(results, job ? job->result : status[i]);
        sl_word_push(results, elapsed[i]);
        sl_text_set(output, i, job ? (Bytes){job->data[0].data, job->data[0].len} : (Bytes){0});
        sl_text_set(errors, i, job ? (Bytes){job->data[1].data, job->data[1].len} : (Bytes){0});
        slop_free_child(job);
    }
    return 0;
}

static inline size_t sl_0N_proc_batch(Strings args, Words ends, Strings feeds, size_t timeout,
                                    Words results, Strings output, Strings errors) {
    return sl_0N_proc_batch_in(args, ends, feeds, NULL, NULL, timeout, results, output, errors);
}

// The pool follows process_pool.h. A finished job keeps its slot until the
// caller has collected its completion.
typedef struct {
    SlopChild *child;
    size_t id, elapsed, result;
    bool occupied, finished;
} SlopSlot;

typedef struct {
    SlopExternalBytes resource;
    SlopArena *owner;
    Words key;
    HANDLE port;
    size_t limit, first, count;
    size_t ready[SLOP_JOB_LIMIT];
    SlopSlot slots[];
} SlopPool;

static SlopPool *slop_pool;

static inline void slop_pool_release(uint8_t *data, size_t ignored) {
    (void)ignored;
    SlopPool *pool = (SlopPool *)(void *)data;
    slop_pool = NULL;
    for (size_t i = 0; i < pool->limit; ++i) {
        SlopSlot *slot = pool->slots + i;
        // A job that exited by itself may leave a process behind, here too.
        size_t delay = 0;
        if (slot->child && !slot->finished) {
            slop_pump_ready(pool->port);
            if (!slot->child->exited || !slop_child_ready(slot->child, &delay, true))
                slop_stop_child(slot->child, SLOP_CAPTURE + ECANCELED);
        }
        slop_free_child(slot->child);
    }
    slop_unwatch(pool->port);
}

static inline size_t sl_0N_proc_pool_close(Words key) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    SlopExternalBytes **item = &pool->owner->external;
    while (*item != &pool->resource) item = &(*item)->next;
    *item = pool->resource.next;
    slop_pool_release((uint8_t *)pool, 0);
    free(pool);
    return 0;
}

static inline size_t sl_0N_proc_pool_open(Words key, size_t limit) {
    if (!limit || limit > SLOP_JOB_LIMIT) return EINVAL;
    if (slop_pool) return EBUSY;
    slop_init_collections();
    SlopPool *pool = calloc(1, sizeof *pool + limit * sizeof(SlopSlot));
    if (!pool) return ENOMEM;
    int error = slop_watch(&pool->port);
    if (error) { free(pool); return (size_t)error; }
    pool->owner = slop_current_arena;
    pool->key = key;
    pool->limit = limit;
    pool->resource = (SlopExternalBytes){
        pool->owner->external, (uint8_t *)pool, 0, slop_pool_release
    };
    pool->owner->external = &pool->resource;
    slop_pool = pool;
    return 0;
}

static inline void slop_pool_completed(SlopPool *pool, size_t i) {
    SlopSlot *slot = pool->slots + i;
    slot->finished = true;
    if (slot->child) {
        slot->elapsed = sl_monotonic_ms() - slot->child->start;
        slot->result = slot->child->result;
    }
    pool->ready[(pool->first + pool->count) % pool->limit] = i;
    ++pool->count;
}

static inline size_t sl_0N_proc_pool_submit(Words key, size_t id, Strings args, size_t count,
                                          Bytes input, size_t timeout) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    size_t index = pool->limit;
    for (size_t i = 0; i < pool->limit; ++i) {
        if (!pool->slots[i].occupied) index = i;
        else if (pool->slots[i].id == id) return EEXIST;
    }
    if (index == pool->limit) return EAGAIN;
    SlopSlot *slot = pool->slots + index;
    *slot = (SlopSlot){.id = id, .occupied = true};
    int error = slop_launch(&slot->child, pool->port, args, 0, count, input, timeout, NULL);
    if (error) {
        slot->result = SLOP_LAUNCH + (size_t)error;
        slop_pool_completed(pool, index);
    }
    return 0;
}

static inline size_t sl_0N_proc_pool_cancel(Words key, size_t id) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    for (size_t i = 0; i < pool->limit; ++i) {
        SlopSlot *slot = pool->slots + i;
        if (!slot->occupied || slot->id != id) continue;
        if (!slot->finished) {
            size_t delay = 0;
            slop_pump_ready(pool->port);
            if (!slop_child_ready(slot->child, &delay, true)) slop_stop_child(slot->child, SLOP_KILLED);
            slop_pool_completed(pool, i);
        }
        return 0;
    }
    return ENOENT;
}

enum { SLOP_POOL_IDLE, SLOP_POOL_DONE, SLOP_POOL_DATA, SLOP_POOL_EOF };

// Ordinary pipes and consoles cannot report to the port. Ask whether a read
// would return at once. 1 if so, 0 if not and -1 for a closed input.
static inline int slop_win_input_ready(void) {
    HANDLE input = (HANDLE)_get_osfhandle(STDIN_FILENO);
    if (input == INVALID_HANDLE_VALUE || (intptr_t)input == -2) return -1;
    DWORD kind = GetFileType(input), held = 0;
    if (kind == FILE_TYPE_UNKNOWN) return -1;
    // A broken pipe is at its end, which a read reports.
    if (kind == FILE_TYPE_PIPE) return !PeekNamedPipe(input, NULL, 0, NULL, &held, NULL) || held;
    if (kind == FILE_TYPE_CHAR && GetConsoleMode(input, &held)) return WaitForSingleObject(input, 0) == WAIT_OBJECT_0;
    return 1;
}

static inline size_t sl_0N_proc_pool_wait(Words key, size_t request, bool block, Words result,
                                        Buffer output, Buffer errors) {
    SlopPool *pool = slop_pool;
    if (!pool || pool->key != key) return EBADF;
    if (result == key || output == errors) return EINVAL;
    result->len = 0;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    if (request > 65536) request = 65536;
    for (size_t idle = 1;;) {
        size_t delay = 60000, active = 0;
        bool busy = slop_pump_ready(pool->port);
        for (size_t i = 0; i < pool->limit; ++i) {
            SlopSlot *slot = pool->slots + i;
            if (!slot->occupied || slot->finished) continue;
            if (slop_child_ready(slot->child, &delay, true)) slop_pool_completed(pool, i);
            else ++active;
        }
        if (pool->count) {
            SlopSlot *slot = pool->slots + pool->ready[pool->first];
            pool->first = (pool->first + 1) % pool->limit;
            --pool->count;
            sl_word_push(result, SLOP_POOL_DONE);
            sl_word_push(result, slot->id);
            sl_word_push(result, slot->result);
            sl_word_push(result, slot->elapsed);
            slop_collect(slot->child, output, errors);
            *slot = (SlopSlot){0};
            return 0;
        }
        if (!block || (!active && !request)) {
            sl_word_push(result, SLOP_POOL_IDLE);
            return 0;
        }
        if (request) {
            if (slop_stdin_finished()) {
                sl_word_push(result, SLOP_POOL_EOF);
                return 0;
            }
            int ready = slop_win_input_ready();
            if (ready < 0) return EBADF;
            if (ready) {
                if (output->cap < request)
                    output->data = slop_grow_array(output->data, &output->cap, request, 1);
                int bytes = _read(STDIN_FILENO, output->data, (unsigned)request);
                if (bytes < 0) return (size_t)errno;
                output->len = (size_t)bytes;
                if (!bytes) slop_stdin_eof = true;
                sl_word_push(result, bytes ? SLOP_POOL_DATA : SLOP_POOL_EOF);
                return 0;
            }
            if (idle < delay) delay = idle;
            if (idle < 10) ++idle;
        }
        if (!busy) slop_pump(pool->port, (DWORD)delay);
    }
}
#endif
