// Windows entry point. All programs have explicit paths. Only argv data, never
// a shell command, crosses the boundary between Slop and a child process.
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0a00
#include <windows.h>
#include <shellapi.h>
#include <sddl.h>
#include <bcrypt.h>
#include <fcntl.h>
#include <io.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define COUNT(a) (sizeof(a) / sizeof(*(a)))
#define EQ(a, b) (wcscmp((a), L##b) == 0)
#define VERSION "slop 0.5.4"
#define MAX_LINE 32767
#define CAPTURE_LIMIT (16u << 20)

typedef const wchar_t *Str;
static Str root, launcher, compiler, kernel;
static HANDLE null_file;
static volatile LONG interrupted;
static Str temporary;

static _Noreturn void fail(const char *message) {
    fprintf(stderr, "slop: %s\n", message);
    exit(2);
}

static void *allocate(size_t count, size_t size) {
    void *p = calloc(count, size);
    if (!p) fail("out of memory");
    return p;
}

static wchar_t *join(Str dir, Str name) {
    wchar_t *s = allocate(wcslen(dir) + wcslen(name) + 2, sizeof *s);
    return wcscat(wcscat(wcscpy(s, dir), L"\\"), name);
}

static bool drive(Str path) {
    return path && ((path[0] >= L'A' && path[0] <= L'Z') || (path[0] >= L'a' && path[0] <= L'z'))
        && path[1] == L':' && (path[2] == L'\\' || path[2] == L'/');
}

static wchar_t *absolute(Str path) {
    if (!wcsncmp(path, L"\\\\?\\", 4)) path += 4;
    DWORD n = GetFullPathNameW(path, 0, NULL, NULL);
    if (!n) fail("cannot resolve path");
    wchar_t *buf = allocate(n, sizeof *buf);
    DWORD used = GetFullPathNameW(path, n, buf, NULL);
    if (!used || used >= n || !drive(buf) || wcschr(buf + 2, L':'))
        fail("expected a local Windows path");
    return buf;
}

// Keep these handles until exit. No FILE_SHARE_DELETE means a checked
// directory cannot be renamed to substitute a junction further down the walk.
static HANDLE pin(Str path, bool directory, bool optional) {
    wchar_t *full = absolute(path);
    wchar_t *long_path = join(L"\\\\?", full);
    free(full);
    HANDLE file = INVALID_HANDLE_VALUE;
    for (wchar_t *p = long_path + 7; ; p++) {
        if (*p && *p != L'\\') continue;
        bool parent = *p != 0, folder = parent || directory;
        if (p == long_path + 7 || p[-1] == L' ' || p[-1] == L'.') fail("invalid path component");
        *p = 0;
        file = CreateFileW(long_path, folder ? FILE_READ_ATTRIBUTES : GENERIC_READ,
                           FILE_SHARE_READ | (folder ? FILE_SHARE_WRITE : 0), NULL, OPEN_EXISTING,
                           FILE_FLAG_OPEN_REPARSE_POINT | (folder ? FILE_FLAG_BACKUP_SEMANTICS : 0), NULL);
        if (file == INVALID_HANDLE_VALUE) {
            DWORD error = GetLastError();
            if (optional && (error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND)) break;
            fail("cannot open a required file or tool");
        }
        BY_HANDLE_FILE_INFORMATION info;
        if (GetFileType(file) != FILE_TYPE_DISK || !GetFileInformationByHandle(file, &info) ||
            (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) ||
            !!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) != folder)
            fail("expected a regular path without reparse points");
        if (!parent) break;
        *p = L'\\';
    }
    free(long_path);
    return file;
}

static Str tool(Str name) {
    Str path = join(join(root, L"build"), name);
    pin(path, false, false);
    return path;
}

static void locate(void) {
    DWORD cap = MAX_PATH;
    wchar_t *path;
    for (;;) {
        path = allocate(cap, sizeof *path);
        DWORD n = GetModuleFileNameW(NULL, path, cap);
        if (!n) fail("cannot locate slop.exe");
        if (n < cap) break;
        free(path);
        if (cap >= 65536) fail("launcher path too long");
        cap *= 2;
    }
    launcher = absolute(path);
    pin(launcher, false, false);
    wchar_t *base = _wcsdup(launcher);
    *wcsrchr(base, L'\\') = 0;
    wchar_t *leaf = wcsrchr(base, L'\\');
    if (leaf && !_wcsicmp(leaf, L"\\bin")) {
        *leaf = 0;
        root = join(base, L"lib\\slop");
    } else {
        if (leaf && !_wcsicmp(leaf, L"\\build")) *leaf = 0;
        root = base;
    }
    pin(root, true, false);
    compiler = join(root, L"build\\slopc.exe");
    kernel = join(root, L"build\\slop-verify.exe");
}

