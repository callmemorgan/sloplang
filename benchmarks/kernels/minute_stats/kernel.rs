struct Sample {
    second: u32,
    value: u32,
}

struct Window {
    count: usize,
    minute: u32,
    low: u32,
    high: u32,
    total: u32,
}

struct OutOfOrder {
    row: usize,
}

// Open an empty window for one minute.
fn start(minute: u32) -> Window {
    Window {
        count: 0,
        minute,
        low: u32::MAX,
        high: 0,
        total: 0,
    }
}

// Add one sample to a window. A total that no longer fits stays at the largest u32.
fn add(window: &mut Window, value: u32) {
    window.count += 1;
    window.low = window.low.min(value);
    window.high = window.high.max(value);
    window.total = window.total.saturating_add(value);
}

// Make one window for each minute that has samples. Seconds must not go down.
fn summarize(samples: &[Sample]) -> Result<Vec<Window>, OutOfOrder> {
    let mut windows = Vec::new();
    let mut open = start(0);
    let mut before = 0;
    for (row, sample) in samples.iter().enumerate() {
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
    Ok(windows)
}

// Program
fn read(text: &str) -> Vec<Sample> {
    let fields: Vec<u32> = text
        .split_whitespace()
        .map(|n| n.parse().unwrap())
        .collect();
    fields
        .chunks(2)
        .map(|x| Sample {
            second: x[0],
            value: x[1],
        })
        .collect()
}

fn main() {
    let text = std::io::read_to_string(std::io::stdin()).unwrap();
    match summarize(&read(&text)) {
        Ok(windows) => {
            for w in windows {
                println!("{} {} {} {} {}", w.minute, w.count, w.low, w.high, w.total);
            }
        }
        Err(e) => {
            println!("out of order at row {}", e.row);
            std::process::exit(1);
        }
    }
}
