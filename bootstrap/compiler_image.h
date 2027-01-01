// Compiler-only lookup. Never search the project or PATH for a trusted std/.
#ifdef _WIN32
#include "win32.h"
static inline Bytes sl_compiler_image(void) {
    static Bytes image;
    if (image.len) return image;
    for (DWORD cap = 256; cap <= 32768; cap *= 2) {
        wchar_t *name = malloc((size_t)cap * sizeof *name);
        if (!name) break;
        DWORD n = GetModuleFileNameW(NULL, name, cap);
        if (n && n < cap) {
            const wchar_t *start = !wcsncmp(name, L"\\\\?\\", 4) ? name + 4 : name;
            char *path = slop_win_utf8(start, true);
            if (path) image = (Bytes){(const uint8_t *)path, strlen(path)};
        }
        free(name);
        if (n < cap) break;
    }
    return image;
}
#elif defined(__APPLE__)
#include <mach-o/dyld.h>
static inline Bytes sl_compiler_image(void) {
    // The archived compiler has no scratch arena. Keep one path for the
    // life of the process, shared by the serial compiler requests.
    static Bytes image;
    if (image.len) return image;
    uint32_t size = 0;
    _NSGetExecutablePath(NULL, &size);
    if (!size) return (Bytes){0};
    char *path = malloc(size);
    if (!path || _NSGetExecutablePath(path, &size)) {
        free(path);
        return (Bytes){0};
    }
    image = (Bytes){(const uint8_t *)path, strlen(path)};
    return image;
}
#else
static inline Bytes sl_compiler_image(void) {
    return (Bytes){(const uint8_t *)"/proc/self/exe", sizeof "/proc/self/exe" - 1};
}
#endif