static void put(wchar_t **pos, wchar_t *end, wchar_t c) {
    if (*pos == end) fail("command line too long");
    *(*pos)++ = c;
}

// Always quote. A run of n backslashes becomes 2n before the closing
// quote, 2n+1 before a literal quote, and stays n everywhere else.
static wchar_t *command_line(Str *args) {
    wchar_t *line = allocate(MAX_LINE, sizeof *line), *pos = line, *end = line + MAX_LINE - 1;
    for (; *args; ++args) {
        if (pos != line) put(&pos, end, L' ');
        put(&pos, end, L'"');
        for (Str p = *args;; ++p) {
            size_t n = 0;
            while (*p == L'\\') { ++p; ++n; }
            if (!*p || *p == L'"') n *= 2;
            if (*p == L'"') ++n;
            while (n--) put(&pos, end, L'\\');
            if (!*p) break;
            put(&pos, end, *p);
        }
        put(&pos, end, L'"');
    }
    return line;
}

static BOOL WINAPI cancel(DWORD event) {
    if (event != CTRL_C_EVENT && event != CTRL_BREAK_EVENT) return FALSE;
    InterlockedExchange(&interrupted, 1);
    return TRUE;
}

static HANDLE job(bool bounded) {
    HANDLE handle = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (bounded) {
        limits.BasicLimitInformation.LimitFlags |= JOB_OBJECT_LIMIT_PROCESS_TIME | JOB_OBJECT_LIMIT_PROCESS_MEMORY;
        limits.BasicLimitInformation.PerProcessUserTimeLimit.QuadPart = 300LL * 10000000;
        limits.ProcessMemoryLimit = (SIZE_T)1024 << 20;
    }
    if (!handle || !SetInformationJobObject(handle, JobObjectExtendedLimitInformation, &limits, sizeof limits))
        fail("cannot isolate child processes");
    return handle;
}

static HANDLE spawn(Str *args, HANDLE group, HANDLE input, HANDLE output, HANDLE error) {
    STARTUPINFOEXW si = {0};
    si.StartupInfo.cb = sizeof si;
    si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    HANDLE std[] = {input, output, error}, self = GetCurrentProcess();
    for (size_t i = 0; i < COUNT(std); ++i) {
        if (!std[i] || std[i] == INVALID_HANDLE_VALUE) std[i] = null_file;
        if (!DuplicateHandle(self, std[i], self, &std[i], 0, TRUE, DUPLICATE_SAME_ACCESS))
            fail("cannot duplicate a standard handle");
    }
    si.StartupInfo.hStdInput = std[0];
    si.StartupInfo.hStdOutput = std[1];
    si.StartupInfo.hStdError = std[2];
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(NULL, 1, 0, &size);
    si.lpAttributeList = allocate(size, 1);
    if (!InitializeProcThreadAttributeList(si.lpAttributeList, 1, 0, &size) ||
        !UpdateProcThreadAttribute(si.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                   std, sizeof std, NULL, NULL)) fail("cannot isolate inherited handles");
    PROCESS_INFORMATION pi;
    wchar_t *line = command_line(args);
    Str program = wcslen(args[0]) >= MAX_PATH ? join(L"\\\\?", args[0]) : args[0];
    BOOL ok = CreateProcessW(program, line, NULL, NULL, TRUE,
                             EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED,
                             NULL, NULL, &si.StartupInfo, &pi);
    free(line);
    DeleteProcThreadAttributeList(si.lpAttributeList);
    free(si.lpAttributeList);
    for (size_t i = 0; i < COUNT(std); ++i) CloseHandle(std[i]);
    if (!ok) return NULL;
    if ((group && !AssignProcessToJobObject(group, pi.hProcess)) || ResumeThread(pi.hThread) == (DWORD)-1) {
        TerminateProcess(pi.hProcess, 2);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
        return NULL;
    }
    CloseHandle(pi.hThread);
    return pi.hProcess;
}

static DWORD finish(HANDLE process) {
    DWORD code;
    if (!process || WaitForSingleObject(process, INFINITE) != WAIT_OBJECT_0 ||
        !GetExitCodeProcess(process, &code)) fail("cannot run child process");
    CloseHandle(process);
    return code;
}

static DWORD forward(Str program, Str *prefix, Str *tail) {
    size_t n = 0, m = 0;
    while (prefix && prefix[n]) n++;
    while (tail && tail[m]) m++;
    Str *args = allocate(n + m + 2, sizeof *args);
    args[0] = program;
    if (n) memcpy(args + 1, prefix, n * sizeof *args);
    if (m) memcpy(args + 1 + n, tail, m * sizeof *args);
    HANDLE group = job(false);
    HANDLE process = spawn(args, group, GetStdHandle(STD_INPUT_HANDLE),
                            GetStdHandle(STD_OUTPUT_HANDLE), GetStdHandle(STD_ERROR_HANDLE));
    DWORD result = finish(process);
    CloseHandle(group);
    return result;
}

