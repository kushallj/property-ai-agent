//! Property search and customer-facing facts derived from broker inventory.
use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize)]
pub struct Listing {
    pub listing_id: String,
    pub project: String,
    pub city: String,
    pub locality: String,
    pub bhk: u32,
    pub price_inr: u64,
    pub carpet_sqft: u64,
    pub ready_to_move: u8,
}

#[derive(Deserialize)]
pub struct Criteria {
    pub city: String,
    pub locality: Option<String>,
    pub bhk: u32,
    pub min_price: Option<u64>,
    pub max_price: u64,
    #[serde(default)]
    pub ready_to_move: bool,
}

#[derive(Serialize)]
pub struct Search {
    pub matches: Vec<Listing>,
    pub note: String,
    pub reply: String,
}

pub fn find(criteria: Criteria, listings: Vec<Listing>) -> crate::Result<Search> {
    let city = criteria.city.trim();
    let locality = criteria.locality.as_deref().unwrap_or_default().trim();
    let min = criteria.min_price.unwrap_or(0);
    let max = criteria.max_price;
    if city.is_empty() || criteria.bhk == 0 || max == 0 || min > max {
        return Err(crate::Error::Invalid(
            "Enter a city, BHK and valid budget range.".into(),
        ));
    }
    let local = locality.to_lowercase();
    let city_key = city.to_lowercase();
    let target = min + (max - min) / 2;
    let stretch = max.saturating_add(max / 20);
    let mut candidates: Vec<_> = listings
        .into_iter()
        .filter(|row| {
            row.city.to_lowercase() == city_key
                && row.bhk == criteria.bhk
                && (!criteria.ready_to_move || row.ready_to_move == 1)
        })
        .collect();
    let tier = |row: &Listing| {
        if row.price_inr > stretch {
            2
        } else if !local.is_empty() && !row.locality.to_lowercase().contains(&local) {
            1
        } else {
            0
        }
    };
    candidates.sort_by(|a, b| {
        let rank = |row: &Listing| {
            let t = tier(row);
            (
                t,
                if t == 2 {
                    row.price_inr
                } else {
                    row.price_inr.abs_diff(target)
                },
            )
        };
        rank(a)
            .cmp(&rank(b))
            .then_with(|| a.listing_id.cmp(&b.listing_id))
    });
    let Some(best) = candidates.first().map(tier) else {
        return Ok(Search {
            matches: vec![],
            note: "no listings match".into(),
            reply: "I couldn’t find a matching listing. Are you flexible on locality or budget?"
                .into(),
        });
    };
    let note = match best {
        2 => "nothing within budget, these are the closest above it".into(),
        1 => format!("nothing in {locality} right now, these are elsewhere in {city}"),
        _ if !local.is_empty() => format!("in {locality}"),
        _ => String::new(),
    };
    let matches: Vec<_> = candidates
        .into_iter()
        .take_while(|row| tier(row) == best)
        .take(3)
        .collect();
    let mut lines = vec![];
    if !note.is_empty() {
        lines.push(format!("Property search ({note}):"));
    }
    lines.extend(matches.iter().map(|row| {
        let price = crate::money::inr_rupees(row.price_inr);
        let stretch_note = if row.price_inr > max {
            " (above budget)"
        } else {
            ""
        };
        format!(
            "{} | {}, {} | {} BHK | {} sq ft carpet | ₹{price}{stretch_note}",
            row.project, row.locality, row.city, row.bhk, row.carpet_sqft
        )
    }));
    Ok(Search {
        matches,
        note,
        reply: lines.join("\n"),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn criteria() -> Criteria {
        Criteria {
            city: "Pune".into(),
            locality: Some("Baner".into()),
            bhk: 3,
            min_price: Some(8_000_000),
            max_price: 10_000_000,
            ready_to_move: true,
        }
    }

    fn listing(id: &str, locality: &str, price_inr: u64) -> Listing {
        Listing {
            listing_id: id.into(),
            project: id.into(),
            city: "Pune".into(),
            locality: locality.into(),
            bhk: 3,
            price_inr,
            carpet_sqft: 1_250,
            ready_to_move: 1,
        }
    }

    #[test]
    fn filters_before_ranking_and_labels_every_budget_stretch() {
        let mut wrong_city = listing("Wrong city", "Baner", 9_000_000);
        wrong_city.city = "Mumbai".into();
        let mut wrong_bhk = listing("Wrong BHK", "Baner", 9_000_000);
        wrong_bhk.bhk = 2;
        let mut unfinished = listing("Unfinished", "Baner", 9_000_000);
        unfinished.ready_to_move = 0;
        let result = find(
            criteria(),
            vec![
                wrong_city,
                wrong_bhk,
                unfinished,
                listing("Elsewhere", "Wakad", 9_000_000),
                listing("Within budget", "Baner", 9_800_000),
                listing("Stretch", "Baner", 10_400_000),
            ],
        )
        .unwrap();
        assert_eq!(
            result
                .matches
                .iter()
                .map(|row| row.listing_id.as_str())
                .collect::<Vec<_>>(),
            ["Within budget", "Stretch"]
        );
        assert!(result.reply.contains("₹1,04,00,000 (above budget)"));
        assert!(!result.reply.contains("Elsewhere"));
    }

    #[test]
    fn explains_fallbacks_and_rejects_a_reversed_budget() {
        let other = find(criteria(), vec![listing("Elsewhere", "Wakad", 9_000_000)]).unwrap();
        assert!(other.note.contains("elsewhere in Pune"));
        let above = find(
            criteria(),
            vec![
                listing("Expensive", "Baner", 13_000_000),
                listing("Closest", "Wakad", 11_000_000),
            ],
        )
        .unwrap();
        assert_eq!(above.matches[0].listing_id, "Closest");
        assert!(above.note.contains("closest above"));
        assert!(find(criteria(), vec![]).unwrap().matches.is_empty());
        let invalid = Criteria {
            min_price: Some(11_000_000),
            ..criteria()
        };
        assert!(find(invalid, vec![]).is_err());
    }
}
