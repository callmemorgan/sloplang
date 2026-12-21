#include <cstddef>
#include <cstdint>

struct Request {
    std::uint32_t status;
    std::size_t ms;
};

extern "C" int reduce(const Request *rows, std::size_t n, std::size_t seed, std::size_t *out) {
    for (std::size_t i = 0; i < n; ++i) {
        auto row = rows[i];
        if (row.status >= 500 && row.status < 600) {
            if (row.ms > SIZE_MAX - seed) {
                *out = i;
                return 1;
            }
            seed += row.ms;
        }
    }
    *out = seed;
    return 0;
}
