#ifndef SLOP_HOST
#include "legacy/compile_driver.c"
#else
// The generated Slop entry points use distinct parser and compiler modes.
static void sl_parse_input(Compiler *c) { sl_start_parser(c); }
static void sl_scan_into_tree(Parser *p, Bytes tag, size_t start, size_t end, size_t count) {
    sl_store_node(p, tag, start, end, count);
}
static void sl_token_failure(Parser *p, Bytes category, size_t start, size_t end, Bytes message) {
    sl_syntax_issue(p, category, start, end, message);
}

#ifdef SLOP_DISK_CACHE
#include "cache.h"
#endif

static void release_compiler(void) {
    slop_release_state(&current_unit);
    slop_release_state(&checked_base);
}

// Storage must survive a non-local exit. A session holds one complete
// checked baseline. Each later edit lives in its own child arena.
static bool check_request(void) {
    if (setjmp(failed_request)) return false;
    sl_run_request(&current_unit);
    return true;
}

int main(int argc, char **argv) {
    slop_process_init(argc, argv);
    ty_Settings options = sl_read_options();
    require(atexit(release_compiler) == 0, "cannot register cleanup");
    do {
        size_t n = options.f_session ? sl_frame_size() : 0;
        if (n == SIZE_MAX) break;
        slop_scratch_enter();
        current_unit.f_config = options;
        current_unit.f_output = sl_buffer();
        if (options.f_session) {
            uint8_t *data = slop_alloc_bytes(n);
            require(fread(data, 1, n, stdin) == n, "truncated session input");
            current_unit.f_source = (Bytes){data, n};
        }
#ifdef SLOP_DISK_CACHE
#ifdef _WIN32
        SlopDisk disk = {0};
#else
        SlopDisk disk = {.dir = -1};
#endif
        if (options.f_cache_dir.len) slop_cache_read(&disk, &current_unit);
#endif
        bool accepted = check_request();
        require(!fflush(stdout) && !ferror(stdout), "output error");
#ifdef SLOP_DISK_CACHE
        if (options.f_cache_dir.len) slop_cache_close(&disk, &current_unit, accepted);
#endif
        if (accepted && options.f_session && !checked_base.f_config.f_session) {
            current_unit.f_saved_output = sl_buf_take_bytes(current_unit.f_output);
            checked_base = current_unit;
        } else {
            slop_release_state(&current_unit);
            slop_scratch_leave();
        }
        current_unit = (Compiler){0};
    } while (options.f_session);
    return 0;
}
#endif
