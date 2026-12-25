"""Accept samples that arrive up to a minute late and still print one line per minute, in order."""

from ..minute_stats.cases import TOP, text


KERNEL = "minute_stats"

TASK = """
Samples can arrive late now. Compare the time of each sample, in seconds, with the largest time among the samples before it. A sample is accepted if it is newer than that or at most 60 seconds older. If it is more than 60 seconds older, print `out of order at row N` as before and exit with status 1. N is the position of the first such sample, counted from 0. Print nothing else then.

An accepted sample always counts in the minute that its own time belongs to, even if later minutes have begun or that minute had no sample until then. The output still has one line for each minute that has samples, in order of time. The numbers are the ones you would get if the samples had been sorted by time.

Go through the samples only once, in the order they arrive, without sorting them. Keep open only those minutes that can still change.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
// Make one window for each minute that has samples. Seconds must not go down.
fn summarize(in samples:[Sample])->Result[Vec[Window],OutOfOrder] = {
  let mut windows=Vec[Window]()
  let mut open=start(0)
  let mut before:u32=0
=======
// Add a window that can't change any more to the result, unless it has no samples.
fn finish(mut windows:Vec[Window],window:Window)->Unit = if window.count>0 { windows.push(window) }

// Make one window for each minute that has samples. A sample may be up to 60 seconds late.
fn summarize(in samples:[Sample])->Result[Vec[Window],OutOfOrder] = {
  let mut windows=Vec[Window]()
  // A late sample belongs to the newest minute or to the one before it.
  let mut previous=start(0)
  let mut open=start(0)
  let mut newest:u32=0
>>>>>>>
<<<<<<<
    if sample.second<before { return Err(OutOfOrder(row)) }
    before=sample.second
    let minute=sample.second/60
    if minute!=open.minute {
      if open.count>0 { windows.push(open) }
      open=start(minute)
    }
    add(mut open,sample.value)
  }
  if open.count>0 { windows.push(open) }
=======
    if sample.second<newest && newest-sample.second>60 { return Err(OutOfOrder(row)) }
    if sample.second>newest { newest=sample.second }
    let minute=sample.second/60
    if minute>open.minute {
      finish(mut windows,previous)
      previous=open
      open=start(minute)
      if previous.minute+1<minute {
        finish(mut windows,previous)
        previous=start(minute-1)
      }
    }
    if minute==open.minute { add(mut open,sample.value) } else { add(mut previous,sample.value) }
  }
  finish(mut windows,previous)
  finish(mut windows,open)
>>>>>>>
''',
    "rs": r'''
<<<<<<<
// Make one window for each minute that has samples. Seconds must not go down.
fn summarize(samples: &[Sample]) -> Result<Vec<Window>, OutOfOrder> {
    let mut windows = Vec::new();
    let mut open = start(0);
    let mut before = 0;
=======
// Add a window that can't change any more to the result, unless it has no samples.
fn finish(windows: &mut Vec<Window>, window: Window) {
    if window.count > 0 {
        windows.push(window);
    }
}

// Make one window for each minute that has samples. A sample may be up to 60 seconds late.
fn summarize(samples: &[Sample]) -> Result<Vec<Window>, OutOfOrder> {
    let mut windows = Vec::new();
    // A late sample belongs to the newest minute or to the one before it.
    let mut previous = start(0);
    let mut open = start(0);
    let mut newest = 0;
>>>>>>>
<<<<<<<
        if sample.second < before {
            return Err(OutOfOrder { row });
        }
        before = sample.second;
        let minute = sample.second / 60;
        if minute != open.minute {
            if open.count > 0 {
                windows.push(open);
            }
            open = start(minute);
        }
        add(&mut open, sample.value);
    }
    if open.count > 0 {
        windows.push(open);
    }
=======
        if sample.second < newest && newest - sample.second > 60 {
            return Err(OutOfOrder { row });
        }
        newest = newest.max(sample.second);
        let minute = sample.second / 60;
        if minute > open.minute {
            finish(&mut windows, previous);
            previous = open;
            open = start(minute);
            if previous.minute + 1 < minute {
                finish(&mut windows, previous);
                previous = start(minute - 1);
            }
        }
        if minute == open.minute {
            add(&mut open, sample.value);
        } else {
            add(&mut previous, sample.value);
        }
    }
    finish(&mut windows, previous);
    finish(&mut windows, open);
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
// Make one window for each minute that has samples. Seconds must not go down.
static std::expected<std::vector<Window>, OutOfOrder> summarize(std::span<const Sample> samples) {
    std::vector<Window> windows;
    Window open = start(0);
    std::uint32_t before = 0;
=======
// Add a window that can't change any more to the result, unless it has no samples.
static void finish(std::vector<Window> &windows, const Window &window) {
    if (window.count > 0) {
        windows.push_back(window);
    }
}

// Make one window for each minute that has samples. A sample may be up to 60 seconds late.
static std::expected<std::vector<Window>, OutOfOrder> summarize(std::span<const Sample> samples) {
    std::vector<Window> windows;
    // A late sample belongs to the newest minute or to the one before it.
    Window previous = start(0);
    Window open = start(0);
    std::uint32_t newest = 0;
>>>>>>>
<<<<<<<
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
=======
        if (sample.second < newest && newest - sample.second > 60) {
            return std::unexpected(OutOfOrder{row});
        }
        newest = std::max(newest, sample.second);
        std::uint32_t minute = sample.second / 60;
        if (minute > open.minute) {
            finish(windows, previous);
            previous = open;
            open = start(minute);
            if (previous.minute + 1 < minute) {
                finish(windows, previous);
                previous = start(minute - 1);
            }
        }
        add(minute == open.minute ? open : previous, sample.value);
    }
    finish(windows, previous);
    finish(windows, open);
>>>>>>>
''',
    "go": r'''
<<<<<<<
// Make one window for each minute that has samples. Seconds must not go down.
func summarize(samples []Sample) ([]Window, error) {
	var windows []Window
	open := start(0)
	before := uint32(0)
	for row, sample := range samples {
		if sample.second < before {
			return nil, OutOfOrder{row}
		}
		before = sample.second
		minute := sample.second / 60
		if minute != open.minute {
			if open.count > 0 {
				windows = append(windows, open)
			}
			open = start(minute)
		}
		add(&open, sample.value)
	}
	if open.count > 0 {
		windows = append(windows, open)
	}
	return windows, nil
}
=======
// Add a window that can't change any more to the result, unless it has no samples.
func finish(windows []Window, window Window) []Window {
	if window.count > 0 {
		windows = append(windows, window)
	}
	return windows
}

// Make one window for each minute that has samples. A sample may be up to 60 seconds late.
func summarize(samples []Sample) ([]Window, error) {
	var windows []Window
	// A late sample belongs to the newest minute or to the one before it.
	previous := start(0)
	open := start(0)
	newest := uint32(0)
	for row, sample := range samples {
		if sample.second < newest && newest-sample.second > 60 {
			return nil, OutOfOrder{row}
		}
		newest = max(newest, sample.second)
		minute := sample.second / 60
		if minute > open.minute {
			windows = finish(windows, previous)
			previous = open
			open = start(minute)
			if previous.minute+1 < minute {
				windows = finish(windows, previous)
				previous = start(minute - 1)
			}
		}
		if minute == open.minute {
			add(&open, sample.value)
		} else {
			add(&previous, sample.value)
		}
	}
	windows = finish(windows, previous)
	windows = finish(windows, open)
	return windows, nil
}
>>>>>>>
''',
}

CASES = {
    "late inside a minute": text([(100, 5), (110, 7), (105, 2)]),
    "late for the minute before": text([(50, 1), (70, 2), (55, 3), (80, 4)]),
    "late for a minute without samples": text([(10, 1), (200, 2), (150, 3), (210, 4)]),
    "late for minute 0": text([(75, 6), (30, 4), (80, 1)]),
    "60 seconds late": text([(130, 1), (70, 2)]),
    "60 seconds late at the end of a minute": text([(50, 1), (119, 2), (59, 3), (120, 4)]),
    "61 seconds late": text([(130, 1), (69, 2)]),
    "60 seconds late at a minute": text([(120, 1), (60, 2), (60, 3)]),
    "61 seconds late at a minute": text([(120, 1), (59, 2)]),
    "61 seconds late in the minute before": text([(179, 1), (118, 2)]),
    "late samples don't lower the newest second": text([(200, 1), (150, 2), (100, 3)]),
    "each one a little later": text([(200, 1), (180, 2), (160, 3), (140, 4), (141, 5)]),
    "both open minutes end at once": text([(50, 1), (65, 2), (55, 3), (500, 4), (445, 5), (9000, 6)]),
    "one minute later twice": text([(59, 1), (60, 2), (120, 3), (61, 4), (180, 5), (121, 6)]),
    "close to second 0": text([(60, 1), (0, 2), (59, 3)]),
    "late at the last second": text([(TOP, 1), (TOP - 60, 2), (TOP - 1, 3)]),
    "too late at the last second": text([(TOP, 1), (TOP - 61, 2)]),
    "total clamps with a late sample": text([(50, TOP), (65, 3), (40, 1), (66, 4)]),
    "late low and high": text([(70, 5), (130, 5), (80, 0), (90, 9), (131, 1)]),
    "first mistake wins": text([(300, 1), (239, 1), (0, 1)]),
    "too late after a jump": text([(10, 1), (20, 2), (4000, 3), (15, 4)]),
    "nothing": b"",
}


def model(data):
    fields = list(map(int, data.split()))
    rows = list(zip(fields[::2], fields[1::2], strict=True))
    for row in range(1, len(rows)):
        if max(second for second, _ in rows[:row]) - rows[row][0] > 60:
            return f"out of order at row {row}\n", 1
    minutes = {}
    for second, value in rows:
        minutes.setdefault(second // 60, []).append(value)
    return "".join(f"{minute} {len(values)} {min(values)} {max(values)} {min(sum(values), TOP)}\n"
                   for minute, values in sorted(minutes.items())), 0


def random_case(rng):
    newest = rng.choice([0, 30, 60, 5000, TOP - 300])
    top = rng.choice([10, 10, 2**31, TOP])
    rows = []
    for _ in range(rng.randrange(2, 14)):
        newest = min(newest + rng.choice([0, 0, 1, 7, 25, 59, 60, 61, 130, 700]), TOP)
        late = rng.choice([0, 0, 1, 20, 45, 59, 60, 60])
        rows.append((max(newest - late, 0) if rows else newest, rng.randint(0, top)))
    if rng.random() < 0.35:
        row = rng.randrange(1, len(rows))
        newest = max(second for second, _ in rows[:row])
        rows[row] = max(newest - rng.choice([61, 61, 62, 90, 121, 5000]), 0), rng.randint(0, top)
    return text(rows)
