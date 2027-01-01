#ifndef SLOP_WIN32_H
#define SLOP_WIN32_H

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#if !defined(_WIN32_WINNT) || _WIN32_WINNT < 0x0602
#undef _WIN32_WINNT
#define _WIN32_WINNT 0x0602
#endif
#include <windows.h>
#include <shellapi.h>
#include <winternl.h>
#include <errno.h>
#include <fcntl.h>
#include <io.h>
#include <limits.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wchar.h>

// Never substitute a replacement character in a file name. Two different
// inputs must not name the same file because a conversion dropped bytes.
static inline wchar_t *slop_win_wide(Bytes text) {
    if (text.len > INT_MAX) { errno = EOVERFLOW; return NULL; }
    if (!text.len || sl_contains(text, 0)) { errno = EINVAL; return NULL; }
    const char *data = (const char *)text.data;
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, data, (int)text.len, NULL, 0);
    if (!n) { errno = EILSEQ; return NULL; }
    if ((size_t)n >= PTRDIFF_MAX / sizeof(wchar_t)) { errno = EOVERFLOW; return NULL; }
    wchar_t *out = malloc(((size_t)n + 1) * sizeof *out);
    if (!out) { errno = ENOMEM; return NULL; }
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, data, (int)text.len, out, n) != n) {
        free(out);
        errno = EILSEQ;
        return NULL;
    }
    out[n] = 0;
    return out;
}

static inline char *slop_win_utf8(const wchar_t *text, bool path) {
    int n = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text, -1, NULL, 0, NULL, NULL);
    if (!n) { errno = EILSEQ; return NULL; }
    char *out = malloc((size_t)n);
    if (!out) { errno = ENOMEM; return NULL; }
    if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, text, -1, out, n, NULL, NULL) != n) {
        free(out);
        errno = EILSEQ;
        return NULL;
    }
    if (path) for (char *p = out; *p; ++p) if (*p == '\\') *p = '/';
    return out;
}

// All generated programs enter through main. The narrow CRT arguments
// may already have lost characters, so recover the wide command line.
static inline void slop_win32_init(int *argc, char ***argv, bool compiler) {
    for (int fd = 0; fd < 3; ++fd)
        if (_get_osfhandle(fd) >= 0) require(_setmode(fd, _O_BINARY) != -1, "cannot set binary I/O");
    wchar_t **wide = CommandLineToArgvW(GetCommandLineW(), argc);
    require(wide != NULL, "cannot read command line");
    char **args = calloc((size_t)*argc + 1, sizeof *args);
    require(args != NULL, "out of memory");
    // The compiler splits the entry path on '/'. All program arguments
    // and raw Focus edit operands must retain their literal backslashes.
    int raw = 0;
    bool file = false;
    for (int i = 0; i < *argc; ++i) {
        args[i] = slop_win_utf8(wide[i], file);
        require(args[i] != NULL, "cannot convert command line to UTF-8");
        if (!compiler || !i) continue;
        if (raw) { --raw; continue; }
        file = !strcmp(args[i], "--file");
        if (!strcmp(args[i], "--body")) raw = 1;
        if (!strcmp(args[i], "--replace")) raw = 2;
        if (!strcmp(args[i], "--range")) raw = 3;
    }
    LocalFree(wide);
    *argv = args; // Borrowed by arg() for the life of the process.
}

static void slop_release_input(uint8_t *data, size_t mapping) {
    (void)mapping;
    free(data);
}

#endif
