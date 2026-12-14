// Only programs with an explicit borrowed input parameter use this driver.
// The source owner stays alive for the duration of main, including its calls.
#ifndef SLOP_STDIN_LIMIT
#define SLOP_STDIN_LIMIT (16u * 1024u * 1024u)
#endif
#if SLOP_STDIN_LIMIT < 0 || SLOP_STDIN_LIMIT > SIZE_MAX
#error "SLOP_STDIN_LIMIT must fit in size_t"
#endif

static inline int finish_input(Bytes source, size_t status) {
    free((void *)source.data);
    return finish_program(status);
}

static inline int run_input_unit(void (*entry)(Bytes)) {
    Bytes source = read_stdin(SLOP_STDIN_LIMIT);
    entry(source);
    return finish_input(source, 0);
}

static inline int run_input_status(size_t (*entry)(Bytes)) {
    Bytes source = read_stdin(SLOP_STDIN_LIMIT);
    return finish_input(source, entry(source));
}
