#ifndef SLOP_STREAM_H
#define SLOP_STREAM_H
#ifndef SLOP_WASM_TARGET

// Aliases share one cursor. The arena frees the first member after calling
// its release function, so the cursor and its cleanup record use one allocation.
typedef struct SlInput {
    SlopExternalBytes resource;
    int fd, error;
    bool borrowed;
} *Input;

static inline void sl_input_close(Input input) {
    int fd = input->fd;
    input->fd = -1;
    if (fd < 0 || input->borrowed) return;
    // Preserve the original read error if closing the descriptor fails too.
    if (close(fd) < 0 && !input->error) input->error = errno;
}

static void slop_release_stream(uint8_t *storage, size_t size) {
    (void)size;
    sl_input_close((Input)(void *)storage);
}

static inline void sl_input_reopen(Input input, Bytes path) {
    slop_parent_only();
    sl_input_close(input);
    input->error = 0;
    input->borrowed = path.len == 1 && path.data[0] == '-';
    if (input->borrowed) input->fd = STDIN_FILENO;
    else if (sl_contains(path, 0)) input->error = EINVAL;
    else {
        input->fd = slop_open_read(path, 0);
        if (input->fd < 0) input->error = errno;
    }
}

static inline Input slop_new_input(void) {
    slop_init_collections();
    Input input = slop_zero_array(1, sizeof *input);
    input->fd = -1;
    input->resource = (SlopExternalBytes){
        slop_current_arena->external, (uint8_t *)input, 0, slop_release_stream
    };
    slop_current_arena->external = &input->resource;
    return input;
}

static inline Input sl_open_input(Bytes path) {
    Input input = slop_new_input();
    sl_input_reopen(input, path);
    return input;
}

static inline size_t sl_input_error(Input input) { return (size_t)input->error; }

static inline Bytes sl_input_chunk(Input input, size_t request) {
    require(request != 0, "expected a positive chunk size");
    slop_parent_only();
    if (input->fd >= 0 && (!input->borrowed || !slop_stdin_finished())) {
        // A short read is a complete chunk, including on a still-open pipe.
        // Keep the stack small and retain only the bytes actually read.
        size_t limit = request < 65536 ? request : 65536;
        uint8_t small[1024];
        uint8_t *buffer = limit <= sizeof small ? small : malloc(limit);
        require(buffer != NULL, "out of memory");
        ssize_t count;
        do { count = read(input->fd, buffer, limit); }
        while (count < 0 && errno == EINTR);
        if (count < 0) input->error = errno;
        if (count > 0) {
            if (buffer != small && (size_t)count == limit)
                return slop_keep_input(buffer, limit, false);
            Bytes chunk = slop_copy_bytes(buffer, (size_t)count);
            if (buffer != small) free(buffer);
            return chunk;
        }
        if (buffer != small) free(buffer);
        if (!count && input->borrowed) slop_stdin_eof = true;
        sl_input_close(input);
    }
    return (Bytes){(const uint8_t *)"", 0};
}

#include "inspect.h"
#endif
#endif
