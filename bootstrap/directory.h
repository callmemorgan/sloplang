#ifndef SLOP_DIRECTORY_H
#define SLOP_DIRECTORY_H

// Create one directory that only this user can use. Its parent must exist,
// and an existing name of any kind is an error. Returns zero or an errno.
static inline size_t sl_0N_directory_create(Bytes path) {
    slop_parent_only();
    if (!path.len) return EINVAL;
#ifdef _WIN32
    HANDLE parent, dir;
    wchar_t *leaf;
    int error = slop_win_parent(path, &parent, &leaf);
    if (error) return (size_t)error;
    error = slop_win_create(parent, leaf, true, &dir);
    if (!error) CloseHandle(dir);
    CloseHandle(parent);
    free(leaf);
    return (size_t)error;
#else
    char *name = slop_path_name(path);
    if (!name) return (size_t)errno;
    int error = mkdir(name, 0700) ? errno : 0;
    free(name);
    return (size_t)error;
#endif
}
#endif
