use biz_adapters::{
    India, SecureCodes, http,
    models::Endpoint,
    peers::Peer,
    store::Redb,
    telegram::{Pairing, Telegram},
};
use biz_adapters::gst::GstApi;
use biz_core::{assistant::{Assistant, Ports}, kyc::{GstRegistry, Kyc}};
use std::sync::Arc;
fn var(k: &str, d: &str) -> String {
    std::env::var(k)
        .ok()
        .filter(|v| !v.is_empty())
        .unwrap_or(d.into())
}
#[tokio::main]
async fn main() {
    let token = http::service_token();
    let store = Arc::new(Redb::open(&var("DATA", "data/assistant.redb")).expect("database"));
    let llm = Endpoint::from_env("LLM")
        .expect("set LLM_URL and LLM_MODEL to an OpenAI-compatible open-model server");
    // GST portal checks need a paid verification service; without one, numbers get the offline check only.
    let registry = GstApi::from_env().map(|g| Arc::new(g) as Arc<dyn GstRegistry>);
    println!("assistant: GST portal checks {}", if registry.is_some() { "on" } else { "off (format check only)" });
    let kyc = Arc::new(Kyc::new(store.clone(), registry));
    // The first pack is the default for messages that name no trade.
    let packs = [include_str!("../../../../packs/garments.json"), include_str!("../../../../packs/jewellery.json")];
    let assistant = Arc::new(Assistant::with_packs(
        Ports {
            llm: Arc::new(llm),
            knowledge: Arc::new(Peer::new(
                &var("KNOWLEDGE_URL", "http://127.0.0.1:8101"),
                &token,
            )),
            work: Arc::new(Peer::new(&var("WORK_URL", "http://127.0.0.1:8102"), &token)),
            sales: Arc::new(Peer::new(
                &var("BACKEND_URL", "http://127.0.0.1:8000"),
                &std::env::var("ADMIN_API_KEY").expect("ADMIN_API_KEY"),
            )),
            clock: Arc::new(India),
            codes: Arc::new(SecureCodes),
            kyc: kyc.clone(),
        },
        &packs,
    ).expect("pack"));
    let pairing = Arc::new(Pairing::new(store.clone()));
    let stt = Endpoint::from_env("STT");
    let bot = var("TELEGRAM_BOT_TOKEN", "");
    if !bot.is_empty() {
        tokio::spawn(
            Telegram::new(
                &var("TELEGRAM_URL", "https://api.telegram.org"),
                bot,
                stt.clone(),
                assistant.clone(),
                pairing.clone(),
                store,
            )
            .run(),
        );
    }
    http::serve(
        biz_apps::assistant(
            biz_apps::Desk {
                assistant,
                kyc,
                pairing,
                stt,
            },
            token,
        ),
        "127.0.0.1:8103",
    )
    .await;
}
