#ifndef SLOP_WIN32_DL_H
#define SLOP_WIN32_DL_H

// Optional libraries come from the program's own folder or from System32.
// Never search the working directory or PATH, where anyone who supplies the
// input files could also supply the library.
enum { RTLD_NOW = 2, RTLD_LOCAL = 0 };

static inline void *slop_win_library(const char *const *names) {
    void *lib = NULL;
    DWORD mode = 0;
    // A damaged library is an error for the caller, not a dialog.
    SetThreadErrorMode(SEM_FAILCRITICALERRORS, &mode);
    for (; *names && !lib; ++names) {
        wchar_t wide[64];
        if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, *names, -1, wide, 64)) continue;
        lib = (void *)LoadLibraryExW(wide, NULL, LOAD_LIBRARY_SEARCH_APPLICATION_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    }
    SetThreadErrorMode(mode, NULL);
    return lib;
}

static inline void *dlsym(void *lib, const char *name) {
    FARPROC found = GetProcAddress((HMODULE)lib, name);
    void *address;
    _Static_assert(sizeof found == sizeof address, "unsupported function pointer ABI");
    memcpy(&address, &found, sizeof address);
    return address;
}

static inline int dlclose(void *lib) { return FreeLibrary((HMODULE)lib) ? 0 : -1; }
#endif
