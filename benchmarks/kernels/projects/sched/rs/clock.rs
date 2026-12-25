// Read a text that is all digits. The caller limits its length.
fn digits(text: &str) -> Option<u32> {
    let mut n = 0;
    for c in text.chars() {
        n = n * 10 + c.to_digit(10)?;
    }
    Some(n)
}

// Read a number with one or two digits and no leading zero.
fn number(text: &str) -> Option<u32> {
    if text.is_empty() || text.len() > 2 || text.len() == 2 && text.starts_with('0') {
        return None;
    }
    digits(text)
}

// Read the two digits of a minute, 00 to 59.
fn minute(text: &str) -> Option<u32> {
    if text.len() != 2 {
        return None;
    }
    digits(text).filter(|&n| n < 60)
}

// Read a time on day 1, such as 9:05.
pub fn read_time(text: &str) -> Option<u32> {
    let (hours, rest) = text.split_once(':')?;
    let hours = number(hours).filter(|&n| n < 24)?;
    Some(hours * 60 + minute(rest)?)
}

// Read a duration, such as 45m, 2h or 1h05m.
pub fn read_duration(text: &str) -> Option<u32> {
    let Some((hours, rest)) = text.split_once('h') else {
        return number(text.strip_suffix('m')?).filter(|&n| n > 0 && n < 60);
    };
    let hours = number(hours).filter(|&n| n > 0)?;
    if rest.is_empty() {
        return Some(hours * 60);
    }
    Some(hours * 60 + minute(rest.strip_suffix('m')?)?)
}

// Show a time, such as 9:05 or day 2 0:30.
pub fn show_time(minutes: u32) -> String {
    let time = format!("{}:{:02}", minutes / 60 % 24, minutes % 60);
    if minutes < 1440 {
        return time;
    }
    format!("day {} {time}", minutes / 1440 + 1)
}

// Show a duration in its shortest form, such as 45m, 2h or 1h05m.
pub fn show_duration(minutes: u32) -> String {
    match (minutes / 60, minutes % 60) {
        (0, rest) => format!("{rest}m"),
        (hours, 0) => format!("{hours}h"),
        (hours, rest) => format!("{hours}h{rest:02}m"),
    }
}
