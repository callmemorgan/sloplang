#include "eval.hpp"
#include "parser.hpp"
#include "show.hpp"

#include <iostream>
#include <iterator>
#include <string>

int main() {
    std::string src(std::istreambuf_iterator<char>(std::cin), {});
    auto sheet = parse(src);
    if (!sheet) {
        std::cout << sheet.error() << '\n';
        return 1;
    }
    auto entries = evaluate(*sheet);
    if (!entries) {
        std::cout << entries.error() << '\n';
        return 1;
    }
    show_entries(*entries);
    return 0;
}
