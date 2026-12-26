// Compiler-only lookup. Never search the project or PATH for a trusted std/.
#ifdef __APPLE__
#include <mach-o/dyld.h>
static inline Bytes sl_compiler_image(void) {
    uint32_t size = 0;
    _NSGetExecutablePath(NULL, &size);
    if (!size) return (Bytes){0};
    uint8_t *path = slop_alloc_bytes(size);
    if (_NSGetExecutablePath((char *)path, &size)) return (Bytes){0};
    return (Bytes){path, strlen((char *)path)};
}
#else
#define sl_compiler_image() SL_BYTES("/proc/self/exe")
#endif
