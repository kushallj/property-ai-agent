use biz_adapters::{http, models::Endpoint, store::Redb};
use biz_core::knowledge::{Embedder, Knowledge, Reranker};
use std::sync::Arc;
#[tokio::main]
async fn main() {
    let token = http::service_token();
    let store = Arc::new(
        Redb::open(&std::env::var("DATA").unwrap_or("data/knowledge.redb".into()))
            .expect("database"),
    );
    let e = Endpoint::from_env("EMBED").map(|x| Arc::new(x) as Arc<dyn Embedder>);
    let r = Endpoint::from_env("RERANK").map(|x| Arc::new(x) as Arc<dyn Reranker>);
    println!(
        "knowledge: embeddings {}, reranker {}",
        e.is_some(),
        r.is_some()
    );
    http::serve(
        biz_apps::knowledge(Arc::new(Knowledge::new(store, e, r)), token),
        "127.0.0.1:8101",
    )
    .await;
}
