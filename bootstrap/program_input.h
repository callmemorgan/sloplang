// Only programs with an explicit borrowed input parameter use this driver.
// The source owner stays alive for the duration of main, including its calls.
#ifndef SLOP_STDIN_LIMIT
#define SLOP_STDIN_LIMIT (16u * 1024u * 1024u)
#endif
#if SLOP_STDIN_LIMIT < 0 || SLOP_STDIN_LIMIT > PTRDIFF_MAX
#error "SLOP_STDIN_LIMIT must fit in ptrdiff_t"
#endif

// A failed bounds check exits directly, bypassing the normal return from
// the entry function. Keep its input alive until the process cleanup runs.
static const uint8_t *slop_entry_storage;

static void slop_release_entry(void) {
    free((void *)slop_entry_storage);
    slop_entry_storage = NULL;
}

static inline Bytes slop_entry_input(void) {
    require(atexit(slop_release_entry) == 0, "cannot register input cleanup");
    Bytes source = read_stdin_checked(SLOP_STDIN_LIMIT, SLOP_STDIN_LIMIT == 16u * 1024u * 1024u
        ? "input too large: main(in src:[u8]) reads up to 16 MiB. Use stdin_chunk to read larger inputs."
        : "input too large. Use stdin_chunk to read larger inputs.");
    slop_entry_storage = source.data;
    return source;
}

static inline int run_input_unit(void (*entry)(Bytes)) {
    entry(slop_entry_input());
    return finish_program(0);
}

static inline int run_input_status(size_t (*entry)(Bytes)) {
    return finish_program(entry(slop_entry_input()));
}
