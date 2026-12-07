//! Rupees, the Indian way: whole paise in code, "1,20,000.50" and "One Lakh Twenty Thousand" on paper.

/// Money is counted in paise, so no total is ever off by a rounding error.
pub type Paise = u64;

/// "245", "1,250.50", "₹ 2,400/-" or "Rs. 99.9" as paise. None if there is no amount.
pub fn parse(text: &str) -> Option<Paise> {
    let start = text.find(|c: char| c.is_ascii_digit())?;
    let mut digits = String::new();
    let mut seen_point = false;
    let rest: Vec<char> = text[start..].chars().collect();
    for (i, c) in rest.iter().enumerate() {
        match c {
            '0'..='9' => digits.push(*c),
            ',' if rest.get(i + 1).is_some_and(char::is_ascii_digit) => {}
            '.' if !seen_point && rest.get(i + 1).is_some_and(char::is_ascii_digit) => {
                seen_point = true;
                digits.push('.');
            }
            _ => break,
        }
    }
    let (whole, frac) = digits.split_once('.').unwrap_or((&digits, ""));
    let whole: u64 = whole.parse().ok()?;
    let frac: String = frac.chars().chain("00".chars()).take(2).collect();
    whole.checked_mul(100)?.checked_add(frac.parse().ok()?)
}

/// "12,34,567.50": the last three digits, then pairs.
pub fn inr(p: Paise) -> String {
    let (rupees, paise) = (p / 100, p % 100);
    format!("{}.{paise:02}", inr_rupees(rupees))
}

pub fn inr_rupees(rupees: u64) -> String {
    let s = rupees.to_string();
    if s.len() <= 3 {
        s
    } else {
        let (head, tail) = s.split_at(s.len() - 3);
        let mut parts: Vec<String> = vec![];
        let head: Vec<char> = head.chars().collect();
        let mut end = head.len();
        while end > 0 {
            let start = end.saturating_sub(2);
            parts.push(head[start..end].iter().collect());
            end = start;
        }
        parts.reverse();
        format!("{},{tail}", parts.join(","))
    }
}

/// "Rupees One Lakh Twenty Thousand and Fifty Paise Only", as written on an Indian bill or cheque.
pub fn words(p: Paise) -> String {
    let (rupees, paise) = (p / 100, p % 100);
    let mut out = format!("Rupees {}", if rupees == 0 { "Zero".into() } else { indian(rupees) });
    if paise > 0 {
        out += &format!(" and {} Paise", below_hundred(paise));
    }
    out + " Only"
}

fn indian(n: u64) -> String {
    let mut parts = vec![];
    let crore = n / 10_000_000;
    if crore > 0 {
        // Above 99 crore the crores themselves are said in lakhs and thousands: "Two Hundred Crore".
        parts.push(format!("{} Crore", indian(crore)));
    }
    let rest = n % 10_000_000;
    for (size, name) in [(100_000, "Lakh"), (1_000, "Thousand"), (100, "Hundred")] {
        let k = rest / size % if size == 100 { 10 } else { 100 };
        if k > 0 {
            parts.push(format!("{} {name}", below_hundred(k)));
        }
    }
    if rest % 100 > 0 {
        parts.push(below_hundred(rest % 100));
    }
    parts.join(" ")
}

fn below_hundred(n: u64) -> String {
    const ONES: [&str; 20] = [
        "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
        "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
    ];
    const TENS: [&str; 10] = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];
    match n {
        0..=19 => ONES[n as usize].into(),
        _ if n % 10 == 0 => TENS[(n / 10) as usize].into(),
        _ => format!("{} {}", TENS[(n / 10) as usize], ONES[(n % 10) as usize]),
    }
}

/// `amount` times `pct` per cent, rounded to the nearest paisa (half away from zero).
/// Results above the representable range saturate at `Paise::MAX`.
pub fn percent(amount: Paise, pct_hundredths: u64) -> Paise {
    let rounded = (u128::from(amount) * u128::from(pct_hundredths) + 5_000) / 10_000;
    Paise::try_from(rounded).unwrap_or(Paise::MAX)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn amounts_in_words_follow_lakh_and_crore() {
        assert_eq!(words(0), "Rupees Zero Only");
        assert_eq!(words(100), "Rupees One Only");
        assert_eq!(words(1_250_00), "Rupees One Thousand Two Hundred Fifty Only");
        assert_eq!(words(1_20_000_50), "Rupees One Lakh Twenty Thousand and Fifty Paise Only");
        assert_eq!(words(12_862_50), "Rupees Twelve Thousand Eight Hundred Sixty Two and Fifty Paise Only");
        assert_eq!(words(5_07_00_015_00), "Rupees Five Crore Seven Lakh Fifteen Only");
        assert_eq!(words(250_00_00_000_00), "Rupees Two Hundred Fifty Crore Only");
        assert_eq!(words(1_011_00), "Rupees One Thousand Eleven Only");
    }
    #[test]
    fn indian_grouping() {
        assert_eq!(inr(0), "0.00");
        assert_eq!(inr(999_00), "999.00");
        assert_eq!(inr(1_000_00), "1,000.00");
        assert_eq!(inr(1_23_456_70), "1,23,456.70");
        assert_eq!(inr(12_34_56_789_05), "12,34,56,789.05");
    }
    #[test]
    fn prices_as_written_in_price_lists() {
        assert_eq!(parse("245"), Some(245_00));
        assert_eq!(parse("₹ 1,250.5/-"), Some(1_250_50));
        assert_eq!(parse("Rs. 99.99 per pc"), Some(99_99));
        assert_eq!(parse("1,20,000"), Some(1_20_000_00));
        assert_eq!(parse("on request"), None);
        assert_eq!(parse("245."), Some(245_00));
    }
    #[test]
    fn percent_rounds_to_the_paisa() {
        assert_eq!(percent(12_250_00, 500), 612_50);
        assert_eq!(percent(333, 500), 17); // 16.65 paise
        assert_eq!(percent(1_00, 250), 3); // 2.5 rounds up
        assert_eq!(percent(Paise::MAX, 1), 1_844_674_407_370_955);
        assert_eq!(percent(Paise::MAX, 10_000), Paise::MAX);
        assert_eq!(percent(Paise::MAX, u64::MAX), Paise::MAX);
    }
}
