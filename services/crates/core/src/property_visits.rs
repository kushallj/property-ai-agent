//! Property visit checks. Approvals and calendar writes belong to the caller.
use chrono::{Datelike, Days, NaiveDate, NaiveDateTime};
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
        .any(|busy| slot.start < busy.end && busy.start < slot.end)
    {
        return Some("That slot is already booked.".into());
    }
    None
}
