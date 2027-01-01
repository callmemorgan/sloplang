#ifndef SLOP_UNPACK_H
#define SLOP_UNPACK_H

// Include after runtime.h and collections.h. The limit applies to the
// complete result, including every member of a concatenated stream.
#ifndef SLOP_UNPACK_LIMIT
#define SLOP_UNPACK_LIMIT (256u * 1024u * 1024u)
#endif
#if SLOP_UNPACK_LIMIT < 0 || SLOP_UNPACK_LIMIT >= PTRDIFF_MAX
#error "SLOP_UNPACK_LIMIT must be nonnegative and smaller than PTRDIFF_MAX"
#endif

#ifndef _WIN32
#include <dlfcn.h>
#endif
#include <limits.h>
#include <pthread.h>

static inline uint8_t *slop_decode_alloc(size_t n) {
#ifdef SLOP_OUTPUT_GROUPS
    if (slop_out.active) return slop_group_bytes(n);
#endif
    return slop_alloc_bytes(n);
}

static void *slop_gzip_lib, *slop_zstd_lib;

static inline void slop_close_codecs(void) {
    if (slop_gzip_lib) dlclose(slop_gzip_lib);
    if (slop_zstd_lib) dlclose(slop_zstd_lib);
}

static void slop_register_codecs(void) {
    require(atexit(slop_close_codecs) == 0, "cannot register decoder cleanup");
}

// Called once per codec. The two initializers may run on different workers.
static inline void *slop_codec(bool gzip) {
    static pthread_once_t cleanup = PTHREAD_ONCE_INIT;
    require(!pthread_once(&cleanup, slop_register_codecs), "cannot register decoder cleanup");
#ifdef _WIN32
    void *lib = slop_win_library(gzip ? (const char *const[]){"zlib1.dll", "z.dll", NULL} :
                                 (const char *const[]){"libzstd.dll", "zstd.dll", NULL});
#else
#if defined(__APPLE__)
    const char *name = gzip ? "libz.1.dylib" : "libzstd.1.dylib";
#else
    const char *name = gzip ? "libz.so.1" : "libzstd.so.1";
#endif
    void *lib = dlopen(name, RTLD_NOW | RTLD_LOCAL);
#endif
#if defined(__APPLE__) && defined(__aarch64__)
    // The default dyld search omits Homebrew's Apple Silicon prefix.
    if (!lib && !gzip) lib = dlopen("/opt/homebrew/opt/zstd/lib/libzstd.1.dylib", RTLD_NOW | RTLD_LOCAL);
#endif
    require(lib != NULL, gzip ? "gzip decoder unavailable" : "zstd decoder unavailable");
    return lib;
}

// POSIX dlsym provides function addresses as void *. Copy the representation
// without a nonstandard pointer cast or an aliased write.
#define SLOP_CODEC_FN(fn, name) do { \
    void *address = dlsym(lib, name); \
    require(address != NULL, "missing decoder entry point " name); \
    _Static_assert(sizeof(fn) == sizeof(address), "unsupported function pointer ABI"); \
    memcpy(&(fn), &address, sizeof(fn)); \
} while (0)

// Streaming output remains private until the decoder verifies the trailer.
// One extra byte distinguishes exact-limit results from oversized ones.
#ifdef ZSTD_VERSION_NUMBER
typedef ZSTD_inBuffer SlopDecodeIn;
typedef ZSTD_outBuffer SlopDecodeOut;
#else
typedef struct ZSTD_inBuffer_s { const void *src; size_t size, pos; } SlopDecodeIn;
typedef struct ZSTD_outBuffer_s { void *dst; size_t size, pos; } SlopDecodeOut;
#endif

static inline bool slop_decode_room(SlopDecodeOut *out) {
    if (out->pos < out->size) return true;
    const size_t max = SLOP_UNPACK_LIMIT + (size_t)1;
    size_t cap = out->size > max / 2 ? max : out->size * 2;
    if (!cap) cap = max < 65536 ? max : 65536;
    void *p = realloc(out->dst, cap);
    if (!p) return false;
    out->dst = p;
    out->size = cap;
    return true;
}

static inline Bytes slop_decoded(SlopDecodeOut out, bool complete, const char *message) {
    if (!complete || out.pos > SLOP_UNPACK_LIMIT) {
        free(out.dst);
        require(false, out.pos > SLOP_UNPACK_LIMIT ? "unpacked data too large" : message);
    }
    uint8_t *data = slop_decode_alloc(out.pos);
    if (out.pos) memcpy(data, out.dst, out.pos);
    free(out.dst);
    return (Bytes){data, out.pos};
}

// Public zlib 1.x stream ABI. inflateInit2_ checks the structure size and
// version. 31 selects the gzip wrapper, including CRC and length validation.
#ifdef ZLIB_VERSION
typedef z_stream SlopInflate;
#else
typedef struct z_stream_s {
    unsigned char *next_in;
    unsigned avail_in;
    unsigned long total_in;
    unsigned char *next_out;
    unsigned avail_out;
    unsigned long total_out;
    char *msg;
    struct internal_state *state;
    void *(*zalloc)(void *, unsigned, unsigned);
    void (*zfree)(void *, void *);
    void *opaque;
    int data_type;
    unsigned long adler, reserved;
} SlopInflate;
#endif

static struct {
    int (*init)(SlopInflate *, int, const char *, int);
    int (*step)(SlopInflate *, int);
    int (*reset)(SlopInflate *), (*end)(SlopInflate *);
} slop_gzip;

