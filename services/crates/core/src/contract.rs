//! What an answer may say. Decided here and in the trade's pack, never by the model.
use crate::{assistant::numbers, knowledge::Hit, search::tokens};

/// Groups of words ("discount", "छूट") that an answer may use only if its source uses one of them too.
pub type Claims = Vec<Vec<String>>;

/// Changes whenever these rules or the trade's pack change, so traces stay comparable.
pub fn version(pack: &str) -> String {
    let rules = include_str!("contract.rs").replace('\r', "");
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for b in rules.bytes().chain(pack.replace('\r', "").bytes()) {
        h = (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3);
    }
    format!("{h:016x}")
}

/// Columns a customer must never see. They are dropped before indexing, so no model ever holds them.
pub fn private_column(name: &str) -> bool {
    const WORDS: [&str; 12] = [
        "cost", "costing", "margin", "profit", "supplier", "vendor", "purchase", "landed", "commission", "markup",
        "internal", "private",
    ];
    tokens(name).iter().any(|w| WORDS.contains(&w.as_str()))
}

/// A catalogue row's product: the value of its first "key: value" pair.
fn product(h: &Hit) -> Option<String> {
    let (first, _) = h.text.split_once(';')?;
    let name = first.split_once(':')?.1.trim().to_lowercase();
    (!name.is_empty()).then_some(name)
}

/// Why this answer may not be sent, or None if every number and claim is backed by the right source.
pub fn breach(answer: &str, question: &str, hits: &[Hit], claims: &Claims) -> Option<String> {
    let mut names: Vec<String> = hits.iter().filter_map(product).collect();
    names.sort_by_key(|n| std::cmp::Reverse(n.len()));
    names.dedup();
    let asked = mentions(&question.to_lowercase(), &names);
    let mut current = match asked.as_slice() {
        [(_, one)] => Some(one.clone()),
        _ => None,
    };
    for sentence in sentences(&answer.to_lowercase()) {
        let found = mentions(&sentence, &names);
        let mut parts = vec![];
        if found.is_empty() {
            parts.push((current.clone(), sentence.as_str()));
        }
        for (i, (at, name)) in found.iter().enumerate() {
            let start = if i == 0 { 0 } else { *at };
            let end = found.get(i + 1).map_or(sentence.len(), |x| x.0);
            parts.push((Some(name.clone()), &sentence[start..end]));
            current = Some(name.clone());
        }
        for (name, part) in parts {
            if let Some(why) = wrong(part, name.as_deref(), hits, claims) {
                return Some(why);
            }
        }
    }
    None
}

fn wrong(part: &str, name: Option<&str>, hits: &[Hit], claims: &Claims) -> Option<String> {
    let about = |h: &&Hit| match (name, product(h)) {
        (Some(n), Some(p)) => n == p,
        _ => true, // policies and free text apply to every product
    };
    // A word only some products have ("cotton") rules out the others, even when no full name was said.
    let said = tokens(part);
    let products: Vec<Vec<String>> = hits.iter().filter_map(product).map(|p| tokens(&p)).collect();
    let fits = |h: &&Hit| match product(h) {
        None => true,
        Some(p) => {
            let mine = tokens(&p);
            !said.iter().any(|w| !mine.contains(w) && products.iter().any(|o| o.contains(w)))
        }
    };
    let sources: Vec<&Hit> = hits.iter().filter(about).filter(fits).collect();
    let used = numbers(part);
    let covers = |h: &&Hit| {
        let known = numbers(&format!("{} {}", h.title, h.text));
        used.iter().all(|n| known.contains(n))
    };
    if !used.is_empty() && !sources.iter().any(covers) {
        return Some(format!("{}: numbers {}", name.unwrap_or("answer"), used.join(", ")));
    }
    for group in claims {
        let said = group.iter().find(|w| says(part, w));
        let backed = sources.iter().any(|h| group.iter().any(|w| says(&h.text.to_lowercase(), w)));
        if let (Some(w), false) = (said, backed) {
            return Some(format!("{}: {w}", name.unwrap_or("answer")));
        }
    }
    None
}

/// Whole words, allowing endings ("discount" matches "discounts"). `w` may be a phrase.
fn says(text: &str, w: &str) -> bool {
    let (text, w) = (tokens(text).join(" "), tokens(w).join(" "));
    format!(" {text}").contains(&format!(" {w}"))
}

/// (byte position, product) for each product named, longest name first at each place.
fn mentions(text: &str, names: &[String]) -> Vec<(usize, String)> {
    let mut out: Vec<(usize, String)> = vec![];
    let mut at = 0;
    while at < text.len() {
        match names.iter().find(|n| text[at..].starts_with(n.as_str())) {
            Some(n) => {
                out.push((at, n.clone()));
                at += n.len();
            }
            None => at += text[at..].chars().next().map_or(1, char::len_utf8),
        }
    }
    out
}

/// Split on line ends and full stops, but not inside "1.5".
fn sentences(text: &str) -> Vec<String> {
    let c: Vec<char> = text.chars().collect();
    let (mut out, mut cur) = (vec![], String::new());
    for (i, x) in c.iter().enumerate() {
        let decimal = *x == '.' && c.get(i + 1).is_some_and(|n| n.is_numeric());
        cur.push(*x);
        if matches!(x, '\n' | '!' | '?' | '।') || (*x == '.' && !decimal) {
            out.push(std::mem::take(&mut cur));
        }
    }
    out.push(cur);
    out.retain(|s| !s.trim().is_empty());
    out
}

/// The business's own rows for the products asked about, word for word. Nothing here comes from a model.
pub fn own_words(question: &str, hits: &[Hit]) -> Option<String> {
    let rows: Vec<String> = best_rows(question, hits).iter().take(3).map(|h| format!("• {}", h.text.replace("; ", ", "))).collect();
    (!rows.is_empty()).then(|| rows.join("\n"))
}

/// The products a question is about, best match first, from the shop's own rows.
pub fn asked_products(question: &str, hits: &[Hit]) -> Vec<String> {
    let mut out = vec![];
    let mut seen = std::collections::HashSet::new();
    for name in matching_rows(question, hits, product_name).iter().filter_map(|h| product_name(h)) {
        if seen.insert(crate::media::slug(&name)) {
            out.push(name); // the first spelling in the catalogue wins
        }
    }
    out
}

/// The product named by a catalogue row, in the shop's own spelling.
pub fn product_name(h: &Hit) -> Option<String> {
    h.text.split("; ").find_map(|cell| {
        let (field, value) = cell.split_once(':')?;
        let field = field.trim().to_ascii_lowercase();
        let name = value.trim();
        (matches!(field.as_str(), "item" | "item name" | "product" | "product name" | "name")
            && !name.is_empty()).then(|| name.to_string())
    })
}

fn best_rows<'a>(question: &str, hits: &'a [Hit]) -> Vec<&'a Hit> {
    matching_rows(question, hits, product)
}

fn matching_rows<'a>(question: &str, hits: &'a [Hit], name_of: fn(&Hit) -> Option<String>) -> Vec<&'a Hit> {
    let asked = tokens(question);
    let score = |h: &Hit| {
        let name = tokens(&name_of(h).unwrap_or_default());
        name.iter().filter(|w| asked.iter().any(|a| a.strip_suffix('s').unwrap_or(a) == w.strip_suffix('s').unwrap_or(w))).count()
    };
    let Some(best) = hits.iter().map(score).max().filter(|n| *n > 0) else { return vec![] };
    hits.iter().filter(|h| score(h) == best).collect()
}
