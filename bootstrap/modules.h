// A module error usually belongs to the import in the referring file.
// Before reading the entry point there is no source or node yet.
static _Noreturn void module_error(const Compiler *c, size_t at, const char *code, const char *message) {
    size_t start = 0, end = 0;
    if (at != SIZE_MAX) {
        select_source(c, sl_module_of(c, at));
        start = sl_source_start(c, at);
        end = sl_source_end(c, at);
    }
    diagnostic("module", start, end, (Diagnostic){
        .code = diagnostic_text(code), .message = diagnostic_text(message)
    });
}

#if defined(_WIN32)
static void load_modules(Compiler *c, const char *entry, const char *root, bool overlay) {
    (void)entry;
    (void)root;
    (void)overlay;
    module_error(c, SIZE_MAX, "module_platform", "file builds require POSIX");
}
#else
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

// Older generated compilers include runtime.h before the driver. At this
// point feature-test macros cannot expose realpath under strict C11.
extern char *realpath(const char *path, char *resolved);

static char *entry_directory(const char *entry) {
    const char *slash = strrchr(entry, '/');
    if (!slash) return realpath(".", NULL);
    size_t n = slash == entry ? 1 : (size_t)(slash - entry);
    char *dir = malloc(add(n, 1));
    require(dir != NULL, "out of memory");
    memcpy(dir, entry, n);
    dir[n] = 0;
    char *resolved = realpath(dir, NULL);
    free(dir);
    return resolved;
}

// Build the relative path only from identifier leaves, never from the raw
// range (which can include whitespace and comments between components).
static char *import_path(const Compiler *c, size_t path) {
    size_t n = strlen(c->root_dir);
    size_t len = add(n, sizeof ".slop");
    for (size_t i = 0; i < sl_arity(c, path); ++i) {
        Bytes part = sl_original(c, sl_child(c, path, i));
        if (!part.len || sl_contains(part, '/') || sl_contains(part, '.') || sl_contains(part, 0))
            module_error(c, path, "module_path", "invalid module path");
        len = add(len, add(part.len, 1));
    }
    char *name = malloc(len);
    require(name != NULL, "out of memory");
    memcpy(name, c->root_dir, n);
    for (size_t i = 0; i < sl_arity(c, path); ++i) {
        Bytes part = sl_original(c, sl_child(c, path, i));
        if (name[n - 1] != '/') name[n++] = '/';
        memcpy(name + n, part.data, part.len);
        n += part.len;
    }
    memcpy(name + n, ".slop", sizeof ".slop");
    char *resolved = realpath(name, NULL);
    free(name);
    return resolved;
}

static Bytes read_module(Compiler *c, const char *path, size_t at, bool overlay) {
    struct stat wanted, actual;
    if (stat(path, &wanted) != 0)
        module_error(c, at, "module_read", "cannot inspect module");
    if (!S_ISREG(wanted.st_mode))
        module_error(c, at, "module_not_regular", "module must be a regular file");

    // A path can change between resolution and opening. Avoid blocking on
    // a substituted FIFO and verify the opened file before reading it.
    int fd = open(path, O_RDONLY | O_NONBLOCK | O_NOCTTY);
    if (fd < 0) module_error(c, at, "module_read", "cannot open module");
    char *resolved = realpath(path, NULL);
    bool same = resolved && !strcmp(resolved, path) && fstat(fd, &actual) == 0 &&
                actual.st_dev == wanted.st_dev && actual.st_ino == wanted.st_ino;
    free(resolved);
    if (!same) {
        close(fd);
        module_error(c, at, "module_read", "module changed while opening");
    }
    if (overlay) {
        close(fd);
        if (!c->session) return read_source();
        // A session already read exactly this entry. Transfer its allocation
        // to the module and leave the next frame untouched on stdin.
        Bytes frame = c->source;
        c->source = (Bytes){0};
        return frame;
    }
    size_t len = 0, cap = 0;
    uint8_t *data = NULL;
    for (;;) {
        if (len == cap) data = grow_buffer(data, &cap, 1, add(len, 4096));
        ssize_t n = read(fd, data + len, cap - len);
        if (n > 0) len += (size_t)n;
        else if (!n) break;
        else if (errno != EINTR) {
            close(fd);
            free(data);
            module_error(c, at, "module_read", "cannot read module");
        }
    }
    close(fd);
    return (Bytes){data, len};
}

// New modules become active on discovery. An edge to an active module
// closes a cycle. An edge to a completed module reuses its parsed tree.
static size_t visit_module(Compiler *c, char *path, size_t at, size_t parent, bool overlay) {
    if (!path) module_error(c, at, "module_not_found", "module not found");
    size_t n = strlen(c->root_dir);
    if (strncmp(path, c->root_dir, n) || (n > 1 && path[n] && path[n] != '/')) {
        free(path);
        module_error(c, at, "module_outside_root", "module is outside the source root");
    }
    for (size_t i = 0; i < c->modules.len; ++i) {
        if (!strcmp(path, c->modules.data[i].path)) {
            free(path);
            if (!c->modules.data[i].complete)
                module_error(c, at, "module_cycle", "cyclic module import");
            return i;
        }
    }

    size_t file = c->modules.len;
    append_module(c, path, parent);
    Module *m = &c->modules.data[file];
    m->source = read_module(c, path, at, overlay);
    c->current_file = file;
    select_source(c, file);
    parse_source(c, m->source, false);
    m->root = sl_root(c);
    return file;
}

static void load_modules(Compiler *c, const char *entry, const char *root, bool overlay) {
    diagnostic_file = root ? root : entry;
    c->root_dir = root ? realpath(root, NULL) : entry_directory(entry);
    if (!root && !c->root_dir)
        module_error(c, SIZE_MAX, "module_not_found", "module not found");
    struct stat info;
    if (!c->root_dir || stat(c->root_dir, &info) != 0 || !S_ISDIR(info.st_mode))
        module_error(c, SIZE_MAX, "module_root", "invalid source root");

    diagnostic_file = entry;
    size_t file = visit_module(c, realpath(entry, NULL), SIZE_MAX, 0, overlay);
    for (;;) {
        Module *m = &c->modules.data[file];
        if (m->next == sl_arity(c, m->root)) {
            m->complete = true;
            if (!file) break;
            file = m->parent;
            continue;
        }
        size_t i = m->next++;
        size_t item = sl_child(c, m->root, i);
        if (!equal(sl_tag(c, item), diagnostic_text("use"))) continue;
        if (i && !equal(sl_tag(c, sl_child(c, m->root, i - 1)), diagnostic_text("use")))
            module_error(c, item, "use_order", "use must precede declarations");
        size_t path = sl_child(c, item, 0);
        size_t target = visit_module(c, import_path(c, path), path, file, false);
        // Visiting a dependency can reallocate both the module and node arrays.
        c->file_nodes.data[item].target = target;
        if (!c->modules.data[target].complete) file = target;
    }
    select_source(c, 0);
    collect_declarations(c);
}
#endif
