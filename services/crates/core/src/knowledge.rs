//! Per-client knowledge: ingest documents and catalogues, retrieve, rerank.
use crate::{
    Error, Result, Store,
    contract::private_column,
    search::{Chunk, Index, fuse, split},
    tenant::Tenant,
};
use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use std::{
    collections::HashMap,
    sync::{Arc, RwLock},
};

#[async_trait]
pub trait Embedder: Send + Sync {
    async fn embed(&self, texts: &[String]) -> Result<Vec<Vec<f32>>>;
}
#[async_trait]
pub trait Reranker: Send + Sync {
    /// Indices into `passages`, best first.
    async fn rerank(&self, query: &str, passages: &[String]) -> Result<Vec<usize>>;
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Hit {
    pub doc_id: String,
    pub title: String,
    pub text: String,
}
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct Answerable {
    pub hits: Vec<Hit>,
    /// Stages that failed and were skipped, so a caller can see reduced quality.
    pub degraded: Vec<String>,
}

pub struct Knowledge {
    store: Arc<dyn Store>,
    embedder: Option<Arc<dyn Embedder>>,
    reranker: Option<Arc<dyn Reranker>>,
    cache: RwLock<HashMap<Tenant, Arc<Index>>>,
    writing: tokio::sync::Mutex<()>,
}

const MAX_CHUNKS: usize = 20_000;

impl Knowledge {
    pub fn new(
        store: Arc<dyn Store>,
        embedder: Option<Arc<dyn Embedder>>,
        reranker: Option<Arc<dyn Reranker>>,
    ) -> Self {
        Self {
            store,
            embedder,
            reranker,
            cache: Default::default(),
            writing: Default::default(),
        }
    }

    /// Replace one document. Searches keep using the old index until the new one is ready.
    pub async fn put_text(
        &self,
        t: &Tenant,
        id: &str,
        title: &str,
        text: &str,
    ) -> Result<(usize, Vec<String>)> {
        self.put(t, id, title, split(text, 600)).await
    }

    /// One chunk per row ("size: 38; moq: 50"), so a price never drifts from its product.
    pub async fn put_csv(
        &self,
        t: &Tenant,
        id: &str,
        title: &str,
        text: &str,
    ) -> Result<(usize, Vec<String>)> {
        let mut reader = csv::Reader::from_reader(text.trim_start_matches('\u{feff}').as_bytes());
        let bad = |e: csv::Error| Error::Invalid(format!("CSV: {e}"));
        let head = reader.headers().map_err(bad)?.clone();
        let mut rows = vec![];
        for r in reader.records() {
            let r = r.map_err(bad)?;
            let cells: Vec<String> = head
                .iter()
                .zip(r.iter())
                .filter(|(h, v)| !v.trim().is_empty() && !private_column(h))
                .map(|(h, v)| format!("{}: {}", h.trim(), v.trim()))
                .collect();
            if !cells.is_empty() {
                rows.push(cells.join("; "));
            }
        }
        let (n, mut notes) = self.put(t, id, title, rows).await?;
        // Say what was held back, so nobody wonders where a column went.
        notes.extend(head.iter().filter(|h| private_column(h)).map(|h| format!("private column not indexed: {}", h.trim())));
        Ok((n, notes))
    }

    async fn put(
        &self,
        t: &Tenant,
        id: &str,
        title: &str,
        texts: Vec<String>,
    ) -> Result<(usize, Vec<String>)> {
        if id.is_empty() || id.len() > 80 || id.contains('/') {
            return Err(Error::Invalid(
                "document id must be 1-80 characters without '/'".into(),
            ));
        }
        if texts.is_empty() {
            return Err(Error::Invalid("the document is empty".into()));
        }
        let _one_writer = self.writing.lock().await;
        let others = self
            .index(t)?
            .chunks
            .iter()
            .filter(|c| c.doc_id != id)
            .count();
        if others + texts.len() > MAX_CHUNKS {
            return Err(Error::Invalid(format!(
                "more than {MAX_CHUNKS} entries for one business"
            )));
        }
        let mut degraded = vec![];
        let vectors = match &self.embedder {
            Some(e) => match e.embed(&texts).await {
                Ok(v) if v.len() == texts.len() => v,
                _ => {
                    degraded.push("embeddings".into());
                    vec![]
                }
            },
            None => vec![],
        };
        let chunks: Vec<Chunk> = texts
            .into_iter()
            .enumerate()
            .map(|(i, text)| Chunk {
                doc_id: id.into(),
                title: title.into(),
                text,
                vector: vectors.get(i).cloned().unwrap_or_default(),
            })
            .collect();
        let n = chunks.len();
        let bytes = serde_json::to_vec(&chunks).map_err(|e| Error::Storage(e.to_string()))?;
        self.store.write(&[(t.key("doc", id), Some(bytes))])?;
        self.refresh(t)?;
        Ok((n, degraded))
    }

