//! Any server speaking the OpenAI format: vLLM, Ollama, whisper.cpp, or a hosted open-model provider.
use async_trait::async_trait;
use biz_core::{
    Error, Result,
    assistant::Llm,
    knowledge::{Embedder, Reranker},
};
use serde_json::{Value, json};
use std::time::Duration;

#[derive(Clone)]
pub struct Endpoint {
    http: reqwest::Client,
    base: String,
    key: Option<String>,
    model: String,
    reasoning: Option<String>,
}

impl Endpoint {
    /// Reads `{prefix}_URL`, `{prefix}_MODEL`, optional `{prefix}_KEY` and `{prefix}_TIMEOUT` (seconds).
    /// `{prefix}_REASONING` is sent as `reasoning_effort` (default "none"); "omit" leaves it out for servers that reject it.
    pub fn from_env(prefix: &str) -> Option<Self> {
        let var = |s: &str| {
            std::env::var(format!("{prefix}_{s}"))
                .ok()
                .filter(|v| !v.is_empty())
        };
        let seconds = var("TIMEOUT").and_then(|s| s.parse().ok()).unwrap_or(45);
        let mut e = Self::new(&var("URL")?, &var("MODEL")?, var("KEY"), seconds);
        match var("REASONING").as_deref() {
            Some("omit") => e.reasoning = None,
            Some(x) => e.reasoning = Some(x.into()),
            None => {}
        }
        Some(e)
    }
    pub fn new(base: &str, model: &str, key: Option<String>, seconds: u64) -> Self {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(seconds))
            .build()
            .expect("http client");
        Self {
            http,
            base: base.trim_end_matches('/').into(),
            key,
            model: model.into(),
            reasoning: Some("none".into()),
        }
    }
    async fn send(&self, what: &str, r: reqwest::RequestBuilder) -> Result<Value> {
        let r = match &self.key {
            Some(k) => r.bearer_auth(k),
            None => r,
        };
        let down = |_| Error::Unavailable(what.into());
        r.send()
            .await
            .map_err(down)?
            .error_for_status()
            .map_err(down)?
            .json()
            .await
            .map_err(down)
    }
    pub async fn transcribe(&self, audio: Vec<u8>, mime: &str) -> Result<String> {
        let part = reqwest::multipart::Part::bytes(audio)
            .file_name("voice.ogg")
            .mime_str(mime)
            .map_err(|_| Error::Invalid("unsupported audio type".into()))?;
        let form = reqwest::multipart::Form::new()
            .text("model", self.model.clone())
            .part("file", part);
        let v = self
            .send(
                "speech recognition",
                self.http
                    .post(format!("{}/audio/transcriptions", self.base))
                    .multipart(form),
            )
            .await?;
        v["text"]
            .as_str()
            .map(|s| s.trim().into())
            .ok_or_else(|| Error::Unavailable("speech recognition".into()))
    }
}
#[async_trait]
impl Llm for Endpoint {
    async fn complete(&self, system: &str, user: &str) -> Result<String> {
        let mut body = json!({"model": self.model, "temperature": 0, "max_tokens": 400,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]});
        if let Some(r) = &self.reasoning {
            body["reasoning_effort"] = json!(r);
        }
        let v = self
            .send(
                "the AI model",
                self.http
                    .post(format!("{}/chat/completions", self.base))
                    .json(&body),
            )
            .await?;
        v["choices"][0]["message"]["content"]
            .as_str()
            .map(String::from)
            .ok_or_else(|| Error::Unavailable("the AI model".into()))
    }
}
#[async_trait]
impl Embedder for Endpoint {
    async fn embed(&self, texts: &[String]) -> Result<Vec<Vec<f32>>> {
        let bad = || Error::Unavailable("embeddings".into());
        let mut out = vec![];
        for batch in texts.chunks(64) {
            let body = json!({"model": self.model, "input": batch});
            let v = self
                .send(
                    "embeddings",
                    self.http
                        .post(format!("{}/embeddings", self.base))
                        .json(&body),
                )
                .await?;
            let data = v["data"]
                .as_array()
                .filter(|d| d.len() == batch.len())
                .ok_or_else(bad)?;
            for d in data {
                out.push(serde_json::from_value(d["embedding"].clone()).map_err(|_| bad())?);
            }
        }
        Ok(out)
    }
}
#[async_trait]
impl Reranker for Endpoint {
    /// The Jina/vLLM `/rerank` shape, e.g. serving BAAI/bge-reranker-v2-m3.
    async fn rerank(&self, query: &str, passages: &[String]) -> Result<Vec<usize>> {
        let body = json!({"model": self.model, "query": query, "documents": passages});
        let v = self
            .send(
                "reranker",
                self.http
                    .post(format!("{}/rerank", self.base))
                    .timeout(Duration::from_secs(5))
                    .json(&body),
            )
            .await?;
        let rows = v["results"]
            .as_array()
            .ok_or_else(|| Error::Unavailable("reranker".into()))?;
        let mut rows: Vec<(usize, f64)> = rows
            .iter()
            .filter_map(|r| {
                Some((
                    r["index"].as_u64()? as usize,
                    r["relevance_score"].as_f64()?,
                ))
            })
            .collect();
        rows.sort_by(|a, b| b.1.total_cmp(&a.1));
        Ok(rows.into_iter().map(|r| r.0).collect())
    }
}
