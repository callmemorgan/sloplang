#ifndef SLOP_SUPERVISED_CHUNKS_H
#define SLOP_SUPERVISED_CHUNKS_H

// A child inherits the immutable input and context at fork. Send just
// two offsets in its protected crew mapping. No child owns a pointer
// into another process's heap or writes to the parent's output.
static inline void slop_chunk_child(Bytes data, const void *context, SlopChunkVisit visit) {
    for (;;) {
        Bytes pair = sl_0N_crew_receive();
        if (sl_0N_crew_count(pair) != 2) _Exit(2);
        size_t lo = sl_0N_crew_value(pair, 0);
        size_t hi = sl_0N_crew_value(pair, 1);
        if (lo >= hi || hi > data.len) _Exit(2);
        size_t value = visit(context, slice(data, lo, hi), lo);
        sl_0N_crew_reply(value <= hi - lo, value);
    }
}

// Success carries the entire sum. Failure carries the byte offset just
// after the confirmed prefix. An admitted chunk is never sent twice.
static inline bool slop_supervised_chunks(Bytes data, uint8_t delim, size_t jobs,
                                          const void *context, SlopChunkVisit visit,
                                          size_t *answer) {
    *answer = 0;
    if (!data.len) return true;
    size_t first = slop_chunk_end(data, delim, 0);
    if (!jobs) {
        long cpus = sysconf(_SC_NPROCESSORS_ONLN);
        jobs = cpus > 0 ? (size_t)cpus : 1;
        if (jobs > 8) jobs = 8;
    }
    size_t possible = first == data.len ? 1 : 2 + (data.len - first - 1) / SLOP_CHUNK_BYTES;
    if (jobs > possible) jobs = possible;
    if (jobs > SLOP_JOB_LIMIT) jobs = SLOP_JOB_LIMIT;
    size_t status = sl_0N_crew_start(jobs, 2, false);
    if (status == SIZE_MAX) slop_chunk_child(data, context, visit);
    if (status) return false;

    size_t key = slop_crew->key;
    size_t ends[SLOP_JOB_LIMIT] = {0};
    size_t sent = 0, issued = 0, next = 0, committed = 0, total = 0;
    while (committed < data.len) {
        while (sent < data.len && sl_0N_crew_available(key)) {
            SlopVec draft = sl_0N_crew_reserve(key);
            if (draft.len != 2) { slop_vec_drop(&draft); goto finish; }
            const size_t *words = draft.data;
            size_t slot = words[0], stamp = words[1];
            size_t end = sent ? slop_chunk_end(data, delim, sent) : first;
            bool ready = slot < jobs && sl_0N_crew_push(slot, stamp, 0, sent) &&
                         sl_0N_crew_push(slot, stamp, 1, end);
            size_t id = ready ? sl_0N_crew_send(slot, stamp) : SIZE_MAX;
            slop_vec_drop(&draft);
            if (id != issued || id >= SIZE_MAX - 2) goto finish;
            ends[slot] = end;
            sent = end;
            ++issued;
        }
        // Only code 1 means both publication and acknowledgement. Do
        // not consume a provisional value, even if the child published.
        if (next == issued || sl_0N_crew_wait(key, 0) != 1) break;
        size_t slot = sl_0N_crew_field(1);
        if (sl_0N_crew_field(0) != next || slot >= jobs ||
            sl_0N_crew_field(2) != 2 || sl_0N_crew_field(3) != 1) break;
        size_t end = ends[slot], value = sl_0N_crew_field(4);
        if (end <= committed || end > sent || value > end - committed) break;
        total = add(total, value);
        committed = end;
        ++next;
    }
finish:
    sl_0N_crew_stop(key);
    bool complete = committed == data.len;
    *answer = complete ? total : committed;
    return complete;
}

// The compiler interns Result[usize,usize] and supplies that concrete
// layout here once, even for several different visitor contexts.
#define SLOP_TRY_CHUNKS(T) \
    static inline T slop_try_sum_chunks(Bytes data, uint8_t delim, size_t jobs, \
                                        const void *context, SlopChunkVisit visit) { \
        size_t answer; \
        if (slop_supervised_chunks(data, delim, jobs, context, visit, &answer)) \
            return (T){.tag=1, .data.p_Ok=answer}; \
        return (T){.tag=2, .data.p_Err=answer}; \
    }
#endif
