// Optional ignore-file policy for the path walker. A plain walk keeps a
// null filter. Workers share an immutable filter until a directory adds
// rules or starts a new repository. All storage belongs to the walk.
#ifndef SLOP_PATH_IGNORE_H
#define SLOP_PATH_IGNORE_H

enum {
    PT_IGNORE = 2, PT_FD_IGNORE = 16, PT_RG_IGNORE = 64, PT_NO_VCS = 256,
    PT_IGNORE_DIRS = 2048, PT_INHERIT = 16384
};
// Extra policy is separate from the depth and traversal flags.
enum { PT_NO_DOT = 1, PT_NO_EXCLUDE = 2, PT_NO_REQUIRE_GIT = 4, PT_IGNORE_CASE = 8 };

// A higher rank wins even over a rule in a nearer directory. Zero marks a
// nested repository, where only the two Git rule sources stop applying.
enum { PT_BOUNDARY, PT_EXPLICIT, PT_EXCLUDE, PT_GIT_RULE, PT_DOT_RULE, PT_TOOL_RULE };
typedef struct PtRule {
    struct PtRule *prev;
    char *pattern;
    const char *components_end, *prefix, *tail;
    size_t base, tail_len;
    unsigned priority;
    bool include, directory, rooted, choices, dots;
} PtRule;

struct PtFilter {
    PtRule *rules;
    bool repo;
};

// Hidden entries are worth a look only if some rule can include a dot name.
static inline bool pt_dots(const PtFilter *filter) {
    return filter && filter->rules && filter->rules->dots;
}

static const PtFilter *pt_filter(PtWorker *w, PtRule *rules, bool repo) {
    PtFilter *filter = pt_alloc(w, sizeof *filter);
    *filter = (PtFilter){rules, repo};
    return filter;
}

static const char *pt_class_end(const char *part) {
    const char *p = part + 1;
    if (*p == '!' || *p == '^') ++p;
    if (*p == ']') ++p;
    for (; *p; ++p) {
        if (*p == '\\' && p[1]) {
            ++p;
            continue;
        }
        if (*p == '[' && (p[1] == ':' || p[1] == '.' || p[1] == '=')) {
            char marker[3] = {p[1], ']', 0};
            const char *end = strstr(p + 2, marker);
            if (end) {
                p = end + 1;
                continue;
            }
        }
        if (*p == ']') return p;
    }
    return NULL;
}

// Match ignore patterns bytewise, independent of the process locale.
static inline char pt_lower_byte(char c) { return c >= 'A' && c <= 'Z' ? (char)(c + 'a' - 'A') : c; }

static void pt_lower(char *s) {
    for (; *s; ++s) *s = pt_lower_byte(*s);
}

// Paths are lowered too, so [:upper:] has to accept lower case. A range
// that spans both cases, such as [A-_], still changes meaning.
static void pt_lower_pattern(char *pattern) {
    for (char *s = pattern; *s; ++s) {
        const char *close = *s == '[' ? pt_class_end(s) : NULL;
        if (*s == '[' && !close) break;
        if (*s == '\\' && s[1]) ++s;
        while (close && ++s < close) {
            if (*s == '\\') ++s;
            else if (!strncmp(s, "[:upper:]", 9)) memcpy(s + 2, "lower", 5);
        }
    }
    pt_lower(pattern);
}

