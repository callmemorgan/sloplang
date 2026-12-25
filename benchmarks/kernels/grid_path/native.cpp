// A static vector would add its destructor to the measured code size.
static std::vector<std::uint8_t> *cells;
static std::size_t width;

static void prepare(Bytes data) {
    cells = new std::vector(data.begin(), data.end());
    width = static_cast<std::size_t>(std::ranges::find(data, '\n') - data.begin());
    std::erase(*cells, '\n');
}

static bool run(std::int64_t *out) {
    auto moves = steps(*cells, width);
    if (moves) {
        out[0] = *moves;
        return true;
    }
    out[0] = moves.error().kind + 1;
    out[1] = static_cast<std::int64_t>(moves.error().reached);
    return false;
}
