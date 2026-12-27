#ifndef SLOP_FUZZ_LIMITS_H
#define SLOP_FUZZ_LIMITS_H

// Match the runtime's error reporting, including ordered worker output.
// Only a generated-input harness requests distinct exit codes.
static _Noreturn void slop_fail_limit(int code, const char *reason) {
    slop_parent_only();
    if (slop_chunk_failure) slop_chunk_failure(false);
    fprintf(stderr, "%s%s\n", slop_failure_prefix, reason);
    if (!slop_workers_active) exit(code);
    if (slop_chunk_failure) slop_chunk_failure(true);
    _Exit(code);
}

#ifdef SLOP_RESOURCE_EXIT
// The private runtime calls this only for C requirements. Assertions take
// the separate slop_require_bytes path, including its allocation fallback.
static _Noreturn void slop_fail_requirement(const char *reason) {
    if (!strcmp(reason, "out of memory") || !strcmp(reason, "byte allocation too large") ||
        !strcmp(reason, "byte string too large") || !strcmp(reason, "collection too large") ||
        !strcmp(reason, "text too large") || !strcmp(reason, "map too large") ||
        !strcmp(reason, "cannot reserve the word heap"))
        slop_fail_limit(SLOP_RESOURCE_EXIT, reason);
    slop_fail_check(reason);
}
#endif
#endif
