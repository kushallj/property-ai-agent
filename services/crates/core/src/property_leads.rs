//! Explainable property lead scoring. Inputs contain signals rather than contact details.
use serde::{Deserialize, Serialize};

#[derive(Default, Deserialize)]
#[serde(default)]
pub struct Signals {
    pub timeline_months: Option<i64>,
    pub timeline: Option<String>,
    pub budget: Option<String>,
    pub match_count: usize,
    pub above_budget: bool,
    pub financing: Option<String>,
    pub wants_visit: bool,
    pub video_visit: bool,
    pub has_locality: bool,
    pub has_city: bool,
    pub has_bhk: bool,
    pub has_purpose_or_readiness: bool,
    pub has_phone: bool,
    pub has_name: bool,
    pub human_turns: usize,
}

#[derive(Serialize)]
pub struct Factor {
    factor: &'static str,
    points: u8,
    max: u8,
    reason: String,
}

#[derive(Serialize)]
pub struct Score {
    total: u8,
    band: &'static str,
    factors: Vec<Factor>,
    next_action: &'static str,
}

pub fn score(s: Signals) -> Score {
    let mut factors = Vec::with_capacity(6);
    let mut add = |factor, points, max, reason| {
        factors.push(Factor {
            factor,
            points,
            max,
            reason,
        })
    };
    let timeline = s.timeline.filter(|text| !text.is_empty());
    let (points, reason) = match s.timeline_months {
        None if timeline.is_none() => (0, "Not asked yet".into()),
        None => (8, timeline.unwrap_or_default()),
        Some(months) => {
            let points = match months {
                ..=2 => 25,
                3..=4 => 18,
                5..=6 => 10,
                7..=12 => 5,
                _ => 3,
            };
            (
                points,
                timeline.unwrap_or_else(|| format!("{months} months")),
            )
        }
    };
    add("Timeline", points, 25, reason);

    let (points, reason) = match s.budget {
        None => (0, "Budget not shared".into()),
        Some(budget) if s.match_count == 0 => (6, format!("Budget up to {budget}, no stock yet")),
        Some(_) if s.above_budget => (10, "Closest options are above budget".into()),
        Some(budget) => (20, format!("{} listings within {budget}", s.match_count)),
    };
    add("Budget fit", points, 20, reason);

    let (points, reason) = match s.financing.as_deref() {
        Some("ready") => (15, "Loan sanctioned / own funds"),
        Some("needs_loan") => (9, "Needs a home loan"),
        _ => (3, "Unknown"),
    };
    add("Financing", points, 15, reason.into());

    let mut intent = 3 * u8::from(s.has_bhk) + 3 * u8::from(s.has_purpose_or_readiness);
    let mut reasons = Vec::new();
    if s.wants_visit {
        intent += 8;
        reasons.push(if s.video_visit {
            "asked for a video tour"
        } else {
            "asked for a site visit"
        });
    }
    if s.has_locality {
        intent += 4;
        reasons.push("specific locality");
    } else if s.has_city {
        intent += 2;
        reasons.push("city only");
    }
    let reason = if reasons.is_empty() {
        "No signals yet".into()
    } else {
        reasons.join(", ")
    };
    add("Buying intent", intent.min(20), 20, reason);

    let (points, reason) = if s.has_phone {
        (5, "Number known")
    } else {
        (1, "No number yet")
    };
    let name_note = if s.has_name { " + name" } else { "" };
    add(
        "Contact info",
        points + 3 * u8::from(s.has_name),
        10,
        format!("{reason}{name_note}"),
    );
    add(
        "Engagement",
        (s.human_turns.min(5) * 2) as u8,
        10,
        format!("{} messages", s.human_turns),
    );

    let total = factors.iter().map(|factor| factor.points).sum();
    let (band, next_action) = match total {
        75.. => ("Hot", "Call within the hour and lock a site visit."),
        50..=74 => ("Warm", "Keep sharing matches and offer visit slots."),
        _ => ("Cold", "Add to the weekly shortlist message."),
    };
    Score {
        total,
        band,
        factors,
        next_action,
    }
}