static void slop_load_gzip(void) {
    void *lib = slop_gzip_lib = slop_codec(true);
    SLOP_CODEC_FN(slop_gzip.init, "inflateInit2_");
    SLOP_CODEC_FN(slop_gzip.step, "inflate");
    SLOP_CODEC_FN(slop_gzip.reset, "inflateReset");
    SLOP_CODEC_FN(slop_gzip.end, "inflateEnd");
}

static inline Bytes slop_gunzip(Bytes src) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    require(!pthread_once(&once, slop_load_gzip), "cannot load gzip decoder");
    SlopInflate stream = {0};
    require(slop_gzip.init(&stream, 31, "1", sizeof stream) == 0, "cannot initialize gzip decoder");
    SlopDecodeOut out = {0};
    bool complete = false;
    size_t pos = 0;
    const char *message = "invalid or truncated gzip stream";
    while (out.pos <= SLOP_UNPACK_LIMIT) {
        if (!slop_decode_room(&out)) { message = "out of memory"; break; }
        size_t left = src.len - pos, room = out.size - out.pos;
        unsigned input = left > UINT_MAX ? UINT_MAX : (unsigned)left;
        unsigned space = room > UINT_MAX ? UINT_MAX : (unsigned)room;
        // The historical zlib ABI takes a mutable input pointer. inflate
        // updates the cursor but only reads the bytes it points at.
        stream.next_in = (unsigned char *)src.data + pos;
        stream.avail_in = input;
        stream.next_out = (uint8_t *)out.dst + out.pos;
        stream.avail_out = space;
        int status = slop_gzip.step(&stream, 0);
        pos += input - stream.avail_in;
        out.pos += space - stream.avail_out;
        if (status == 1) {  // Z_STREAM_END ends only the current member.
            if (pos == src.len) { complete = true; break; }
            if (slop_gzip.reset(&stream) != 0) break;
        } else if (status != 0 || (input == stream.avail_in && space == stream.avail_out)) break;
    }
    slop_gzip.end(&stream);
    return slop_decoded(out, complete, message);
}

// Stable libzstd streaming ABI. The decoder reports zero only after an
// entire frame has ended and flushed, including skippable metadata frames.
typedef struct ZSTD_DCtx_s SlopZstd;

static struct {
    unsigned long long (*declared)(const void *, size_t);
    size_t (*frame_size)(const void *, size_t);
    size_t (*decode)(void *, size_t, const void *, size_t);
    SlopZstd *(*create)(void);
    size_t (*init)(SlopZstd *), (*release)(SlopZstd *);
    size_t (*step)(SlopZstd *, SlopDecodeOut *, SlopDecodeIn *);
    unsigned (*failed)(size_t);
} slop_zstd;

static void slop_load_zstd(void) {
    void *lib = slop_zstd_lib = slop_codec(false);
    SLOP_CODEC_FN(slop_zstd.declared, "ZSTD_getFrameContentSize");
    SLOP_CODEC_FN(slop_zstd.frame_size, "ZSTD_findFrameCompressedSize");
    SLOP_CODEC_FN(slop_zstd.decode, "ZSTD_decompress");
    SLOP_CODEC_FN(slop_zstd.create, "ZSTD_createDStream");
    SLOP_CODEC_FN(slop_zstd.init, "ZSTD_initDStream");
    SLOP_CODEC_FN(slop_zstd.release, "ZSTD_freeDStream");
    SLOP_CODEC_FN(slop_zstd.step, "ZSTD_decompressStream");
    SLOP_CODEC_FN(slop_zstd.failed, "ZSTD_isError");
}

static inline Bytes slop_unzstd(Bytes src) {
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    require(!pthread_once(&once, slop_load_zstd), "cannot load zstd decoder");
    unsigned long long size = slop_zstd.declared(src.data, src.len);
    if (size != ULLONG_MAX) {  // ULLONG_MAX denotes an unknown content size.
        require(size != ULLONG_MAX - 1, "invalid or truncated zstd header");
        require(size <= SLOP_UNPACK_LIMIT, "unpacked data too large");
        if (slop_zstd.frame_size(src.data, src.len) == src.len) {
            // Single sized frame. Write directly into its final storage.
            uint8_t *data = slop_decode_alloc((size_t)size);
            require(slop_zstd.decode(data, (size_t)size, src.data, src.len) == size, "invalid zstd frame");
            return (Bytes){data, (size_t)size};
        }
    }
    SlopZstd *stream = slop_zstd.create();
    require(stream != NULL, "cannot initialize zstd decoder");
    SlopDecodeIn in = {src.data, src.len, 0};
    SlopDecodeOut out = {0};
    bool complete = false;
    size_t status = slop_zstd.init(stream);
    const char *message = "invalid or truncated zstd stream";
    while (!slop_zstd.failed(status) && out.pos <= SLOP_UNPACK_LIMIT) {
        if (!slop_decode_room(&out)) { message = "out of memory"; break; }
        size_t before = in.pos, written = out.pos;
        status = slop_zstd.step(stream, &out, &in);
        if (!status && in.pos == in.size) { complete = true; break; }
        if (in.pos == before && out.pos == written) break;
    }
    slop_zstd.release(stream);
    return slop_decoded(out, complete, message);
}

#undef SLOP_CODEC_FN

static inline Bytes sl_unpack(Bytes src) {
    const uint8_t *p = src.data;
    if (src.len >= 2 && p[0] == 0x1f && p[1] == 0x8b) return slop_gunzip(src);
    if (src.len >= 4 && (!memcmp(p, "\x28\xb5\x2f\xfd", 4) ||
        ((p[0] & 0xf0) == 0x50 && !memcmp(p + 1, "\x2a\x4d\x18", 3))))
        return slop_unzstd(src);
    return src;
}

#endif
