// Token cursor and a postorder stream of tree nodes. Grammar lives in parser.slop.
typedef struct { size_t start; Token token; bool newline; } Lookahead;
typedef struct { size_t start, nodes; } Mark;
typedef void (*RecordNode)(void *, Bytes, size_t, size_t, size_t);
typedef struct {
    Bytes source;
    Lookahead current, next;
    size_t last_end, nodes, depth;
    bool wrapped;
    Bytes last_node;
    RecordNode record;
    void *context;
} Parser;

typedef struct {
    Bytes code, message, expected, actual, callee, missing, receiver;
    size_t argument;
    const Bytes *via;
    size_t via_count;
    bool via_truncated;
} Diagnostic;
static bool json_diagnostics;
// A session sends its single-line diagnostic on the response stream and
// recovers only after emitting a complete rejection. Other drivers exit.
static void (*reject_frame)(void);
static FILE *diagnostics(void) { return reject_frame ? stdout : stderr; }
// Unset for the streaming parser and stdin compilations. A file build
// selects the source on entry to the parser and again for a checked node.
static const char *diagnostic_file;
static Bytes diagnostic_source;

static Bytes diagnostic_text(const char *s) {
    return (Bytes){(const uint8_t *)s, strlen(s)};
}

static void write_json_string(FILE *stream, Bytes s) {
    fputc('"', stream);
    while (s.len) {
        size_t end;
        size_t valid = utf8_error_range(s, &end);
        for (size_t i = 0; i < valid; ++i) {
            uint8_t ch = s.data[i];
            if (ch < 0x20) fprintf(stream, "\\u%04x", (unsigned)ch);
            else {
                if (ch == '"' || ch == '\\') fputc('\\', stream);
                fputc(ch, stream);
            }
        }
        if (valid == s.len) break;
        // A compiler-supplied byte slice can end partway through a character.
        fputs("\\ufffd", stream);
        s = slice(s, end, s.len);
    }
    fputc('"', stream);
}

static void json_string(Bytes s) { write_json_string(diagnostics(), s); }

static void json_detail(const char *key, Bytes value) {
    if (!value.len) return;
    fprintf(diagnostics(), ",\"%s\":", key);
    json_string(value);
}

static _Noreturn void diagnostic(const char *category, size_t start, size_t end, Diagnostic d) {
    size_t line = 1, column = 1;
    if (diagnostic_file) {
        require(start <= end && end <= diagnostic_source.len, "invalid source range");
        for (size_t i = 0; i < start; ++i) {
            uint8_t ch = diagnostic_source.data[i];
            if (ch == '\r' || ch == '\n') {
                if (ch == '\r' || !i || diagnostic_source.data[i - 1] != '\r') ++line;
                column = 1;
            } else ++column;
        }
    }
    if (json_diagnostics) {
        fprintf(diagnostics(), "{\"category\":\"%s\",\"code\":", category);
        json_string(d.code.len ? d.code : diagnostic_text(category));
        if (diagnostic_file) {
            json_detail("file", diagnostic_text(diagnostic_file));
            fprintf(diagnostics(), ",\"line\":%zu,\"column\":%zu", line, column);
        }
        fprintf(diagnostics(), ",\"start\":%zu,\"end\":%zu,\"message\":", start, end);
        json_string(d.message);
        json_detail("expected", d.expected);
        json_detail("actual", d.actual);
        json_detail("callee", d.callee);
        if (d.argument) fprintf(diagnostics(), ",\"argument\":%zu", d.argument);
        json_detail("missing", d.missing);
        json_detail("receiver", d.receiver);
        if (d.via_count) {
            fputs(",\"via\":[", diagnostics());
            for (size_t i = 0; i < d.via_count; ++i) {
                if (i) fputc(',', diagnostics());
                json_string(d.via[i]);
            }
            fputc(']', diagnostics());
            if (d.via_truncated) fputs(",\"via_truncated\":true", diagnostics());
        }
        fputc('}', diagnostics());
    } else {
        if (diagnostic_file) fprintf(diagnostics(), "%s:%zu:%zu: ", diagnostic_file, line, column);
        fprintf(diagnostics(), "%s %zu %zu ", category, start, end);
        fwrite(d.message.data, 1, d.message.len, diagnostics());
        if (d.via_count) {
            Bytes label = equal(d.code, diagnostic_text("missing_effect")) ? d.expected : d.actual;
            fputc(' ', diagnostics());
            fwrite(label.data, 1, label.len, diagnostics());
            fputs(" (", diagnostics());
            for (size_t i = 0; i < d.via_count; ++i) {
                if (i) fputs(" -> ", diagnostics());
                fwrite(d.via[i].data, 1, d.via[i].len, diagnostics());
            }
            fputs(d.via_truncated ? " -> ...)" : ")", diagnostics());
        }
    }
    fputc('\n', diagnostics());
    if (reject_frame) reject_frame();
    exit(1);
}

