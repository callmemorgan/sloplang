#include <cstdint>
#include <expected>
#include <span>
#include <vector>

using Bytes = std::span<const std::uint8_t>;

struct Bad {
    enum Kind { Ragged, Blocked, NoPath } kind;
    std::size_t reached = 0;
};

// Count the fewest moves from the first cell to the last. Takes fewer than 2^32 cells.
static std::expected<std::uint32_t, Bad> steps(Bytes cells, std::size_t width) {
    if (width == 0 || cells.empty() || cells.size() % width != 0) {
        return std::unexpected(Bad{Bad::Ragged});
    }
    std::size_t goal = cells.size() - 1;
    if (cells[0] == '#' || cells[goal] == '#') {
        return std::unexpected(Bad{Bad::Blocked});
    }
    std::vector<std::uint32_t> distances;
    for (std::size_t i = 0; i < cells.size(); ++i) {
        distances.push_back(UINT32_MAX);
    }
    std::vector<std::size_t> queue;
    // Give a free cell its distance and queue it, unless the search has been there.
    auto visit = [&] [[gnu::always_inline]] (std::size_t at, std::uint32_t moves) {
        if (cells[at] != '#' && distances[at] == UINT32_MAX) {
            distances[at] = moves;
            queue.push_back(at);
        }
    };
    visit(0, 0);
    for (std::size_t next = 0; next < queue.size(); ++next) {
        std::size_t at = queue[next];
        if (at == goal) {
            return distances[at];
        }
        std::uint32_t moves = distances[at] + 1;
        std::size_t column = at % width;
        if (at >= width) {
            visit(at - width, moves);
        }
        if (at + width < cells.size()) {
            visit(at + width, moves);
        }
        if (column > 0) {
            visit(at - 1, moves);
        }
        if (column + 1 < width) {
            visit(at + 1, moves);
        }
    }
    return std::unexpected(Bad{Bad::NoPath, queue.size()});
}

// Program
#include <algorithm>
#include <iostream>
#include <iterator>

int main() {
    std::vector<std::uint8_t> cells(std::istreambuf_iterator<char>(std::cin), {});
    std::size_t width = std::ranges::find(cells, '\n') - cells.begin();
    std::erase(cells, '\n');
    auto moves = steps(cells, width);
    if (moves) {
        std::cout << *moves << '\n';
        return 0;
    }
    if (moves.error().kind == Bad::NoPath) {
        std::cout << "no path, " << moves.error().reached << " cells reached\n";
    } else {
        std::cout << (moves.error().kind == Bad::Ragged ? "ragged grid\n" : "blocked\n");
    }
    return 1;
}
