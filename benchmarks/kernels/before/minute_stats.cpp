#include <algorithm>
#include <cstdint>
#include <expected>
#include <span>
#include <vector>

struct Sample {
    std::uint32_t second, value;
};

struct Window {
    std::size_t count;
    std::uint32_t minute, low, high, total;
};

struct OutOfOrder {
    std::size_t row;
};

// Open an empty window for one minute.
static Window start(std::uint32_t minute) { return {0, minute, UINT32_MAX, 0, 0}; }

// Add one sample to a window. A total that no longer fits stays at the largest u32.
static void add(Window &window, std::uint32_t value) {
    ++window.count;
    window.low = std::min(window.low, value);
    window.high = std::max(window.high, value);
    if (__builtin_add_overflow(window.total, value, &window.total)) {
        window.total = UINT32_MAX;
    }
}

// Make one window for each minute that has samples. Seconds must not go down.
static std::expected<std::vector<Window>, OutOfOrder> summarize(std::span<const Sample> samples) {
    std::vector<Window> windows;
    Window open = start(0);
    std::uint32_t before = 0;
    for (std::size_t row = 0; row < samples.size(); ++row) {
        Sample sample = samples[row];
        if (sample.second < before) {
            return std::unexpected(OutOfOrder{row});
        }
        before = sample.second;
        std::uint32_t minute = sample.second / 60;
        if (minute != open.minute) {
            if (open.count > 0) {
                windows.push_back(open);
            }
            open = start(minute);
        }
        add(open, sample.value);
    }
    if (open.count > 0) {
        windows.push_back(open);
    }
    return windows;
}

// Program
#include <iostream>

std::vector<Sample> read(std::istream &in) {
    std::vector<Sample> samples;
    for (Sample x; in >> x.second >> x.value;) {
        samples.push_back(x);
    }
    return samples;
}

int main() {
    auto windows = summarize(read(std::cin));
    if (!windows) {
        std::cout << "out of order at row " << windows.error().row << '\n';
        return 1;
    }
    for (const Window &w : *windows) {
        std::cout << w.minute << ' ' << w.count << ' ' << w.low << ' ' << w.high << ' ' << w.total
                  << '\n';
    }
}
