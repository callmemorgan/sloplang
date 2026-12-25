static void stdin_fill_call(IoWork* w) {
  for (ssize_t n; w->size < w->word && (n = read(0, w->data + w->size, w->word - w->size)) != 0;) {
    if (n > 0) { w->size += (u64)n; }
    else if (errno != EINTR) { w->code = (u32)errno; return; }
  }
}
static Term stdin_fill_pack(Env e, IoWork* w) {
  Term a = (Term)w->hand;
  memcpy(blk_ptr(e.mem, blk_loc(e.mem, a), 0), w->data, w->size);
  free(w->data);
  return io_tup(e, a, io_res(e, w, w->size));
}
Term stdin_fill_run(Env e, Term* f, IoWork* w) {
  w->hand = (intptr_t)f[0];
  w->word = 4u << blk_cls(f[0]);
  w->data = io_mem(malloc(w->word));
  w->size = w->code = 0;
  return io_work(w, stdin_fill_call, stdin_fill_pack);
}
static void __attribute__((constructor)) stdin_fill_use(void) { io_eff(CID(fill), stdin_fill_run); }