// Match a rule against the basename or the path relative to its directory.
// A leading slash anchors it; a trailing slash restricts it to directories.
// Reversed lists give the last applicable rule in the nearest file priority.
static PtRule *pt_parse_rules(PtWorker *w, PtRule *rules, char *line, size_t len,
                              size_t base, const char *prefix, unsigned priority) {
    if (!len) return rules;
    bool binary = memchr(line, 0, len) != NULL;
    char *limit = line + len;
    if (len >= 3 && !memcmp(line, "\xef\xbb\xbf", 3)) line += 3;
    while (line) {
        char *next = memchr(line, '\n', (size_t)(limit - line));
        size_t n = (size_t)((next ? next : limit) - line);
        if (next) *next++ = 0;
        // A bad line in one input must not truncate later supplied files.
        if (binary && memchr(line, 0, n)) {
            line = next;
            continue;
        }
        if (n && line[n-1] == '\r') line[--n] = 0;
        while (n && line[n-1] == ' ') {
            // Only an odd run of backslashes quotes the space after it.
            size_t run = 0;
            while (run + 1 < n && line[n-2-run] == '\\') ++run;
            if (run % 2) break;
            line[--n] = 0;
        }
        bool include = *line == '!';
        if (include) ++line;
        if (*line && (include || *line != '#')) {
            n -= include;
            bool dir = line[n-1] == '/';
            if (dir) line[--n] = 0;
            bool rooted = strchr(line, '/') != NULL;
            if (*line == '/') ++line;
            if (*line) {
                if (w->pool->policy & PT_IGNORE_CASE) pt_lower_pattern(line);
                const char *slash = strrchr(line, '/');
                bool dots = include && strchr(".*?[{\\", slash ? slash[1] : *line);
                const char *tail = line + strlen(line);
                size_t tail_len = 0;
                for (; tail > line && !strchr("/*?[]\\{}", tail[-1]); --tail) ++tail_len;
                PtRule *rule = pt_alloc(w, sizeof *rule);
                // Split globstars and brace choices by component. Simple names
                // and anchored patterns stay on the fnmatch fast path.
                const char *end = NULL;
                bool choices = w->pool->custom_rules && strchr(line, '{');
                if (choices || (rooted && strstr(line, "**"))) {
                    end = line + strlen(line);
                    bool classes = true;
                    for (char *s = line; s != end; ++s) {
                        // A slash inside a bracket class is not a separator.
                        // Stop at the first unclosed bracket, so that a long
                        // run of them does not rescan the line each time.
                        const char *close = classes && *s == '[' ? pt_class_end(s) : NULL;
                        if (close) s += close - s;
                        else if (*s == '[') classes = false;
                        else if (*s == '\\' && s[1] && s[1] != '/') ++s;
                        else if (*s == '/') *s = 0;
                    }
                }
                *rule = (PtRule){rules, line, end, prefix, tail, base, tail_len, priority, include, dir, rooted,
                                 choices, dots || (rules && rules->dots)};
                rules = rule;
            }
        }
        line = next;
    }
    return rules;
}

// Keep the first rule file that could not be reached or read. A missing file,
// or a symlink where none is followed, just has no rules.
static void pt_unread(PtWorker *w, const char *directory, const char *prefix, const char *leaf, int error) {
    if (!error || error == ENOENT || error == ENOTDIR || error == ELOOP || w->unread) return;
    // For inherited rules, prefix points just after the ancestor's
    // slash in the resolved path. Local rules use the displayed path.
    size_t n = prefix ? (size_t)(prefix - directory) : strlen(directory);
    PtItem *parent = pt_new(w, NULL, directory, n);
    w->unread = pt_new(w, parent, leaf, strlen(leaf));
    pt_error(w->unread, error);
}

static const char pt_exclude[] = ".git/info/exclude";

static PtRule *pt_rules(PtWorker *w, PtRule *rules, int fd, size_t base,
                        const char *directory, const char *prefix, const char *file, unsigned priority) {
    // Ignore rule files must be ordinary files, never symlinks or FIFOs.
    PtStatus st;
    int error = 0;
    Bytes text = {0};
    if (fstatat(fd, file, &st, AT_SYMLINK_NOFOLLOW) != 0) error = errno;
    else if (S_ISREG(st.st_mode)) text = pt_read(w, fd, file, false, &error, false, NULL);
    pt_unread(w, directory, prefix, priority == PT_EXCLUDE ? pt_exclude : file, error);
    return pt_parse_rules(w, rules, (char *)text.data, text.len, base, prefix, priority);
}

