//! HTTP faces of the three services, kept as functions so tests run them for real.
use axum::{
    Json, Router,
    body::Bytes,
    extract::{DefaultBodyLimit, Path, State},
    http::HeaderMap,
    routing::{delete, get, post},
    response::IntoResponse,
};
use biz_adapters::{
    http::{Fail, secured},
    models::Endpoint,
    telegram::Pairing,
};
use biz_core::{
    Error,
    assistant::{Assistant, Clock, Reply},
    knowledge::{Answerable, Knowledge},
    media::{MAX_UPLOAD, Photo, Photos},
    property,
    property_followups,
    property_leads,
    property_visits,
    tenant::Tenant,
    work::*,
};
use serde::Deserialize;
use serde_json::{Value, json};
use std::sync::Arc;

type Out<T> = Result<Json<T>, Fail>;

#[derive(Clone)]
pub struct Shelf {
    pub knowledge: Arc<Knowledge>,
    pub photos: Arc<Photos>,
}
type K = State<Shelf>;
#[derive(Deserialize)]
struct Doc {
    id: String,
    title: String,
    text: Option<String>,
    csv: Option<String>,
}
#[derive(Deserialize)]
struct Query {
    query: String,
    limit: Option<usize>,
}
pub fn knowledge(shelf: Shelf, token: String) -> Router {
    let routes = Router::new()
        .route("/v1/{t}/docs", post(put_doc))
        .route("/v1/{t}/docs/{id}", delete(drop_doc))
        .route("/v1/{t}/search", post(search))
        .route("/v1/{t}/photos", get(list_photos))
        .route("/v1/{t}/photos/find", post(find_photos))
        .route("/v1/{t}/photos/{product}", post(put_photo).delete(drop_photo))
        .route("/v1/media/{t}/{name}", get(media));
    secured(
        routes
            .layer(DefaultBodyLimit::max(MAX_UPLOAD + 1_000_000))
            .with_state(shelf),
        token,
    )
}
#[derive(serde::Serialize)]
struct Product {
    product: String,
    photo: Option<Photo>,
}
/// Every product in the price list, with its photo if it has one, plus photos of products no longer listed.
async fn list_photos(State(s): K, Path(t): Path<String>) -> Out<Vec<Product>> {
    let t = Tenant::parse(&t)?;
    let mut photos = s.photos.list(&t)?;
    let mut out = vec![];
    for name in s.knowledge.products(&t)? {
        let slug = biz_core::media::slug(&name);
        let photo = photos.iter().position(|p| biz_core::media::slug(&p.product) == slug).map(|i| photos.remove(i));
        out.push(Product { product: name, photo });
    }
    out.extend(photos.into_iter().map(|p| Product { product: p.product.clone(), photo: Some(p) }));
    Ok(Json(out))
}
async fn find_photos(State(s): K, Path(t): Path<String>, Json(q): Json<Query>) -> Out<Vec<Photo>> {
    let t = Tenant::parse(&t)?;
    let hits = s.knowledge.search(&t, &q.query, 10).await?.hits;
    Ok(Json(s.photos.for_question(&t, &q.query, &hits)?))
}
async fn put_photo(State(s): K, Path((t, product)): Path<(String, String)>, body: Bytes) -> Out<Photo> {
    Ok(Json(s.photos.put(&Tenant::parse(&t)?, &product, &body).await?))
}
async fn drop_photo(State(s): K, Path((t, product)): Path<(String, String)>) -> Out<Value> {
    s.photos.delete(&Tenant::parse(&t)?, &product).await?;
    Ok(Json(json!({"deleted": product})))
}
/// Only for photos kept on this server's disk. The tenant in the path must own the file.
async fn media(State(s): K, Path((t, name)): Path<(String, String)>) -> Result<axum::response::Response, Fail> {
    let t = Tenant::parse(&t)?;
    let bytes = s.photos.bytes(&format!("{}/{name}", t.as_str())).await?.ok_or(Error::NotFound(name))?;
    Ok(([("content-type", "image/jpeg"), ("cache-control", "public, max-age=31536000, immutable")], bytes).into_response())
}
async fn put_doc(State(Shelf { knowledge: k, .. }): K, Path(t): Path<String>, Json(d): Json<Doc>) -> Out<Value> {
    let t = Tenant::parse(&t)?;
    let (n, degraded) = match (d.text, d.csv) {
        (Some(x), None) => k.put_text(&t, &d.id, &d.title, &x).await?,
        (None, Some(x)) => k.put_csv(&t, &d.id, &d.title, &x).await?,
        _ => return Err(Error::Invalid("send either text or csv".into()).into()),
    };
    Ok(Json(json!({"entries": n, "degraded": degraded})))
}
async fn drop_doc(State(Shelf { knowledge: k, .. }): K, Path((t, id)): Path<(String, String)>) -> Out<Value> {
    k.delete(&Tenant::parse(&t)?, &id).await?;
    Ok(Json(json!({"deleted": id})))
}
async fn search(State(Shelf { knowledge: k, .. }): K, Path(t): Path<String>, Json(q): Json<Query>) -> Out<Answerable> {
    Ok(Json(
        k.search(&Tenant::parse(&t)?, &q.query, q.limit.unwrap_or(6).min(20))
            .await?,
    ))
}

