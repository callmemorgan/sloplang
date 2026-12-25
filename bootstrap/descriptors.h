#ifndef SLOP_DESCRIPTORS_H
#define SLOP_DESCRIPTORS_H
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

// With stdin, stdout or stderr closed, a new descriptor can take its number.
// Printed text would then go to a new file, a worker or shared memory. Move
// the descriptor above 2, so that printing to a closed stream still fails.
// The old one is closed even on failure, which keeps errno.
static inline int slop_above_stdio(int fd) {
    if (fd > 2) return fd;
    int moved = fcntl(fd, F_DUPFD_CLOEXEC, 3);
    int error = errno;
    close(fd);
    errno = error;
    return moved;
}

#endif
