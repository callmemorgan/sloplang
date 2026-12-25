#include <cstdint>
#include <expected>
#include <span>

using Keys = std::span<const std::uint32_t>;

struct Missing {
    std::size_t row;
};

// Find the first position whose key is not below the wanted key.
static std::size_t locate(Keys keys, std::uint32_t key) {
    std::size_t lo = 0, hi = keys.size();
    while (lo < hi) {
        std::size_t mid = lo + (hi - lo) / 2;
        if (keys[mid] < key) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return lo;
}

// Add up the positions of all queries. Each one must be among the sorted keys.
static std::expected<std::size_t, Missing> join(Keys keys, Keys queries) {
    std::size_t total = 0;
    for (std::size_t row = 0; row < queries.size(); ++row) {
        std::uint32_t key = queries[row];
        std::size_t at = locate(keys, key);
        if (at == keys.size() || keys[at] != key) {
            return std::unexpected(Missing{row});
        }
        total += at;
    }
    return total;
}

// Program
#include <iostream>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

std::vector<std::uint32_t> numbers(std::istream &in) {
    std::string line;
    std::getline(in, line);
    std::istringstream fields(line);
    return {std::istream_iterator<std::uint32_t>(fields), {}};
}

int main() {
    auto keys = numbers(std::cin);
    auto queries = numbers(std::cin);
    auto total = join(keys, queries);
    if (!total) {
        std::cout << "missing query " << total.error().row << '\n';
        return 1;
    }
    std::cout << *total << '\n';
}
