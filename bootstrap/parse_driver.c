int main(void) {
    Parser p = {.source = read_source()};
    p.current = look(p.source, 0);
    validate_token(&p);
    p.next = look(p.source, p.current.token.end);
    sl_parse(&p);
    require(p.current.start == p.source.len && p.nodes == 1, "incomplete parse");
    free((void *)p.source.data);
    require(fflush(stdout) == 0 && !ferror(stdout), "output error");
    return 0;
}