// Share neither the directory nor the streams with the project. Files inside
// inherit access only for the current user and the system.
static bool remove_tree(Str dir);

static void cleanup(void) {
    if (temporary) remove_tree(temporary);
}

static Str workspace(void) {
    DWORD n = GetTempPathW(0, NULL);
    wchar_t *base = allocate(n + 1, sizeof *base);
    if (!n || !GetTempPathW(n + 1, base) || !drive(base)) fail("no absolute temporary directory");
    size_t len = wcslen(base);
    if (len > 3 && base[len-1] == L'\\') base[len-1] = 0;
    pin(base, true, false);
    BYTE random[16];
    wchar_t name[48] = L".slop-";
    if (BCryptGenRandom(NULL, random, sizeof random, BCRYPT_USE_SYSTEM_PREFERRED_RNG))
        fail("cannot choose a temporary directory");
    for (size_t i = 0; i < sizeof random; i++) swprintf(name + 6 + 2*i, 3, L"%02x", (unsigned)random[i]);
    Str path = join(base, name);
    HANDLE token;
    DWORD bytes = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token)) fail("cannot identify current user");
    GetTokenInformation(token, TokenUser, NULL, 0, &bytes);
    TOKEN_USER *user = allocate(bytes, 1);
    wchar_t *sid;
    if (!GetTokenInformation(token, TokenUser, user, bytes, &bytes) ||
        !ConvertSidToStringSidW(user->User.Sid, &sid)) fail("cannot read current user");
    CloseHandle(token);
    wchar_t *acl = allocate(wcslen(sid) + 64, sizeof *acl);
    wcscat(wcscat(wcscpy(acl, L"D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;"), sid), L")");
    SECURITY_ATTRIBUTES sa = {sizeof sa, NULL, FALSE};
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(acl, SDDL_REVISION_1, &sa.lpSecurityDescriptor, NULL) ||
        !CreateDirectoryW(path, &sa)) fail("cannot create a private temporary directory");
    LocalFree(sa.lpSecurityDescriptor);
    LocalFree(sid);
    free(acl);
    free(user);
    temporary = path;
    return temporary;
}