// Explicit rules are anchored to the command's working directory. Keep
// root-relative spellings (including "./") untouched in the returned tree.
// An absolute path elsewhere keeps its first slash, so that a rule such as
// "/etc" does not match it.
static size_t pt_explicit_base(PtWorker *w, const PtItem *root) {
    const char *start = root->path;
    if (pt_absolute(start)) {
        char *cwd = getcwd(NULL, 0);
        if (cwd) {
            size_t n = strlen(cwd);
            if (!strncmp(start, cwd, n) && (!start[n] || start[n] == '/' || n == 1)) start += n;
            // The walk can also reach the working directory from above.
            else if (!strncmp(cwd, start, root->len) &&
                     (start[root->len - 1] == '/' || cwd[root->len] == '/'))
                w->pool->cwd = (Bytes){memcpy(pt_alloc(w, n), cwd, n), n};
            free(cwd);
        }
        if (start == root->path) return 0;
    }
    for (;;) {
        while (*start == '/') ++start;
        if (start[0] != '.' || start[1] != '/') break;
        start += 2;
    }
    if (!*start || !strcmp(start, "."))
        return (size_t)root->len + (root->path[root->len - 1] != '/');
    return (size_t)(start - root->path);
}

static const char *pt_group_end(const char *open) {
    for (const char *p = open + 1; *p; ++p) {
        if (*p == '\\' && p[1]) {
            ++p;
            continue;
        }
        if (*p == '[') {
            const char *end = pt_class_end(p);
            if (end) {
                p = end;
                continue;
            }
        }
        if (*p == '{') return NULL;
        if (*p == '}') return p;
    }
    return NULL;
}

static void pt_choice_epsilon(const char *part, const size_t *links,
                              unsigned char *active, size_t n) {
    for (size_t i = 0; i + 1 < n; ++i) {
        if (!active[i]) continue;
        if (part[i] == '*') active[i + 1] = 1;
        if (!links[i]) continue;
        size_t after = links[i];
        if (part[i] == '{') {
            active[i + 1] = 1;
            for (size_t j = i + 1; j + 1 < after; ++j)
                if (part[j] == ',' && links[j] == after) active[j + 1] = 1;
        } else if (part[i] == ',' || part[i] == '}') active[after] = 1;
    }
}

// Compile flat choices to a small glob automaton. Its states are pattern
// offsets, so repeated choices need neither recursion nor a cross product.
static bool pt_choice(const char *part, const char *path) {
    if (!strchr(part, '{')) return !fnmatch(part, path, 0);
    // Jump offsets, a writable copy for bracket classes and two sets of
    // active states share one allocation. The shared rule stays immutable.
    size_t n = strlen(part) + 1;
    require(n <= PTRDIFF_MAX / (sizeof(size_t) + 3), "ignore pattern too large");
    size_t *links = calloc(n, sizeof *links + 3);
    require(links != NULL, "out of memory");
    char *pattern = (char *)(links + n);
    memcpy(pattern, part, n);
    bool choices = false;
    for (size_t i = 0; i + 1 < n; ++i) {
        if (pattern[i] == '\\' && pattern[i + 1]) {
            ++i;
            continue;
        }
        if (pattern[i] == '[') {
            const char *end = pt_class_end(pattern + i);
            if (end) {
                links[i] = (size_t)(end - pattern) + 1;
                i = links[i] - 1;
            }
            continue;
        }
        if (pattern[i] != '{') continue;
        const char *close = pt_group_end(pattern + i);
        if (!close) continue;
        size_t end = (size_t)(close - pattern), after = end + 1;
        choices = true;
        links[i] = links[end] = after;
        for (size_t j = i + 1; j < end; ++j) {
            if (pattern[j] == '\\' && pattern[j + 1]) {
                ++j;
                continue;
            }
            if (pattern[j] == '[') {
                const char *class_end = pt_class_end(pattern + j);
                if (class_end) {
                    links[j] = (size_t)(class_end - pattern) + 1;
                    j = links[j] - 1;
                }
            } else if (pattern[j] == ',') links[j] = after;
        }
        i = end;
    }
    if (!choices) {
        int result = fnmatch(part, path, 0);
        free(links);
        return !result;
    }
    unsigned char *active = (unsigned char *)(pattern + n), *next = active + n;
    active[0] = 1;
    pt_choice_epsilon(pattern, links, active, n);
    for (; *path; ++path) {
        memset(next, 0, n);
        char text[2] = {*path, 0};
        for (size_t i = 0; i + 1 < n; ++i) {
            if (!active[i]) continue;
            char c = pattern[i];
            if (c == '*') next[i] = 1;
            else if (c == '?') next[i + 1] = 1;
            else if (c == '\\') {
                if (pattern[i + 1] && pattern[i + 1] == *path) next[i + 2] = 1;
            } else if (c == '[' && links[i]) {
                size_t end = links[i];
                char saved = pattern[end];
                pattern[end] = 0;
                int result = fnmatch(pattern + i, text, 0);
                pattern[end] = saved;
                if (!result) next[end] = 1;
            } else if ((c == '{' || c == ',' || c == '}') && links[i]) {
                continue;
            } else if (c == *path) next[i + 1] = 1;
        }
        unsigned char *swap = active;
        active = next;
        next = swap;
        pt_choice_epsilon(pattern, links, active, n);
    }
    bool matched = active[n - 1];
    free(links);
    return matched;
}

