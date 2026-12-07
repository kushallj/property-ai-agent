use biz_adapters::{blobs::{Disk, Moved, R2}, http, models::Endpoint, store::Redb};
use biz_core::{knowledge::{Embedder, Knowledge, Reranker}, media::{Blobs, Photos}};
use std::sync::Arc;
#[tokio::main]
async fn main() {
    let token = http::service_token();
    let data = std::env::var("DATA").unwrap_or("data/knowledge.redb".into());
    let store = Arc::new(Redb::open(&data).expect("database"));
    let e = Endpoint::from_env("EMBED").map(|x| Arc::new(x) as Arc<dyn Embedder>);
    let r = Endpoint::from_env("RERANK").map(|x| Arc::new(x) as Arc<dyn Reranker>);
    // Photos go to Cloudflare R2 when it is configured, otherwise to a folder beside the database.
    let dir = std::path::Path::new(&data).with_file_name("media");
    let public = std::env::var("PUBLIC_URL").unwrap_or("http://127.0.0.1:8000".into());
    let disk = Disk::new(dir.to_str().expect("utf-8 path"), &public);
    // Photos stored on the disk before R2 was switched on keep working from there.
    let blobs: Arc<dyn Blobs> = match R2::from_env() {
        Some(r2) => Arc::new(Moved { new: r2, old: disk }),
        None => Arc::new(disk),
    };
    println!("knowledge: embeddings {}, reranker {}, photos on {}", e.is_some(), r.is_some(), if R2::from_env().is_some() { "R2" } else { "disk" });
    let shelf = biz_apps::Shelf { knowledge: Arc::new(Knowledge::new(store.clone(), e, r)), photos: Arc::new(Photos::new(store, blobs)) };
    http::serve(biz_apps::knowledge(shelf, token), "127.0.0.1:8101").await;
}