static bool remove_tree(Str dir) {
    WIN32_FIND_DATAW file;
    wchar_t *mask = join(dir, L"*");
    HANDLE list = FindFirstFileW(mask, &file);
    free(mask);
    if (list != INVALID_HANDLE_VALUE) {
        do {
            if (EQ(file.cFileName, ".") || EQ(file.cFileName, "..")) continue;
            wchar_t *path = join(dir, file.cFileName);
            if (!(file.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) DeleteFileW(path);
            else if (file.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) RemoveDirectoryW(path);
            else remove_tree(path);
            free(path);
        } while (FindNextFileW(list, &file));
        FindClose(list);
    }
    return RemoveDirectoryW(dir);
}

typedef struct {
    HANDLE read, write;
    char *data;
    size_t len;
} Pipe;

static Pipe channel(void) {
    Pipe p = {0};
    if (!CreatePipe(&p.read, &p.write, NULL, 0)) fail("cannot open child pipe");
    p.data = allocate(1, 1);
    return p;
}

static bool drain(Pipe *p, bool *progress) {
    DWORD available = 0, n;
    if (!PeekNamedPipe(p->read, NULL, 0, NULL, &available, NULL)) {
        if (GetLastError() != ERROR_BROKEN_PIPE) return false;
        CloseHandle(p->read);
        p->read = NULL;
        return true;
    }
    if (!available) return true;
    if (available > CAPTURE_LIMIT - p->len) return false;
    char *next = realloc(p->data, p->len + available + 1);
    if (!next) return false;
    p->data = next;
    if (!ReadFile(p->read, p->data + p->len, available, &n, NULL) || !n) return false;
    p->len += n;
    p->data[p->len] = 0;
    *progress = true;
    return true;
}

typedef struct {
    Pipe output, error, diagnostic;
    DWORD compiler_status, status;
} Reply;

// Drain both diagnostics and the verifier's answer while slopc writes the
// proof unit straight into the verifier's stdin. The parent has no write end.
static bool capture(Str *encode, Str *verify, Reply *r) {
    HANDLE group = job(true);
    Pipe unit = {0};
    HANDLE source = NULL, verifier;
    r->output = channel();
    r->error = channel();
    if (encode) {
        unit = channel();
        r->diagnostic = channel();
        source = spawn(encode, group, null_file, unit.write, r->diagnostic.write);
        CloseHandle(unit.write);
        CloseHandle(r->diagnostic.write);
    }
    verifier = spawn(verify, group, encode ? unit.read : null_file, r->output.write, r->error.write);
    if (encode) CloseHandle(unit.read);
    CloseHandle(r->output.write);
    CloseHandle(r->error.write);
    bool ok = verifier && (!encode || source);
    ULONGLONG deadline = GetTickCount64() + 3600000;
    while (ok) {
        bool progress = false;
        Pipe *pipes[] = {&r->output, &r->error, &r->diagnostic};
        for (size_t i = 0; i < COUNT(pipes); i++)
            if (pipes[i]->read && !drain(pipes[i], &progress)) ok = false;
        if (interrupted || GetTickCount64() >= deadline) ok = false;
        if (!r->output.read && !r->error.read && !r->diagnostic.read &&
            WaitForSingleObject(verifier, 0) == WAIT_OBJECT_0 &&
            (!source || WaitForSingleObject(source, 0) == WAIT_OBJECT_0)) break;
        if (!progress) Sleep(1);
    }
    if (!ok) TerminateJobObject(group, 2);
    if (source) r->compiler_status = finish(source);
    if (verifier) r->status = finish(verifier);
    CloseHandle(group);
    return ok;
}

static bool exact(Pipe p, const char *expected) {
    return p.len == strlen(expected) && !memcmp(p.data, expected, p.len);
}

static bool report(Pipe p) {
    if (!p.len || p.data[p.len-1] != '\n' ||
        !MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, p.data, (int)p.len, NULL, 0)) return false;
    for (size_t i = 0; i < p.len; ++i) {
        unsigned char c = p.data[i];
        if ((c < 32 && c != '\n') || c == 127) return false;
    }
    const char *line = p.data;
    while (!strncmp(line, "WARNING ", 8)) line = strchr(line, '\n') + 1;
    if (strncmp(line, "Verified ", 9)) return false;
    const char suffix[] = " for wasm32-wasi, where usize has 32 bits\nsha256 ";
    const char *end = strchr(line, '\n');
    size_t width = (size_t)(strchr(suffix, '\n') - suffix);
    if ((size_t)(end - line) < 9 + width || strncmp(end - width, suffix, sizeof suffix - 1)) return false;
    const char *hash = end - width + sizeof suffix - 1;
    return strspn(hash, "0123456789abcdef") == 64 && hash[64] == '\n';
}

static _Noreturn void rejected(Pipe p, DWORD status, const char *message) {
    if (p.len) fwrite(p.data, 1, p.len, stderr);
    else fprintf(stderr, "slop: %s\n", message);
    exit((int)status);
}

static void verify_bundle(Str *args) {
    Str file = NULL;
    size_t count = 0;
    for (Str *p = args; *p; ++p) count++;
    Str *run = allocate(count + 12, sizeof *run);
    size_t n = 11;
    for (Str *p = args; *p; ++p) {
        if (EQ(*p, "--component")) {
            if (!*++p || !**p || **p == L'-') fail("expected a library after --component");
            Str path = absolute(*p);
            for (size_t i = 12; i < n; i += 2)
                if (!_wcsicmp(run[i], path)) fail("supply each --component path once");
            run[n++] = L"--component";
            run[n++] = path;
        } else if (EQ(*p, "--json") || EQ(*p, "--expect") || EQ(*p, "--max-memory") ||
                   EQ(*p, "--max-seconds") || !wcsncmp(*p, L"--expect=", 9) ||
                   !wcsncmp(*p, L"--max-memory=", 13) || !wcsncmp(*p, L"--max-seconds=", 14)) {
            return;
        } else if (file || **p == L'-' || !**p) fail("usage: slop verify LIBRARY.wasm [--component FILE ...]");
        else file = *p;
    }
    if (!file) fail("expected a library to verify");
    pin(compiler, false, false);
    pin(kernel, false, false);
    pin(file, false, false);
    for (size_t i = 12; i < n; i += 2) pin(run[i], false, false);
    Str folder = workspace();
    Str fixed[] = {kernel, L"--verify-bundle", file, L"--work-dir", folder,
                   L"--project", root, L"--slopc", compiler, L"--display-name", file};
    memcpy(run, fixed, sizeof fixed);
    Reply r = {0};
    bool ok = capture(NULL, run, &r);
    if (!remove_tree(folder)) fail("cannot remove the verification workspace");
    temporary = NULL;
    if (!ok) fail("could not finish the bounded library check");
    if (r.status == 2 && !r.output.len && exact(r.error, "unsupported_native_verify\n")) return;
    if (r.status) rejected(r.error, r.status, "slop-verify rejected the library");
    if (r.error.len || !report(r.output)) rejected(r.error, 1, "slop-verify returned an unexpected response");
    if (fwrite(r.output.data, 1, r.output.len, stdout) != r.output.len) fail("cannot write report");
    exit(0);
}

