#ifndef SLOP_PROCESS_H
#define SLOP_PROCESS_H

// The child receives three private streams and an argv, never a command
// line interpreted by a shell. No Slop address survives the call.
#include <spawn.h>
#include <sys/wait.h>
extern char **environ;

static inline int slop_capture_file(FILE *file, Buffer dst) {
    if (fseek(file, 0, SEEK_SET)) return errno;
    uint8_t block[8192];
    for (;;) {
        size_t n = fread(block, 1, sizeof block, file);
        if (n > 1048576 - sl_buf_size(dst)) return EFBIG;
        if (!n) return ferror(file) ? EIO : 0;
        sl_buf_append(dst, (Bytes){block, n});
    }
}

// Results below 256 are exit codes. Higher ranges distinguish signals,
// failures before launch, and errors while collecting a child.
static inline size_t sl_proc_capture(Strings args, size_t count, Bytes input,
                                     Buffer output, Buffer errors) {
    if (!count || count > 4096 || output == errors) return 512 + EINVAL;
    sl_buf_clear(output);
    sl_buf_clear(errors);
    char **argv = slop_zero_array(count + 1, sizeof *argv);
    FILE *files[3] = {NULL};
    posix_spawn_file_actions_t actions;
    int rc = posix_spawn_file_actions_init(&actions);
    if (rc) { free(argv); return 512 + rc; }
    size_t result = 0;
    for (size_t i = 0; i < count; ++i) {
        Bytes s = sl_text_get(args, i);
        if (sl_contains(s, 0) || (!i && !s.len)) { rc = EINVAL; goto done; }
        argv[i] = malloc(add(s.len, 1));
        if (!argv[i]) { rc = ENOMEM; goto done; }
        if (s.len) memcpy(argv[i], s.data, s.len);
        argv[i][s.len] = 0;
    }
    for (int i = 0; i < 3; ++i) {
        files[i] = tmpfile();
        if (!files[i]) { rc = errno; goto done; }
        int fd = fileno(files[i]);
        if (fd <= 2) { rc = EBADF; goto done; }
        if ((rc = posix_spawn_file_actions_adddup2(&actions, fd, i)) ||
            (rc = posix_spawn_file_actions_addclose(&actions, fd))) goto done;
    }
    if ((input.len && fwrite(input.data, 1, input.len, files[0]) != input.len) ||
        fseek(files[0], 0, SEEK_SET)) { rc = EIO; goto done; }
    pid_t pid;
    rc = posix_spawn(&pid, argv[0], &actions, NULL, argv, environ);
    if (rc) goto done;
    int status;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) { result = 8192 + errno; goto done; }
    }
    int issue = slop_capture_file(files[1], output);
    if (!issue) issue = slop_capture_file(files[2], errors);
    if (issue) result = 8192 + issue;
    else result = WIFEXITED(status) ? WEXITSTATUS(status) : 256 + WTERMSIG(status);
done:
    posix_spawn_file_actions_destroy(&actions);
    for (size_t i = 0; i < count; ++i) free(argv[i]);
    free(argv);
    for (int i = 0; i < 3; ++i) if (files[i]) fclose(files[i]);
    return rc ? 512 + (size_t)rc : result;
}
#endif