#[derive(Clone)]
struct Board {
    work: Arc<Work>,
    clock: Arc<dyn Clock>,
}
#[derive(Deserialize)]
struct SetStatus {
    status: Status,
}
pub fn work(work: Arc<Work>, clock: Arc<dyn Clock>, token: String) -> Router {
    let routes = Router::new()
        .route("/v1/{t}/tasks", get(tasks).post(add_task))
        .route("/v1/{t}/tasks/{id}", get(task))
        .route("/v1/{t}/tasks/{id}/status", post(set_status))
        .route("/v1/{t}/plan", get(plan));
    secured(routes.with_state(Board { work, clock }), token)
}
async fn tasks(State(b): State<Board>, Path(t): Path<String>) -> Out<Vec<Task>> {
    Ok(Json(b.work.list(&Tenant::parse(&t)?)?))
}
async fn add_task(
    State(b): State<Board>,
    Path(t): Path<String>,
    Json(n): Json<NewTask>,
) -> Out<Task> {
    Ok(Json(b.work.add(&Tenant::parse(&t)?, n)?))
}
async fn task(State(b): State<Board>, Path((t, id)): Path<(String, u64)>) -> Out<Task> {
    Ok(Json(b.work.get(&Tenant::parse(&t)?, id)?))
}
async fn set_status(
    State(b): State<Board>,
    Path((t, id)): Path<(String, u64)>,
    Json(s): Json<SetStatus>,
) -> Out<Task> {
    Ok(Json(b.work.set_status(
        &Tenant::parse(&t)?,
        id,
        s.status,
    )?))
}
async fn plan(State(b): State<Board>, Path(t): Path<String>) -> Out<Plan> {
    Ok(Json(b.work.plan(&Tenant::parse(&t)?, b.clock.today())?))
}

#[derive(Clone)]
pub struct Desk {
    pub assistant: Arc<Assistant>,
    pub kyc: Arc<biz_core::kyc::Kyc>,
    pub pairing: Arc<Pairing>,
    pub stt: Option<Endpoint>,
}
#[derive(Deserialize)]
struct Turn {
    from: String,
    text: String,
    message_id: String,
}
#[derive(Deserialize)]
struct PropertySearch {
    criteria: property::Criteria,
    listings: Vec<property::Listing>,
}

pub fn assistant(d: Desk, token: String) -> Router {
    let routes = Router::new()
        .route("/v1/{t}/owner", post(owner))
        .route("/v1/{t}/customer", post(customer))
        .route("/v1/{t}/property/search", post(property_search))
        .route("/v1/{t}/property/score", post(property_score))
        .route("/v1/{t}/property/shortlists", post(property_shortlists))
        .route("/v1/{t}/property/visit-day", post(property_visit_day))
        .route("/v1/{t}/property/visit-slot", post(property_visit_slot))
        .route("/v1/{t}/property/visit-availability", post(property_visit_availability))
        .route("/v1/{t}/pair", post(pair).delete(unpair))
        .route("/v1/{t}/kyc", get(kyc_list))
        .route("/v1/{t}/kyc/{customer}", delete(kyc_delete))
        .route("/v1/transcribe", post(transcribe));
    secured(
        routes.layer(DefaultBodyLimit::max(5_000_000)).with_state(d),
        token,
    )
}
async fn property_search(Path(t): Path<String>, Json(search): Json<PropertySearch>) -> Out<property::Search> {
    Tenant::parse(&t)?;
    Ok(Json(property::find(search.criteria, search.listings)?))
}