static bool effect_header(Pipe p) {
    if (!p.len || memchr(p.data, 0, p.len) || p.data[0] != '{' ||
        p.data[p.len-1] != '\n' || memchr(p.data, '\n', p.len-1)) return false;
    return strstr(p.data, "\"message\":\"opaque records are outside the proof profile\"") ||
        strstr(p.data, "\"message\":\"proof modules support functions, records, tagged unions and static function types\"") ||
        strstr(p.data, "\"message\":\"a generic proof needs an ensures clause\"");
}

static void check_proof(Str *args) {
    Str file = NULL, proof = NULL, library = NULL, imports = NULL, standard = NULL;
    bool verify = false;
    for (Str *p = args; *p; ++p) {
        Str *dest;
        if (EQ(*p, "--verify") && !verify) { verify = true; continue; }
        if (EQ(*p, "--library")) dest = &library;
        else if (EQ(*p, "--root")) dest = &imports;
        else if (EQ(*p, "--std-root")) dest = &standard;
        else if (EQ(*p, "--proof")) dest = &proof;
        else if (**p == L'-') return; // The full parser handles Python-only options.
        else {
            if (file || !**p) fail("expected one input file");
            file = *p;
            continue;
        }
        if (*dest || !*++p || !**p || **p == L'-') fail("invalid or repeated check option");
        *dest = *p;
    }
    if (!proof) return;
    if (!file || (library && EQ(library, "main"))) fail("invalid source or library name");
    pin(compiler, false, false);
    pin(kernel, false, false);
    pin(file, false, false);
    pin(proof, false, false);
    Str encode[14] = {compiler, L"--project", root, L"--focus", library ? library : L"main",
                      L"--json", L"--file", file};
    size_t n = 8;
    if (imports) { encode[n++] = L"--root"; encode[n++] = imports; }
    if (standard) { encode[n++] = L"--std-root"; encode[n++] = standard; }
    encode[n] = library ? L"--proof-library" : L"--proof-unit";
    Str check[] = {kernel, L"--target", L"native", L"--verify-unit", L"-", proof, NULL};
    Reply r = {0};
    if (!capture(encode, check, &r)) fail("could not finish the bounded source check");
    if (!library && r.compiler_status == 1 && effect_header(r.diagnostic)) return;
    if (r.compiler_status || r.diagnostic.len)
        rejected(r.diagnostic, r.compiler_status ? r.compiler_status : 1, "slopc could not encode the source");
    if (r.status == 2 && !r.output.len && exact(r.error, "unsupported_native_encode\n")) return;
    if (r.status) {
        if (r.error.len) fputs("slop: slop-verify rejected the proof: ", stderr);
        rejected(r.error, r.status, "slop-verify rejected the proof");
    }
    const char tail[] = " accepted, 0 rejected\n";
    size_t digits = strspn(r.output.data, "0123456789");
    if (r.error.len || !digits || r.output.data[0] == '0' || r.output.len != digits + sizeof tail - 1 ||
        memcmp(r.output.data + digits, tail, sizeof tail - 1))
        rejected(r.error, 1, "slop-verify returned an unexpected response");
    r.output.data[digits] = 0;
    printf("verified source\nReplayed %s source question%s\n", r.output.data, !strcmp(r.output.data, "1") ? "" : "s");
    exit(0);
}

static void set(Str name, Str value) {
    if (!SetEnvironmentVariableW(name, value) && (value || GetLastError() != ERROR_ENVVAR_NOT_FOUND))
        fail("cannot prepare child environment");
}

static wchar_t *variable(Str name) {
    DWORD len = GetEnvironmentVariableW(name, NULL, 0);
    wchar_t *buf = allocate(len + 1, sizeof *buf);
    if (len) GetEnvironmentVariableW(name, buf, len);
    return buf;
}

static wchar_t *clean_path(void) {
    wchar_t *raw = variable(L"PATH"), *safe = allocate(wcslen(raw) + 1, sizeof *safe);
    set(L"SLOP_WIN_PATH", raw);
    wchar_t *cwd = absolute(L".");
    for (wchar_t *p = raw, *next; p; p = next) {
        next = wcschr(p, L';');
        if (next) *next++ = 0;
        if (!drive(p) || wcschr(p, L'"') || wcschr(p + 2, L':')) continue;
        wchar_t *folder = absolute(p);
        size_t n = wcslen(cwd);
        if (!_wcsnicmp(folder, cwd, n) && (!folder[n] || folder[n] == L'\\')) {
            free(folder);
            continue;
        }
        if (*safe) wcscat(safe, L";");
        wcscat(safe, p);
        free(folder);
    }
    set(L"PATH", safe);
    set(L"NoDefaultCurrentDirectoryInExePath", L"1");
    free(cwd);
    free(raw);
    return safe;
}

