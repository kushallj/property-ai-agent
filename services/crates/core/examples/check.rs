//! Used by backend/eval/report.py: reads {"answer","question","sources"} lines, prints what the contract decides.
use biz_core::{assistant::Pack, contract, knowledge::Hit};
use std::io::BufRead;
fn main() {
    let pack: Pack = serde_json::from_str(include_str!("../../../packs/garments.json")).expect("pack");
    for line in std::io::stdin().lock().lines() {
        let v: serde_json::Value = serde_json::from_str(&line.expect("utf-8")).expect("json");
        let text = |k: &str| v[k].as_str().unwrap_or_default().to_string();
        let hits: Vec<Hit> = v["sources"].as_array().into_iter().flatten()
            .map(|s| Hit { doc_id: "d".into(), title: "Price list".into(), text: s.as_str().unwrap_or_default().into() }).collect();
        let (a, q) = (text("answer"), text("question"));
        let why = if a.contains("UNKNOWN") { None } else { contract::breach(&a, &q, &hits, &pack.claims) };
        println!("{}", serde_json::json!({"why": why, "own": contract::own_words(&q, &hits)}));
    }
}
