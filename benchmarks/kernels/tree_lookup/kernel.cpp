#include <cstdint>
#include <expected>
#include <span>

enum Kind { Missing, BadLink };

struct Bad {
    Kind kind;
    std::size_t row;
};

// Links are one-based positions, and 0 means there is no child.
struct Node {
    std::uint32_t key, value, left, right;
};

// Walk down from node 1. Visiting more nodes than there are means a cycle.
static std::expected<std::uint32_t, Kind> lookup(std::span<const Node> nodes, std::uint32_t key) {
    std::size_t at = nodes.empty() ? 0 : 1;
    std::size_t visits = 0;
    while (at != 0) {
        if (at > nodes.size() || visits == nodes.size()) {
            return std::unexpected(BadLink);
        }
        const Node &node = nodes[at - 1];
        if (key == node.key) {
            return node.value;
        }
        at = key < node.key ? node.left : node.right;
        ++visits;
    }
    return std::unexpected(Missing);
}

// Add up the values of all queries. The total wraps at 32 bits.
static std::expected<std::uint32_t, Bad> total(std::span<const Node> nodes,
                                               std::span<const std::uint32_t> queries) {
    std::uint32_t sum = 0;
    for (std::size_t row = 0; row < queries.size(); ++row) {
        auto value = lookup(nodes, queries[row]);
        if (!value) {
            return std::unexpected(Bad{value.error(), row});
        }
        __builtin_add_overflow(sum, *value, &sum);
    }
    return sum;
}

// Program
#include <iostream>
#include <iterator>
#include <vector>

std::vector<Node> tree(std::istream &in) {
    std::size_t count;
    in >> count;
    std::vector<Node> nodes(count);
    for (Node &node : nodes) {
        in >> node.key >> node.value >> node.left >> node.right;
    }
    return nodes;
}

std::vector<std::uint32_t> numbers(std::istream &in) {
    return {std::istream_iterator<std::uint32_t>(in), {}};
}

int main() {
    auto nodes = tree(std::cin);
    auto queries = numbers(std::cin);
    auto sum = total(nodes, queries);
    if (!sum) {
        const char *reasons[] = {"missing", "bad link in"};
        std::cout << reasons[sum.error().kind] << " query " << sum.error().row << '\n';
        return 1;
    }
    std::cout << *sum << '\n';
}
