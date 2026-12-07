//! Property visit checks. Approvals and calendar writes belong to the caller.
use chrono::{Datelike, Days, NaiveDate, NaiveDateTime, TimeDelta};
use serde::Deserialize;

const DAYS: [&str; 7] = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
];

#[derive(Deserialize)]
pub struct RequestedDay {
    pub booked: NaiveDate,
    pub today: NaiveDate,
    pub weekdays: Vec<u8>,
    pub tomorrow: bool,
}

pub fn day_conflict(request: RequestedDay) -> crate::Result<Option<String>> {
    if request.weekdays.iter().any(|&day| day >= 7) {
        return Err(crate::Error::Invalid("Invalid weekday.".into()));
    }
    let booked = request.booked.weekday().num_days_from_monday() as u8;
    let today = request.today.weekday().num_days_from_monday() as u8;
    if let Some(&day) = request.weekdays.first() {
        if request.weekdays.contains(&booked) {
            return Ok(None);
        }
        let days = (day + 6 - today) % 7 + 1;
        let next = after(request.today, u64::from(days))?;
        return Ok(Some(format!(
            "The customer said {}; the next one is {next}.",
            DAYS[usize::from(day)]
        )));
    }
    if request.tomorrow {
        let next = after(request.today, 1)?;
        if request.booked != next {
            return Ok(Some(format!(
                "The customer said tomorrow, which is {next}."
            )));
        }
    }
    Ok(None)
}

fn after(date: NaiveDate, days: u64) -> crate::Result<NaiveDate> {
    date.checked_add_days(Days::new(days))
        .ok_or_else(|| crate::Error::Invalid("Visit date is out of range.".into()))
}

#[derive(Deserialize)]
pub struct Slot {
    pub start: NaiveDateTime,
    pub end: NaiveDateTime,
    pub now: NaiveDateTime,
    pub opens: NaiveDateTime,
    pub closes: NaiveDateTime,
    pub occupied: Vec<Interval>,
}

#[derive(Deserialize)]
pub struct Interval {
    pub start: NaiveDateTime,
    pub end: NaiveDateTime,
}

pub fn slot_conflict(slot: Slot) -> Option<String> {
    if slot.end <= slot.start {
        return Some("The visit must end after it starts.".into());
    }
    if slot.start <= slot.now {
        return Some("That time has already passed.".into());
    }
    if slot.start < slot.opens || slot.end > slot.closes {
        return Some(format!(
            "Visits run {} to {} IST.",
            slot.opens.format("%H:%M"),
            slot.closes.format("%H:%M")
        ));
    }
    if slot
        .occupied
        .iter()
        .any(|busy| overlaps(slot.start, slot.end, busy))
    {
        return Some("That slot is already booked.".into());
    }
    None
}

#[derive(Deserialize)]
pub struct Availability {
    pub now: NaiveDateTime,
    pub opens: NaiveDateTime,
    pub closes: NaiveDateTime,
    pub duration_minutes: u32,
    pub occupied: Vec<Interval>,
}

pub fn available_slots(day: Availability) -> crate::Result<Vec<NaiveDateTime>> {
    if day.occupied.iter().any(|busy| busy.end <= busy.start) {
        return Err(crate::Error::Invalid("Busy intervals must end after they start.".into()));
    }
    if day.opens.date() != day.closes.date()
        || day.opens >= day.closes
        || !(1..=1_440).contains(&day.duration_minutes)
    {
        return Err(crate::Error::Invalid(
            "Invalid visit availability window.".into(),
        ));
    }
    let duration = TimeDelta::minutes(i64::from(day.duration_minutes));
    let mut free = Vec::new();
    let mut start = day.opens;
    while start < day.closes {
        let Some(end) = start.checked_add_signed(duration) else {
            break;
        };
        if end > day.closes {
            break;
        }
        if start > day.now && !day.occupied.iter().any(|busy| overlaps(start, end, busy)) {
            free.push(start);
        }
        let Some(next) = start.checked_add_signed(TimeDelta::hours(1)) else {
            break;
        };
        start = next;
    }
    Ok(free)
}

fn overlaps(start: NaiveDateTime, end: NaiveDateTime, busy: &Interval) -> bool {
    start < busy.end && busy.start < end
}