// Match one path component at a time. A complete "**" can absorb zero
// or more components. Retry only the most recent globstar without recursion.
static bool pt_globstar(const PtRule *rule, char *path) {
    const char *part = rule->pattern, *retry = NULL;
    char *remaining = NULL;
    for (;;) {
        if (!path && part > rule->components_end) return true;
        if (path && part <= rule->components_end) {
            if (!strcmp(part, "**")) {
                part += 3;
                if (part > rule->components_end) return true;
                retry = part;
                remaining = path;
                continue;
            }
            char *slash = strchr(path, '/');
            if (slash) *slash = 0;
            bool matched = rule->choices ? pt_choice(part, path) : !fnmatch(part, path, 0);
            if (slash) *slash = '/';
            if (matched) {
                part += strlen(part) + 1;
                path = slash ? slash + 1 : NULL;
                continue;
            }
        }
        if (!retry) return false;
        char *slash = strchr(remaining, '/');
        if (!slash) return false;
        path = remaining = slash + 1;
        part = retry;
    }
}

// A pattern ends with literal bytes after its last slash or glob operator.
// A basename that ends differently cannot match, whatever comes before.
static inline bool pt_tail(const PtRule *rule, const PtItem *p, bool fold) {
    size_t n = rule->tail_len;
    if (n > p->len - p->offset) return false;
    const char *end = p->path + p->len - n;
    while (n--) if ((fold ? pt_lower_byte(end[n]) : end[n]) != rule->tail[n]) return false;
    return true;
}

static bool pt_below(const PtItem *p, Bytes dir) {
    return dir.len && p->len > dir.len && p->path[dir.len] == '/' && !memcmp(p->path, dir.data, dir.len);
}

enum { PT_UNMATCHED, PT_IGNORED, PT_INCLUDED };
static inline int pt_ignored(PtWorker *w, const PtItem *p, bool dir, const PtFilter *filter) {
    if (!filter || ((w->pool->flags & PT_IGNORE_DIRS) && !dir)) return PT_UNMATCHED;
    PtRule *rule = filter->rules;
    unsigned best = 0;
    int verdict = PT_UNMATCHED;
    bool vcs = true, fold = (w->pool->policy & PT_IGNORE_CASE) != 0;
    for (; rule; rule = rule->prev) {
        if (rule->priority == PT_BOUNDARY) {
            vcs = false;
            continue;
        }
        if (!vcs && (rule->priority == PT_EXCLUDE || rule->priority == PT_GIT_RULE)) continue;
        if (best >= rule->priority || (rule->directory && !dir) || !pt_tail(rule, p, fold)) continue;
        size_t base = rule->rooted ? rule->base : p->offset;
        if (rule->rooted && rule->priority == PT_EXPLICIT && pt_below(p, w->pool->cwd))
            base = w->pool->cwd.len + 1;
        const char *path = p->path + base;
        char *full = NULL;
        if (fold || rule->components_end || (rule->rooted && rule->prefix)) {
            size_t n = rule->rooted && rule->prefix ? strlen(rule->prefix) + 1 : 0;
            size_t rest = p->len - base;
            full = (char *)pt_buffer(w, add(add(n, rest), 1), true);
            require(full != NULL, "out of memory");
            if (n) {
                memcpy(full, rule->prefix, n - 1);
                full[n - 1] = '/';
            }
            memcpy(full + n, path, rest + 1);
            if (fold) pt_lower(full);
            path = full;
        }
        if (rule->components_end ? pt_globstar(rule, full)
                                 : !fnmatch(rule->pattern, path, FNM_PATHNAME)) {
            best = rule->priority;
            verdict = rule->include ? PT_INCLUDED : PT_IGNORED;
        }
    }
    return verdict;
}

