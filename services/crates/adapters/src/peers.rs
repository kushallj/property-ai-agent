//! Clients for the other services and the existing Python API.
use async_trait::async_trait;
use biz_core::{Error, Result, assistant::*, knowledge::Answerable, media::Photo, tenant::Tenant, work::*};
use reqwest::{Client, Method, StatusCode};
use serde::de::DeserializeOwned;
use serde_json::{Value, json};
use std::time::Duration;

pub struct Peer {
    http: Client,
    base: String,
    token: String,
}
impl Peer {
    pub fn new(base: &str, token: &str) -> Self {
        let http = Client::builder()
            .timeout(Duration::from_secs(20))
            .build()
            .expect("http client");
        Self {
            http,
            base: base.trim_end_matches('/').into(),
            token: token.into(),
        }
    }
    async fn call<T: DeserializeOwned>(
        &self,
        m: Method,
        path: &str,
        body: Option<Value>,
        tenant: &Tenant,
    ) -> Result<T> {
        let mut r = self
            .http
            .request(m, format!("{}{path}", self.base))
            .bearer_auth(&self.token)
            .header("X-Tenant", tenant.as_str());
        if let Some(b) = body {
            r = r.json(&b);
        }
        let down = |_| Error::Unavailable("a required service".into());
        let r = r.send().await.map_err(down)?;
        match r.status() {
            s if s.is_success() => r.json().await.map_err(down),
            StatusCode::NOT_FOUND => Err(Error::NotFound(path.into())),
            StatusCode::BAD_REQUEST | StatusCode::CONFLICT => {
                Err(Error::Invalid("That isn't possible right now.".into()))
            }
            _ => Err(Error::Unavailable("a required service".into())),
        }
    }
}
#[async_trait]
impl KnowledgePort for Peer {
    async fn search(&self, t: &Tenant, query: &str) -> Result<Answerable> {
        self.call(
            Method::POST,
            &format!("/v1/{}/search", t.as_str()),
            Some(json!({"query": query, "limit": 6})),
            t,
        )
        .await
    }
    async fn photos(&self, t: &Tenant, query: &str) -> Result<Vec<Photo>> {
        self.call(Method::POST, &format!("/v1/{}/photo-search", t.as_str()), Some(json!({"query": query})), t)
            .await
    }
}
#[async_trait]
impl WorkPort for Peer {
    async fn add(&self, t: &Tenant, x: NewTask) -> Result<Task> {
        self.call(
            Method::POST,
            &format!("/v1/{}/tasks", t.as_str()),
            Some(json!(x)),
            t,
        )
        .await
    }
    async fn get(&self, t: &Tenant, id: u64) -> Result<Task> {
        self.call(
            Method::GET,
            &format!("/v1/{}/tasks/{id}", t.as_str()),
            None,
            t,
        )
        .await
    }
    async fn set_status(&self, t: &Tenant, id: u64, s: Status) -> Result<Task> {
        self.call(
            Method::POST,
            &format!("/v1/{}/tasks/{id}/status", t.as_str()),
            Some(json!({"status": s})),
            t,
        )
        .await
    }
    async fn plan(&self, t: &Tenant) -> Result<Plan> {
        self.call(Method::GET, &format!("/v1/{}/plan", t.as_str()), None, t)
            .await
    }
}
#[async_trait]
impl SalesPort for Peer {
    async fn leads(&self, t: &Tenant) -> Result<Vec<Lead>> {
        self.call(Method::GET, "/leads", None, t).await
    }
    async fn campaigns(&self, t: &Tenant) -> Result<Vec<Campaign>> {
        let v: Value = self.call(Method::GET, "/campaigns", None, t).await?;
        let one = |c: &Value| {
            Some(Campaign {
                id: c["id"].as_u64()?,
                name: c["name"].as_str()?.into(),
                status: c["status"].as_str()?.into(),
                queued: c["stats"]["queued"].as_u64()?,
            })
        };
        Ok(v["campaigns"]
            .as_array()
            .map(|a| a.iter().filter_map(one).collect())
            .unwrap_or_default())
    }
    async fn set_campaign(&self, t: &Tenant, id: u64, action: &str) -> Result<()> {
        self.call::<Value>(Method::POST, &format!("/campaigns/{id}/{action}"), None, t)
            .await
            .map(|_| ())
    }
}
