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
    const char *components_end, *prefix;
    size_t base;
    unsigned priority;
    bool include, directory, rooted, choices;
} PtRule;

struct PtFilter {
    PtRule *rules;
    bool repo;
};

static const PtFilter *pt_filter(PtWorker *w, PtRule *rules, bool repo) {
    PtFilter *filter = pt_alloc(w, sizeof *filter);
    *filter = (PtFilter){rules, repo};
    return filter;
}

// Match ignore patterns bytewise, independent of the process locale.
static void pt_lower(char *s) {
    for (; *s; ++s) if (*s >= 'A' && *s <= 'Z') *s += 'a' - 'A';
}

// Match a rule against the basename or the path relative to its directory.
// A leading slash anchors it; a trailing slash restricts it to directories.
// Reversed lists give the last applicable rule in the nearest file priority.
static PtRule *pt_parse_rules(PtWorker *w, PtRule *rules, char *line, size_t len,
                              size_t base, const char *prefix, unsigned priority) {
    if (!len) return rules;
    bool binary = memchr(line, 0, len) != NULL;
    if (binary && !w->pool->custom_rules) return rules;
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
        while (n && line[n-1] == ' ' && (n < 2 || line[n-2] != '\\')) line[--n] = 0;
        bool include = *line == '!';
        if (include) ++line;
        if (*line && (include || *line != '#')) {
            n -= include;
            bool dir = line[n-1] == '/';
            if (dir) line[--n] = 0;
            bool rooted = strchr(line, '/') != NULL;
            if (*line == '/') ++line;
            if (*line) {
                if (w->pool->policy & PT_IGNORE_CASE) pt_lower(line);
                PtRule *rule = pt_alloc(w, sizeof *rule);
                // Split globstars and brace choices by component. Simple names
                // and anchored patterns stay on the fnmatch fast path.
                const char *end = NULL;
                bool choices = w->pool->custom_rules && strchr(line, '{');
                if (choices || (rooted && strstr(line, "**"))) {
                    end = line + strlen(line);
                    for (char *s = line; s != end; ++s) if (*s == '/') *s = 0;
                }
                *rule = (PtRule){rules, line, end, prefix, base, priority, include, dir, rooted, choices};
                rules = rule;
            }
        }
        line = next;
    }
    return rules;
}

static PtRule *pt_rules(PtWorker *w, PtRule *rules, int fd, size_t base,
                        const char *prefix, const char *file, unsigned priority) {
    // Ignore rule files must be ordinary files, never symlinks or FIFOs.
    struct stat st;
    if (fstatat(fd, file, &st, AT_SYMLINK_NOFOLLOW) != 0 || !S_ISREG(st.st_mode)) return rules;
    int error = 0;
    Bytes text = pt_read(w, fd, file, false, &error, false, NULL);
    if (error) w->failed = true;
    return pt_parse_rules(w, rules, (char *)text.data, text.len, base, prefix, priority);
}