// A repository marker can be a link, but a rule file cannot.
static bool pt_control(int fd, const char *name, bool directory) {
    PtStatus st;
    if (fstatat(fd, name, &st, directory ? 0 : AT_SYMLINK_NOFOLLOW) != 0) return false;
    return S_ISREG(st.st_mode) || (directory && S_ISDIR(st.st_mode));
}

// These directories are only a base for later lookups, which need search
// permission but not read permission.
#ifdef O_PATH
enum { PT_LOOKUP = O_PATH | O_DIRECTORY | O_CLOEXEC };
#else
enum { PT_LOOKUP = O_RDONLY | O_DIRECTORY | O_CLOEXEC };
#endif

// Set errno like the other lookups when there is no path to return.
static const char *pt_pointer(PtWorker *w, int fd, const char *name, const char *tag) {
    int error = 0;
    Bytes text = pt_read(w, fd, name, true, &error, false, NULL);
    size_t n = strlen(tag);
    if (error || text.len <= n || memcmp(text.data, tag, n)) {
        errno = error ? error : ENOENT;
        return NULL;
    }
    char *path = (char *)text.data + n;
    path[strcspn(path, "\r\n")] = 0;
    return path;
}

// Linked worktrees and submodules have a pointer file in place of .git.
// A worktree shares its rules with the others through a common directory.
static int pt_open_git(PtWorker *w, int fd) {
    int git = openat(fd, ".git", PT_LOOKUP);
    if (git >= 0 || errno != ENOTDIR) return git;
    const char *path = pt_pointer(w, fd, ".git", "gitdir: ");
    if (!path || (git = openat(fd, path, PT_LOOKUP)) < 0) return -1;
    if (!(path = pt_pointer(w, git, "commondir", ""))) return git;
    int common = openat(git, path, PT_LOOKUP);
    close(git);
    return common;
}

// A nested repository ends inheritance of Git rules, but leaves ordinary
// ignore rules alone. A zero-priority marker avoids copying whole lists.
static void pt_push_rules(PtWorker *w, PtTask *job, int fd, const char *directory,
                          const char *prefix, size_t files, bool new_repo) {
    const PtFilter *inherited = job->filter;
    PtRule *rules = inherited ? inherited->rules : NULL;
    bool repo = inherited && inherited->repo;
    size_t base = (size_t)job->dir->len + (job->dir->path[job->dir->len - 1] != '/');
    size_t policy = w->pool->policy;
    if (new_repo) {
        if (rules && (repo || (policy & PT_NO_REQUIRE_GIT))) {
            PtRule *stop = pt_alloc(w, sizeof *stop);
            *stop = (PtRule){.prev = rules, .dots = rules->dots};
            rules = stop;
        }
        repo = true;
        if (!(policy & PT_NO_EXCLUDE) && (!prefix || (w->pool->flags & PT_INHERIT))) {
            int git = pt_open_git(w, fd);
            int info = git < 0 ? -1 : openat(git, "info", PT_LOOKUP | O_NOFOLLOW);
            if (info >= 0) {
                rules = pt_rules(w, rules, info, base, directory, prefix, "exclude", PT_EXCLUDE);
                close(info);
            // A repository that is closed to this user need not have the file.
            } else if (errno != EACCES) pt_unread(w, directory, prefix, pt_exclude, errno);
            if (git >= 0) close(git);
        }
    }
    // The opt-in extends to the selected root and its descendants. Git
    // files inherited from ancestors still require a repository there.
    if ((files & 1) && (repo || (!prefix && (policy & PT_NO_REQUIRE_GIT))))
        rules = pt_rules(w, rules, fd, base, directory, prefix, ".gitignore", PT_GIT_RULE);
    if ((files & 2) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, directory, prefix, ".ignore", PT_DOT_RULE);
    if (files & 4) rules = pt_rules(w, rules, fd, base, directory, prefix, ".fdignore", PT_TOOL_RULE);
    if ((files & 8) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, directory, prefix, ".rgignore", PT_TOOL_RULE);
    if (rules != (inherited ? inherited->rules : NULL) || (new_repo && !(inherited && inherited->repo)))
        job->filter = pt_filter(w, rules, repo);
}