static Lookahead look(Bytes src, size_t i) {
    bool newline = false;
    for (;;) {
        Token t = scan_one(src, i);
        if (!strcmp(t.kind, "Newline")) newline = true;
        else if (strcmp(t.kind, "Space") && strcmp(t.kind, "Comment"))
            return (Lookahead){i, t, newline};
        i = t.end;
    }
}

static void validate_token(const Parser *p) {
    const char *k = p->current.token.kind;
    if (!strcmp(k, "Invalid") || !strcmp(k, "UnclosedString") || !strcmp(k, "BadEscape"))
        diagnostic("lexical", p->current.start, p->current.token.end,
                   (Diagnostic){.message = diagnostic_text(k)});
}

static void sl_fail(Parser *p, Bytes expected) {
    diagnostic("syntax", p->current.start, p->current.token.end,
               (Diagnostic){.message = expected, .expected = expected});
}

enum { PARSER_NESTING_LIMIT = 512 };

static void enter(Parser *p) {
    if (++p->depth > PARSER_NESTING_LIMIT)
        diagnostic("limit", p->current.start, p->current.token.end,
                   (Diagnostic){.message = diagnostic_text("nesting")});
}

static bool sl_at(const Parser *p, Bytes s) {
    return equal(slice(p->source, p->current.start, p->current.token.end), s);
}

static bool follows(const Parser *p, Lookahead next, Bytes s) {
    return (p->wrapped || !next.newline) &&
           equal(slice(p->source, next.start, next.token.end), s);
}

static bool sl_ahead(const Parser *p, Bytes s) {
    return follows(p, p->next, s);
}

// At an opening bracket, peek past its match without consuming tokens or
// emitting nodes. The real cursor still diagnoses invalid tokens in order.
static inline bool sl_after_brackets(const Parser *p, Bytes s) {
    size_t depth = 1;
    for (Lookahead t = p->next; t.start < p->source.len; t = look(p->source, t.token.end)) {
        if (t.token.end - t.start != 1) continue;
        uint8_t ch = p->source.data[t.start];
        if (ch == '[' && ++depth > PARSER_NESTING_LIMIT) return false;
        if (ch == ']' && --depth == 0)
            return follows(p, look(p->source, t.token.end), s);
    }
    return false;
}

static bool sl_kind(const Parser *p, Bytes s) {
    const char *kind = p->current.token.kind;
    return equal((Bytes){(const uint8_t *)kind, strlen(kind)}, s);
}

static bool sl_wrapped(const Parser *p) { return p->wrapped; }
static void sl_set_wrap(Parser *p, bool value) { p->wrapped = value; }
static bool sl_line_break(const Parser *p) { return !p->wrapped && p->current.newline; }
static bool sl_last_is(const Parser *p, Bytes name) { return equal(p->last_node, name); }
static size_t sl_remaining(const Parser *p) { return p->source.len - p->current.start; }
static Mark sl_mark(const Parser *p) { return (Mark){p->current.start, p->nodes}; }

static void sl_advance(Parser *p) {
    require(p->current.start < p->source.len, "advance past EOF");
    p->last_end = p->current.token.end;
    p->current = p->next;
    validate_token(p);
    p->next = look(p->source, p->current.token.end);
}

// The standalone parser streams records to stdout. The compiler consumes
// the same reductions in memory, without a serialization round trip.
static void record_node(Parser *p, char event, Bytes name, size_t start, size_t end, size_t count) {
    if (p->record)
        p->record(p->context, name, start, end, count);
    else
        printf("%c %zu %zu %zu %.*s\n", event, start, end, count, (int)name.len,
               (const char *)name.data);
    p->nodes = p->nodes - count + 1;
    p->last_node = name;
}

static void sl_leaf(Parser *p, Bytes name) {
    record_node(p, 'L', name, p->current.start, p->current.token.end, 0);
    sl_advance(p);
}

static void sl_finish(Parser *p, Mark mark, Bytes name) {
    require(mark.nodes <= p->nodes, "invalid tree mark");
    size_t end = p->last_end < mark.start ? mark.start : p->last_end;
    record_node(p, 'N', name, mark.start, end, p->nodes - mark.nodes);
}
