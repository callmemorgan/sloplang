#include <cstdint>
#include <expected>
#include <span>
#include <vector>

struct Interval {
    std::uint32_t lo, hi;
};

struct Bad {
    enum Kind { Reversed, Unsorted } kind;
    std::size_t row;
};

// Join half-open intervals that touch or overlap. They must be sorted by lo.
static std::expected<std::vector<Interval>, Bad> merge(std::span<const Interval> xs) {
    std::vector<Interval> merged;
    for (std::size_t i = 0; i < xs.size(); ++i) {
        Interval x = xs[i];
        if (x.lo > x.hi) {
            return std::unexpected(Bad{Bad::Reversed, i});
        }
        if (i > 0 && x.lo < xs[i - 1].lo) {
            return std::unexpected(Bad{Bad::Unsorted, i});
        }
        if (!merged.empty() && x.lo <= merged.back().hi) {
            merged.back().hi = std::max(merged.back().hi, x.hi);
        } else {
            merged.push_back(x);
        }
    }
    return merged;
}

// Program
#include <iostream>

int main() {
    std::vector<Interval> xs;
    for (Interval x; std::cin >> x.lo >> x.hi;) {
        xs.push_back(x);
    }
    auto merged = merge(xs);
    if (!merged) {
        const char *reasons[] = {"reversed", "unsorted"};
        std::cout << reasons[merged.error().kind] << " at row " << merged.error().row << '\n';
        return 1;
    }
    for (Interval x : *merged) {
        std::cout << x.lo << ' ' << x.hi << '\n';
    }
}