// Looking for a Git marker is sufficient unless callers opt in to reading
// the parent directories' rule files. The user's displayed path stays intact.
static void pt_ancestors(PtWorker *w, PtTask *job) {
    size_t flags = w->pool->flags;
    if (!(flags & (PT_IGNORE | PT_FD_IGNORE | PT_RG_IGNORE))) return;
    char *resolved = realpath(job->dir->path, NULL);
    if (!resolved) return;
    size_t n = add(strlen(resolved), 1);
    char *path = memcpy(pt_alloc(w, n), resolved, n);
    free(resolved);
    for (char *slash = strchr(path, '/'); slash && slash[1]; slash = strchr(slash + 1, '/')) {
        *slash = 0;
        int fd = open(*path ? path : "/", PT_LOOKUP | O_NOFOLLOW);
        *slash = '/';
        if (fd < 0) continue;
        bool git = (flags & PT_IGNORE) && !(flags & PT_NO_VCS);
        bool marker = git && pt_control(fd, ".git", true);
        size_t files = 0;
        if (flags & PT_INHERIT) {
            if (git && pt_control(fd, ".gitignore", false)) files |= 1;
            if ((flags & PT_IGNORE) && pt_control(fd, ".ignore", false)) files |= 2;
            if ((flags & PT_FD_IGNORE) && pt_control(fd, ".fdignore", false)) files |= 4;
            if ((flags & PT_RG_IGNORE) && pt_control(fd, ".rgignore", false)) files |= 8;
        }
        pt_push_rules(w, job, fd, path, slash + 1, files, marker);
        close(fd);
    }
}

typedef struct { size_t files; bool marker; } PtControls;

static inline void pt_filter_entry(PtControls *found, size_t flags, int fd, const char *name) {
    if ((flags & PT_IGNORE) && !(flags & PT_NO_VCS) && !strcmp(name, ".git"))
        found->marker = pt_control(fd, name, true);
    else if ((flags & PT_IGNORE) && !(flags & PT_NO_VCS) && !strcmp(name, ".gitignore"))
        found->files |= 1;
    else if ((flags & PT_IGNORE) && !strcmp(name, ".ignore")) found->files |= 2;
    else if ((flags & PT_FD_IGNORE) && !strcmp(name, ".fdignore")) found->files |= 4;
    else if ((flags & PT_RG_IGNORE) && !strcmp(name, ".rgignore")) found->files |= 8;
}

static inline void pt_filter_directory(PtWorker *w, PtTask *job, int fd, PtControls found) {
    if (found.files || found.marker)
        pt_push_rules(w, job, fd, job->dir->path, NULL, found.files, found.marker);
}

static inline void pt_filter_root(PtWorker *w, PtTask *job, const Bytes *rules) {
    if (rules && rules->len) {
        // Parsing splits lines in place. Leave caller-owned bytes untouched.
        char *copy = pt_alloc(w, add(rules->len, 1));
        memcpy(copy, rules->data, rules->len);
        copy[rules->len] = 0;
        PtRule *parsed = pt_parse_rules(w, NULL, copy, rules->len,
                                        pt_explicit_base(w, job->dir), NULL, PT_EXPLICIT);
        if (parsed) job->filter = pt_filter(w, parsed, false);
    }
    pt_ancestors(w, job);
}

#endif
