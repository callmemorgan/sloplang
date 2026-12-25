#include "eval.hpp"

#include <optional>

// How far the work on a cell is. A cell that isn't set stays new.
struct Progress {
    enum Kind { New, Started, Done } kind = New;
    std::int64_t value = 0;
};

// A formula at work. The steps before next are done.
struct Frame {
    Cell cell;
    std::size_t next, end;
};

// Combine two operands. Division rounds toward zero.
static std::expected<std::int64_t, Failure> calculate(Operator op, std::int64_t a, std::int64_t b) {
    bool big = false;
    switch (op) {
    case Operator::Add:
        big = __builtin_add_overflow(a, b, &a);
        break;
    case Operator::Subtract:
        big = __builtin_sub_overflow(a, b, &a);
        break;
    case Operator::Multiply:
        big = __builtin_mul_overflow(a, b, &a);
        break;
    case Operator::Divide:
        if (b == 0) {
            return std::unexpected(Failure::DivisionByZero);
        }
        if (b == -1) {
            big = __builtin_sub_overflow(0, a, &a);
        } else {
            a /= b;
        }
        break;
    }
    if (big) {
        return std::unexpected(Failure::ResultTooBig);
    }
    return a;
}

// The progress of all cells by position, and the operands of the formulas at work.
struct Machine {
    std::vector<Progress> progress;
    std::vector<std::int64_t> operands;

    std::int64_t pop() {
        std::int64_t n = operands.back();
        operands.pop_back();
        return n;
    }

    // Load the value of a cell, or 0 if it isn't set. Return its frame if it isn't known yet.
    std::expected<std::optional<Frame>, Failure> load(const Sheet &sheet, Cell cell) {
        const Progress &found = progress[position(cell)];
        switch (found.kind) {
        case Progress::Done:
            operands.push_back(found.value);
            break;
        case Progress::Started:
            return std::unexpected(Failure::DependsOnItself);
        case Progress::New:
            if (auto formula = sheet.find(cell)) {
                return Frame{cell, formula->start, formula->end};
            }
            operands.push_back(0);
            break;
        }
        return std::nullopt;
    }

    // Run a formula until it ends or needs a cell that isn't known yet. Return that cell's frame.
    std::expected<std::optional<Frame>, Failure> run(const Sheet &sheet, Frame &frame) {
        while (frame.next < frame.end) {
            const Step &step = sheet.steps[frame.next];
            switch (step.kind) {
            case Step::Push:
                operands.push_back(step.number);
                break;
            case Step::Load: {
                auto needed = load(sheet, step.cell);
                if (!needed || *needed) {
                    return needed;
                }
                break;
            }
            case Step::Apply: {
                std::int64_t b = pop();
                std::int64_t a = pop();
                auto n = calculate(step.op, a, b);
                if (!n) {
                    return std::unexpected(n.error());
                }
                operands.push_back(*n);
                break;
            }
            }
            ++frame.next;
        }
        return std::nullopt;
    }

    // Work out a cell and all that it needs. A list holds the frames, as chains can be very long.
    std::expected<void, CellError> work_out(const Sheet &sheet, Frame first) {
        std::vector<Frame> frames{first};
        while (!frames.empty()) {
            Frame frame = frames.back();
            frames.pop_back();
            Progress &current = progress[position(frame.cell)];
            current = {Progress::Started};
            auto needed = run(sheet, frame);
            if (!needed) {
                return std::unexpected(CellError{frame.cell, needed.error()});
            }
            if (*needed) {
                frames.push_back(frame);
                frames.push_back(**needed);
            } else {
                current = {Progress::Done, pop()};
            }
        }
        return {};
    }
};

std::expected<std::vector<Entry>, CellError> evaluate(const Sheet &sheet) {
    Machine machine{std::vector<Progress>(sheet.formulas.size()), {}};
    std::vector<Entry> entries;
    for (std::size_t i = 0; i < sheet.formulas.size(); ++i) {
        Cell cell = cell_at(i);
        const auto &formula = sheet.formulas[i];
        const Progress &found = machine.progress[i];
        if (formula && found.kind == Progress::New) {
            auto done = machine.work_out(sheet, {cell, formula->start, formula->end});
            if (!done) {
                return std::unexpected(done.error());
            }
        }
        if (found.kind == Progress::Done) {
            entries.push_back({cell, found.value});
        }
    }
    return entries;
}
