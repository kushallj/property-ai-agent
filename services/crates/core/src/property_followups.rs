//! Select fresh listings for weekly follow-ups without access to buyer contacts.
use std::collections::HashSet;

use serde::Deserialize;

#[derive(Deserialize)]
pub struct Shortlist {
    matches: Vec<String>,
    already_sent: HashSet<String>,
    above_budget: bool,
}

pub fn select(batches: Vec<Shortlist>) -> Vec<Vec<String>> {
    batches
        .into_iter()
        .map(|mut row| {
            if row.above_budget {
                return vec![];
            }
            row.matches
                .into_iter()
                .filter(|id| row.already_sent.insert(id.clone()))
                .take(2)
                .collect()
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn preserves_order_and_skips_seen_duplicate_and_over_budget_matches() {
        let rows = serde_json::from_value(json!([
            {"matches":["seen","fresh-2","fresh-2","fresh-1","last"],"already_sent":["seen"],"above_budget":false},
            {"matches":["expensive"],"already_sent":[],"above_budget":true},
            {"matches":["seen"],"already_sent":["seen"],"above_budget":false}
        ])).unwrap();
        assert_eq!(
            select(rows),
            vec![
                vec!["fresh-2".to_string(), "fresh-1".to_string()],
                vec![],
                vec![]
            ]
        );
    }
}