    pub async fn delete(&self, t: &Tenant, id: &str) -> Result<()> {
        let _one_writer = self.writing.lock().await;
        if self.store.get(&t.key("doc", id))?.is_none() {
            return Err(Error::NotFound(id.into()));
        }
        self.store.write(&[(t.key("doc", id), None)])?;
        self.refresh(t)?;
        Ok(())
    }

    pub async fn search(&self, t: &Tenant, query: &str, limit: usize) -> Result<Answerable> {
        let index = self.index(t)?;
        let mut out = Answerable::default();
        if index.chunks.is_empty() || query.trim().is_empty() {
            return Ok(out);
        }
        let mut lists = vec![index.bm25(query, 30)];
        if let Some(e) = &self.embedder {
            match e.embed(&[query.to_string()]).await {
                Ok(v) if v.len() == 1 => lists.push(index.nearest(&v[0], 0.45, 30)),
                _ => out.degraded.push("embeddings".into()),
            }
        }
        let mut ids = fuse(&lists, 20);
        if let (Some(r), true) = (&self.reranker, ids.len() > 1) {
            let passages: Vec<String> = ids.iter().map(|i| index.chunks[*i].text.clone()).collect();
            match r.rerank(query, &passages).await {
                Ok(order) if valid_order(&order, ids.len()) => {
                    ids = order.into_iter().map(|i| ids[i]).collect()
                }
                _ => out.degraded.push("reranker".into()),
            }
        }
        out.hits = ids
            .into_iter()
            .take(limit)
            .map(|i| {
                let c = &index.chunks[i];
                Hit {
                    doc_id: c.doc_id.clone(),
                    title: c.title.clone(),
                    text: c.text.clone(),
                }
            })
            .collect();
        Ok(out)
    }

    /// Product names in the shop's price list, in their own spelling, each once.
    pub fn products(&self, t: &Tenant) -> Result<Vec<String>> {
        let mut out = vec![];
        let mut seen = std::collections::HashSet::new();
        for c in &self.index(t)?.chunks {
            let hit = Hit { doc_id: c.doc_id.clone(), title: c.title.clone(), text: c.text.clone() };
            if let Some(name) = crate::contract::product_name(&hit)
                && seen.insert(crate::media::slug(&name))
            {
                out.push(name);
            }
        }
        Ok(out)
    }

    fn index(&self, t: &Tenant) -> Result<Arc<Index>> {
        if let Some(i) = self.cache.read().unwrap().get(t) {
            return Ok(i.clone());
        }
        // Hold the lock while loading so a slow load can't overwrite a newer index.
        let mut cache = self.cache.write().unwrap();
        if let Some(i) = cache.get(t) {
            return Ok(i.clone());
        }
        let i = Arc::new(self.load(t)?);
        cache.insert(t.clone(), i.clone());
        Ok(i)
    }
    fn refresh(&self, t: &Tenant) -> Result<()> {
        let i = Arc::new(self.load(t)?);
        self.cache.write().unwrap().insert(t.clone(), i);
        Ok(())
    }
    fn load(&self, t: &Tenant) -> Result<Index> {
        let mut chunks = vec![];
        for (_, bytes) in self.store.scan(&t.key("doc", ""))? {
            chunks.extend(
                serde_json::from_slice::<Vec<Chunk>>(&bytes)
                    .map_err(|e| Error::Storage(e.to_string()))?,
            );
        }
        Ok(Index::build(chunks))
    }
}

fn valid_order(order: &[usize], n: usize) -> bool {
    let mut seen = vec![false; n];
    order
        .iter()
        .all(|&i| i < n && !std::mem::replace(&mut seen[i], true))
        && !order.is_empty()
}
