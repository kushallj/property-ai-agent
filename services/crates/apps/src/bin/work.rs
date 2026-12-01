use biz_adapters::{India, http, store::Redb};
use biz_core::work::Work;
use std::sync::Arc;
#[tokio::main]
async fn main() {
    let token = http::service_token();
    let store = Arc::new(
        Redb::open(&std::env::var("DATA").unwrap_or("data/work.redb".into())).expect("database"),
    );
    http::serve(
        biz_apps::work(Arc::new(Work::new(store)), Arc::new(India), token),
        "127.0.0.1:8102",
    )
    .await;
}