static Str find_exe(Str name, Str path) {
    size_t n = wcslen(name);
    if (n < 4 || _wcsicmp(name + n - 4, L".exe")) {
        wchar_t *exe = allocate(n + 5, sizeof *exe);
        name = wcscat(wcscpy(exe, name), L".exe");
    }
    if (drive(name)) return pin(name, false, true) != INVALID_HANDLE_VALUE ? name : NULL;
    if (wcspbrk(name, L"\\/:")) return NULL;
    wchar_t *list = _wcsdup(path);
    for (wchar_t *p = list, *next; p && *p; p = next) {
        next = wcschr(p, L';');
        if (next) *next++ = 0;
        wchar_t *candidate = join(p, name);
        DWORD attrs = GetFileAttributesW(candidate);
        if (attrs != INVALID_FILE_ATTRIBUTES &&
            !(attrs & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT))) {
            pin(candidate, false, false);
            return candidate;
        }
        free(candidate);
    }
    free(list);
    return NULL;
}

static DWORD python(Str name, Str *args) {
    Str path = clean_path(), override = variable(L"PYTHON");
    Str exe = *override ? find_exe(override, path) : find_exe(join(root, L".venv\\Scripts\\python.exe"), path);
    if (!*override && !exe) exe = find_exe(L"python.exe", path);
    if (!*override && !exe) exe = find_exe(L"python3.exe", path);
    if (!*override && !exe) exe = find_exe(L"py.exe", path);
    if (!exe) fail("Slop needs Python 3.12 or later. Set PYTHON to a trusted python.exe.");
    Str leaf = wcsrchr(exe, L'\\');
    bool py = leaf && !_wcsicmp(leaf + 1, L"py.exe");
    set(L"PYTHONUTF8", L"1");
    set(L"PYTHONIOENCODING", L"utf-8");
    set(L"SLOP_LAUNCHER", launcher);
    set(L"SLOP_DOCTOR_PYTHON", exe);
    set(L"SLOPC", compiler);
    set(L"SLOP_VERIFY", kernel);
    pin(compiler, false, true);
    pin(kernel, false, true);
    Str driver = join(root, L"tools\\windows_cli.py");
    pin(driver, false, false);
    Str options[] = {L"-3", L"-I", L"-B", L"-X", L"utf8", driver, name, NULL};
    return forward(exe, options + !py, args);
}