async fn property_score(Path(t): Path<String>, Json(signals): Json<property_leads::Signals>) -> Out<property_leads::Score> {
    Tenant::parse(&t)?;
    Ok(Json(property_leads::score(signals)))
}

async fn property_shortlists(
    Path(t): Path<String>,
    Json(rows): Json<Vec<property_followups::Shortlist>>,
) -> Out<Vec<Vec<String>>> {
    Tenant::parse(&t)?;
    if rows.len() > 100 {
        return Err(Error::Invalid("Send at most 100 shortlist candidates.".into()).into());
    }
    Ok(Json(property_followups::select(rows)))
}

async fn property_visit_day(
    Path(t): Path<String>,
    Json(request): Json<property_visits::RequestedDay>,
) -> Out<Value> {
    Tenant::parse(&t)?;
    Ok(Json(json!({"conflict": property_visits::day_conflict(request)?})))
}

async fn property_visit_slot(
    Path(t): Path<String>,
    Json(slot): Json<property_visits::Slot>,
) -> Out<Value> {
    Tenant::parse(&t)?;
    Ok(Json(json!({"conflict": property_visits::slot_conflict(slot)})))
}

async fn property_visit_availability(
    Path(t): Path<String>,
    Json(day): Json<property_visits::Availability>,
) -> Out<Value> {
    Tenant::parse(&t)?;
    Ok(Json(json!({"starts": property_visits::available_slots(day)?})))
}

async fn owner(State(d): State<Desk>, Path(t): Path<String>, Json(m): Json<Turn>) -> Out<Reply> {
    Ok(Json(
        d.assistant
            .owner(&Tenant::parse(&t)?, &m.from, &m.text, &m.message_id)
            .await?,
    ))
}
async fn customer(State(d): State<Desk>, Path(t): Path<String>, Json(m): Json<Turn>) -> Out<Reply> {
    Ok(Json(
        d.assistant
            .customer(&Tenant::parse(&t)?, &m.from, &m.text, &m.message_id)
            .await?,
    ))
}
async fn kyc_list(State(d): State<Desk>, Path(t): Path<String>) -> Out<Vec<biz_core::kyc::Record>> {
    let mut all = d.kyc.list(&Tenant::parse(&t)?)?;
    all.sort_by(|a, b| b.updated.cmp(&a.updated));
    Ok(Json(all))
}
async fn kyc_delete(State(d): State<Desk>, Path((t, customer)): Path<(String, String)>) -> Out<Value> {
    d.kyc.delete(&Tenant::parse(&t)?, &customer)?;
    Ok(Json(json!({"deleted": customer})))
}
async fn pair(State(d): State<Desk>, Path(t): Path<String>) -> Out<Value> {
    Ok(Json(json!({"code": d.pairing.code(&Tenant::parse(&t)?)?})))
}
async fn unpair(State(d): State<Desk>, Path(t): Path<String>) -> Out<Value> {
    Ok(Json(
        json!({"removed": d.pairing.unpair(&Tenant::parse(&t)?)?}),
    ))
}
async fn transcribe(State(d): State<Desk>, h: HeaderMap, body: Bytes) -> Out<Value> {
    let stt = d
        .stt
        .ok_or_else(|| Error::Unavailable("speech recognition".into()))?;
    let mime = h
        .get("content-type")
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.split(';').next())
        .unwrap_or("audio/ogg")
        .to_string();
    Ok(Json(
        json!({"text": stt.transcribe(body.to_vec(), &mime).await?}),
    ))
}
