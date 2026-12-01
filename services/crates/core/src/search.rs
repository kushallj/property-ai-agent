//! Hybrid search over one tenant's chunks: BM25 + vectors, fused by rank.
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Chunk {
    pub doc_id: String,
    pub title: String,
    pub text: String,
    #[serde(default)]
    pub vector: Vec<f32>,
}

/// Lower-cased words. Indic vowel signs and viramas stay inside the word.
pub fn tokens(text: &str) -> Vec<String> {
    let word = |c: char| {
        c.is_alphanumeric() || (('\u{0900}'..='\u{0DFF}').contains(&c) && !matches!(c, '।' | '॥'))
    };
    text.split(|c| !word(c))
        .filter(|w| !w.is_empty())
        .map(str::to_lowercase)
        .collect()
}

/// Split on line breaks, packing lines into chunks of about `max` characters.
pub fn split(text: &str, max: usize) -> Vec<String> {
    let mut out: Vec<String> = vec![];
    for line in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        let chars: Vec<char> = line.chars().collect();
        for piece in chars.chunks(max) {
            let piece: String = piece.iter().collect();
            match out.last_mut() {
                Some(last) if last.chars().count() + piece.chars().count() < max => {
                    last.push('\n');
                    last.push_str(&piece);
                }
                _ => out.push(piece),
            }
        }
    }
    out
}

#[derive(Default)]
pub struct Index {
    pub chunks: Vec<Chunk>,
    postings: HashMap<String, Vec<(u32, u32)>>,
    lengths: Vec<u32>,
    average: f32,
}

impl Index {
    pub fn build(mut chunks: Vec<Chunk>) -> Self {
        let mut postings: HashMap<String, Vec<(u32, u32)>> = HashMap::new();
        let mut lengths = vec![];
        for (i, c) in chunks.iter_mut().enumerate() {
            normalise(&mut c.vector);
            let words = tokens(&format!("{} {}", c.title, c.text));
            lengths.push(words.len() as u32);
            let mut counts: HashMap<String, u32> = HashMap::new();
            for w in words {
                *counts.entry(w).or_default() += 1;
            }
            for (w, n) in counts {
                postings.entry(w).or_default().push((i as u32, n));
            }
        }
        let average = lengths.iter().sum::<u32>() as f32 / lengths.len().max(1) as f32;
        Self {
            chunks,
            postings,
            lengths,
            average,
        }
    }

    pub fn bm25(&self, query: &str, limit: usize) -> Vec<usize> {
        let (k, b, n) = (1.2f32, 0.75f32, self.chunks.len() as f32);
        let mut words = tokens(query);
        words.sort();
        words.dedup();
        let mut score: HashMap<usize, f32> = HashMap::new();
        for w in words.iter().filter(|w| !STOP.contains(&w.as_str())) {
            let Some(list) = self.postings.get(w) else {
                continue;
            };
            let idf = (1.0 + (n - list.len() as f32 + 0.5) / (list.len() as f32 + 0.5)).ln();
            for &(id, tf) in list {
                let tf = tf as f32;
                let len = self.lengths[id as usize] as f32 / self.average;
                *score.entry(id as usize).or_default() +=
                    idf * tf * (k + 1.0) / (tf + k * (1.0 - b + b * len));
            }
        }
        top(score.into_iter().collect(), limit)
    }

    /// Exact cosine search. A vector of the wrong size (model changed) never matches.
    pub fn nearest(&self, query: &[f32], floor: f32, limit: usize) -> Vec<usize> {
        let mut q = query.to_vec();
        normalise(&mut q);
        let scored = self
            .chunks
            .iter()
            .enumerate()
            .filter(|(_, c)| !q.is_empty() && c.vector.len() == q.len())
            .map(|(i, c)| (i, c.vector.iter().zip(&q).map(|(a, b)| a * b).sum::<f32>()))
            .filter(|(_, s)| *s >= floor)
            .collect();
        top(scored, limit)
    }
}

/// Reciprocal rank fusion: robust because it ignores incomparable raw scores.
pub fn fuse(lists: &[Vec<usize>], limit: usize) -> Vec<usize> {
    let mut score: HashMap<usize, f32> = HashMap::new();
    for list in lists {
        for (rank, id) in list.iter().enumerate() {
            *score.entry(*id).or_default() += 1.0 / (60.0 + rank as f32);
        }
    }
    top(score.into_iter().collect(), limit)
}

fn top(mut v: Vec<(usize, f32)>, limit: usize) -> Vec<usize> {
    v.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    v.into_iter().take(limit).map(|x| x.0).collect()
}

fn normalise(v: &mut [f32]) {
    let n = v.iter().map(|x| x * x).sum::<f32>().sqrt();
    if n > 0.0 {
        v.iter_mut().for_each(|x| *x /= n);
    }
}

const STOP: &[&str] = &[
    "the",
    "a",
    "an",
    "is",
    "are",
    "of",
    "for",
    "in",
    "to",
    "do",
    "you",
    "have",
    "what",
    "how",
    "i",
    "me",
    "my",
    "and",
    "hai",
    "hain",
    "kya",
    "ka",
    "ki",
    "ke",
    "mein",
    "aap",
    "है",
    "हैं",
    "क्या",
    "का",
    "की",
    "के",
    "में",
];