// Explicit rules are anchored to the command's working directory. Keep
// root-relative spellings (including "./") untouched in the returned tree.
static size_t pt_explicit_base(const PtItem *root) {
    const char *start = root->path;
    if (*start == '/') {
        char *cwd = getcwd(NULL, 0);
        if (cwd) {
            size_t n = strlen(cwd);
            if (!strncmp(start, cwd, n) && (!start[n] || start[n] == '/')) start += n;
            free(cwd);
        }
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

// Handle a flat choice per component, such as "{src,lib}/**/*.{rs,md}".
// Match alternatives one at a time without materializing a cross product.
static bool pt_choice(const char *part, const char *path) {
    const char *open = strchr(part, '{');
    const char *close = open ? strchr(open + 1, '}') : NULL;
    if (!close || (open > part && open[-1] == '\\')) return !fnmatch(part, path, 0);
    size_t n = strlen(part) + 1, prefix = (size_t)(open - part), tail = strlen(close + 1) + 1;
    char local[512];
    char *pattern = n <= sizeof local ? local : malloc(n);
    require(pattern != NULL, "out of memory");
    memcpy(pattern, part, prefix);
    bool matched = false;
    for (const char *first = open + 1; first < close && !matched;) {
        const char *comma = memchr(first, ',', (size_t)(close - first));
        const char *end = comma ? comma : close;
        size_t width = (size_t)(end - first);
        if (width) {
            memcpy(pattern + prefix, first, width);
            memcpy(pattern + prefix + width, close + 1, tail);
            matched = !fnmatch(pattern, path, 0);
        }
        first = end + 1;
    }
    if (pattern != local) free(pattern);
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

static inline bool pt_ignored(PtWorker *w, const PtItem *p, const PtFilter *filter) {
    if (!filter || ((w->pool->flags & PT_IGNORE_DIRS) && p->kind != PT_DIR)) return false;
    PtRule *rule = filter->rules;
    unsigned best = 0;
    bool ignored = false, vcs = true;
    for (; rule; rule = rule->prev) {
        if (rule->priority == PT_BOUNDARY) {
            vcs = false;
            continue;
        }
        if (!vcs && (rule->priority == PT_EXCLUDE || rule->priority == PT_GIT_RULE)) continue;
        if (best >= rule->priority || (rule->directory && p->kind != PT_DIR)) continue;
        size_t base = rule->rooted ? rule->base : p->offset;
        const char *path = p->path + base;
        char *full = NULL;
        bool fold = (w->pool->policy & PT_IGNORE_CASE) != 0;
        if (fold || rule->components_end || (rule->rooted && rule->prefix)) {
            size_t n = rule->rooted && rule->prefix ? strlen(rule->prefix) + 1 : 0;
            size_t rest = p->len - base;
            full = (char *)pt_buffer(w, add(add(n, rest), 1), true);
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
            ignored = !rule->include;
        }
    }
    return ignored;
}

static bool pt_control(int fd, const char *name, bool directory) {
    struct stat st;
    if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) != 0) return false;
    return S_ISREG(st.st_mode) || (directory && S_ISDIR(st.st_mode));
}

// A nested repository ends inheritance of Git rules, but leaves ordinary
// ignore rules alone. A zero-priority marker avoids copying whole lists.
static void pt_push_rules(PtWorker *w, PtTask *job, int fd, const char *prefix,
                          size_t files, bool new_repo) {
    const PtFilter *inherited = job->filter;
    PtRule *rules = inherited ? inherited->rules : NULL;
    bool repo = inherited && inherited->repo;
    size_t base = (size_t)job->dir->len + (job->dir->path[job->dir->len - 1] != '/');
    size_t policy = w->pool->policy;
    if (new_repo) {
        if (rules && (repo || (policy & PT_NO_REQUIRE_GIT))) {
            PtRule *stop = pt_alloc(w, sizeof *stop);
            *stop = (PtRule){.prev = rules};
            rules = stop;
        }
        repo = true;
        if (!(policy & PT_NO_EXCLUDE) && (!prefix || (w->pool->flags & PT_INHERIT))) {
            int mode = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC;
            int git = openat(fd, ".git", mode);
            if (git >= 0) {
                int info = openat(git, "info", mode);
                if (info >= 0) {
                    rules = pt_rules(w, rules, info, base, prefix, "exclude", PT_EXCLUDE);
                    close(info);
                }
                close(git);
            }
        }
    }
    // The opt-in extends to the selected root and its descendants. Git
    // files inherited from ancestors still require a repository there.
    if ((files & 1) && (repo || (!prefix && (policy & PT_NO_REQUIRE_GIT))))
        rules = pt_rules(w, rules, fd, base, prefix, ".gitignore", PT_GIT_RULE);
    if ((files & 2) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, prefix, ".ignore", PT_DOT_RULE);
    if (files & 4) rules = pt_rules(w, rules, fd, base, prefix, ".fdignore", PT_TOOL_RULE);
    if ((files & 8) && !(policy & PT_NO_DOT))
        rules = pt_rules(w, rules, fd, base, prefix, ".rgignore", PT_TOOL_RULE);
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
    for (char *slash = path; slash && slash[1]; slash = strchr(slash + 1, '/')) {
        *slash = 0;
        int fd = open(*path ? path : "/", O_DIRECTORY | O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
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
        pt_push_rules(w, job, fd, slash + 1, files, marker);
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
    if (found.files || found.marker) pt_push_rules(w, job, fd, NULL, found.files, found.marker);
}

static inline void pt_filter_root(PtWorker *w, PtTask *job, const Bytes *rules) {
    if (rules && rules->len) {
        // Parsing splits lines in place. Leave caller-owned bytes untouched.
        char *copy = pt_alloc(w, add(rules->len, 1));
        memcpy(copy, rules->data, rules->len);
        copy[rules->len] = 0;
        PtRule *parsed = pt_parse_rules(w, NULL, copy, rules->len,
                                        pt_explicit_base(job->dir), NULL, PT_EXPLICIT);
        if (parsed) job->filter = pt_filter(w, parsed, false);
    }
    pt_ancestors(w, job);
}

#endif