static const char *usage[] = {
    "check FILE [--verify | --partial | --no-verify [--module-proofs LIST]] [--no-z3 | --proof FILE]"
    " [--library NAME | --keep-checks] [--expect DIR | --baseline FILE [--baseline-root DIR]]"
    " [--outcomes[=all]] [--root DIR] [--std-root DIR] [--cache-dir DIR [--cache-stats]] [--json]",
    "run --no-verify FILE [--root DIR] [--std-root DIR] [--stdin-limit BYTES] [--cache-dir DIR [--cache-stats]] [-- ARG ...]",
    "build --no-verify FILE -o EXECUTABLE [--root DIR] [--std-root DIR] [--stdin-limit BYTES] [--cache-dir DIR [--cache-stats]] [--json]",
    "test [--no-verify] [--list] [--suite FILE] [--root DIR] [--std-root DIR] [--built DIR]"
    " [--all] [--timing] [--jobs N] [--timeout MS] [--retry-safe NAME] [--retries N] [NAME ...]",
    "focus NAME [NAME ...] [--file FILE] [--root DIR] [--std-root DIR] [--callers] [--compact] [--json]\n"
    "       slop focus NAME --file FILE [--against REVISION] [--body EXPR | --replace OLD NEW | --patch | --range START END TEXT]"
    " [--preview | --emit-c | --save] [--prove [--no-z3] [--outcomes] | --no-verify] [--json]\n"
    "       slop focus NAME --file FILE --signature SIG [--against REVISION] [--preview | --save] [--json]\n"
    "       slop focus NAME --file FILE --prove --session [--details] [--json]",
    "fmt [--check | --diff] [PATH ...]", "outline < FILE",
    "guide", "doctor [--json]", "cache (status | prune | clear) [--json]", "init [DIR]",
    "pkg (digest DIR | lock NAME DIR [--root DIR | --manifest FILE] | check [DIR])",
    "wasm FILE [--root DIR] [--std-root DIR] [--zig PATH] [--compiler PATH] [--verify | --no-verify]"
    " [--library NAME [--certified [--component FILE ...]]] [--export NAME ...] [--proof FILE | --no-z3]"
    " [--require-code-proof] [--json] [-o FILE | --recheck FILE]",
    "verify LIBRARY.wasm [--expect FILE] [--component FILE ...] [--max-seconds N] [--max-memory MIB] [--json]",
    "certify FILE [--target native|wasm32-wasi] [--library NAME] [--no-z3] [--root DIR] [--std-root DIR] [--json] (-o PROOF | --recheck PROOF)",
    "lib FILE --export NAME (-o LIBRARY | --recheck LIBRARY)  (PE/COFF proofs unavailable)",
    "refs FILE[:LINE[:COLUMN]] [--symbol NAME] [--callers] [--root DIR] [--std-root DIR] [--json]",
    "rename NAME NEW --file FILE [--at LINE:COLUMN] [--root DIR] [--std-root DIR] [--preview] [--against REVISION] [--json]",
    "holes FILE [--root DIR] [--std-root DIR] [--all] [--json]",
    "cover [--suite FILE] [--root DIR] [--std-root DIR] [--jobs N] [--timeout MS] [--file FILE]"
    " [--function NAME] [--variant NAME] [--since REVISION] [--std] [--all] [--check] [--json] [NAME ...]",
    "receipt FILE [--suite FILE] [--root DIR] [--std-root DIR] [--jobs N] [--timeout MS] [--skip proof|tests|inputs] [--json]",
    "changes [BASE [HEAD]] [--strict | --affected] [--entry FILE] [--suite FILE] [--root DIR] [--std-root DIR]"
    " [--jobs N] [--timeout MS] [--json | --markdown]",
    "lsp [--stdio] [--root DIR] [--std-root DIR] [--contracts]", "mcp [--root DIR] [--std-root DIR] [--read-only]",
    "migrate --from X --to Y [--apply | --check] [--allow-dirty] [--rules PATH] [--json] [PATH ...]",
    "fuzz FILE [NAME ...] [--runs N] [--seed N] [--timeout MS] [--input JSON] [--root DIR] [--std-root DIR] [--json]",
    "completions (bash | zsh | fish)", "grep [arguments...]", "fd [arguments...]", "du [arguments...]",
    "jq [arguments...]", "awk [arguments...]", "csv [arguments...]", "diff [arguments...]",
    "parallel [arguments...]", "xargs [arguments...]", "--version"
};

static bool help(Str arg) { return arg && (EQ(arg, "--help") || EQ(arg, "-h")); }

static bool known(Str name, bool print) {
    for (size_t i = 0; i < COUNT(usage); i++) {
        size_t n = strcspn(usage[i], " ");
        if (wcslen(name) != n) continue;
        size_t j = 0;
        while (j < n && name[j] == (wchar_t)usage[i][j]) ++j;
        if (j == n) {
            if (print) printf("usage: slop %s\n", usage[i]);
            return true;
        }
    }
    return false;
}

static DWORD focus(Str *args) {
    Str name = NULL;
    int names = 0, skip = 0;
    bool project = false, file = false, prove = false, edit = false, folder = false;
    Str *position = NULL;
    for (Str *p = args; *p; ++p) {
        if (skip) { --skip; continue; }
        Str s = *p;
        if (EQ(s, "--file")) file = true;
        if (EQ(s, "--root")) folder = true;
        if (EQ(s, "--prove")) prove = true;
        if (EQ(s, "--signature") || EQ(s, "--save")) edit = true;
        if (EQ(s, "--seen") || EQ(s, "--suite") || EQ(s, "--include-seen") || EQ(s, "--no-context")) project = true;
        if (EQ(s, "--proof-library") || EQ(s, "--proof-unit")) fail("invalid focus option");
        if (EQ(s, "--range")) skip = 3;
        else if (EQ(s, "--replace") || EQ(s, "--arm-at")) skip = 2;
        else if (EQ(s, "--file") || EQ(s, "--root") || EQ(s, "--std-root") || EQ(s, "--seen") ||
                 EQ(s, "--suite") || EQ(s, "--body") || EQ(s, "--arm") || EQ(s, "--bind") ||
                 EQ(s, "--add-case") || EQ(s, "--append-main") || EQ(s, "--import") || EQ(s, "--at") ||
                 EQ(s, "--against") || EQ(s, "--target") || EQ(s, "--cache-dir") || EQ(s, "--signature")) skip = 1;
        else if (*s != L'-') { names++; position = p; name = s; }
    }
    if (!names || skip) fail("expected a name and complete focus options");
    if (edit) return python(L"focus_edit", args);
    if (prove) return python(L"focus_proof", args);
    if (project || names > 1 || (folder && !file)) return python(L"focus_names", args);
    if (!file && !folder && !args[1]) {
        Str here = absolute(L".");
        size_t n = wcslen(root);
        if (_wcsnicmp(root, here, n) || (here[n] && here[n] != L'\\')) {
            set(L"SLOP_FOCUS_ELSE", L"yes");
            return python(L"focus_names", args);
        }
    }
    if (position != args) {
        memmove(args + 1, args, (size_t)(position - args) * sizeof *args);
        args[0] = name;
    }
    return forward(tool(L"slopc.exe"), (Str[]){L"--project", root, L"--focus", NULL}, args);
}

int main(void) {
    int argc;
    Str *argv = (Str *)CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv) fail("invalid arguments");
    _setmode(0, _O_BINARY);
    _setmode(1, _O_BINARY);
    _setmode(2, _O_BINARY);
    if (!SetDllDirectoryW(L"") || !SetConsoleCtrlHandler(cancel, TRUE)) fail("cannot initialize launcher");
    null_file = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                            NULL, OPEN_EXISTING, 0, NULL);
    if (null_file == INVALID_HANDLE_VALUE) fail("cannot open NUL");
    if (atexit(cleanup)) fail("cannot arrange workspace cleanup");
    locate();
    if (argc < 2) fail("usage: slop COMMAND [ARGUMENT ...]");
    Str command = argv[1], *args = argv + 2;
    if (help(command) || EQ(command, "help")) {
        puts("Run slop guide for the language, contracts, and examples.\n\nusage: slop COMMAND [ARGUMENT ...]");
        if (*args && EQ(*args, "--all")) {
            for (size_t i = 0; i < COUNT(usage); i++) printf("  slop %s\n", usage[i]);
        } else {
            puts("  init  doctor  check  run  build  test  focus  fmt  outline  changes  guide\n"
                 "  refs  rename  holes  migrate  cover  receipt  fuzz  cache  pkg  certify  lib\n"
                 "  wasm  verify  mcp  lsp  completions  --version\n"
                 "  grep  fd  du  jq  awk  csv  diff  parallel  xargs\n"
                 "Use slop COMMAND --help for one command, or slop --help --all for more.");
        }
        puts("Windows builds need --no-verify. Use slop check to verify the source.");
        return 0;
    }
    if (!known(command, help(*args))) fail("unknown command. Run slop --help.");
    if (help(*args)) return 0;
    if (EQ(command, "--version") && !*args) { puts(VERSION); return 0; }
    if (EQ(command, "guide") && !*args) {
        HANDLE file = pin(join(root, L"design\\short-guide.md"), false, false);
        char data[16384];
        DWORD n;
        do {
            if (!ReadFile(file, data, sizeof data, &n, NULL) || fwrite(data, 1, n, stdout) != n)
                fail("cannot read or write the guide");
        } while (n);
        return 0;
    }
    if (EQ(command, "guide") || EQ(command, "--version")) fail("unexpected argument");
    set(L"SLOP_FOCUS_EXE", compiler);
    if (EQ(command, "outline") || (EQ(command, "fmt") && !*args)) {
        if (*args || _isatty(0)) fail("pipe source into slop fmt or slop outline");
        return forward(tool(EQ(command, "fmt") ? L"slop-fmt.exe" : L"slop-outline.exe"), NULL, args);
    }
    const struct { Str name, exe; } apps[] = {
        {L"grep", L"sgrep.exe"}, {L"fd", L"sfd.exe"}, {L"du", L"sdu.exe"}, {L"jq", L"sjq.exe"},
        {L"awk", L"sawk.exe"}, {L"csv", L"scsv.exe"}, {L"diff", L"sdiff.exe"},
        {L"parallel", L"sparallel.exe"}, {L"xargs", L"sparallel.exe"}
    };
    for (size_t i = 0; i < COUNT(apps); ++i) {
        if (wcscmp(command, apps[i].name)) continue;
        if (EQ(command, "diff")) { pin(compiler, false, true); set(L"SLOPC", compiler); }
        return forward(tool(apps[i].exe), EQ(command, "xargs") ? (Str[]){L"--xargs", NULL} : NULL, args);
    }
    if (EQ(command, "test")) {
        Str runner = tool(L"slop-test.exe"), folder = workspace();
        set(L"SLOP_TEST_WORK", folder);
        set(L"SLOP_TEST_DRIVER", launcher);
        set(L"SLOP_TEST_COMPILER", compiler);
        set(L"SLOP_TEST_TOOLS", NULL);
        DWORD code = forward(runner, NULL, args);
        if (!remove_tree(folder)) fail("cannot clean the test workspace");
        temporary = NULL;
        return code;
    }
    if (EQ(command, "focus")) return focus(args);
    if (EQ(command, "check")) check_proof(args);
    if (EQ(command, "verify")) verify_bundle(args);
    return python(command, args);
}
