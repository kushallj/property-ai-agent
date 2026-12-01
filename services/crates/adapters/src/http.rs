//! Shared service plumbing: internal auth, errors and startup.
use axum::{
    Json, Router,
    extract::{Request, State},
    http::{StatusCode, header},
    middleware::{self, Next},
    response::{IntoResponse, Response},
};
use biz_core::Error;

pub struct Fail(pub Error);
impl From<Error> for Fail {
    fn from(e: Error) -> Self {
        Fail(e)
    }
}
impl IntoResponse for Fail {
    fn into_response(self) -> Response {
        let code = match &self.0 {
            Error::Invalid(_) => StatusCode::BAD_REQUEST,
            Error::NotFound(_) => StatusCode::NOT_FOUND,
            Error::Unavailable(_) => StatusCode::SERVICE_UNAVAILABLE,
            Error::Storage(m) => {
                eprintln!("storage: {m}");
                return (StatusCode::INTERNAL_SERVER_ERROR, "internal error").into_response();
            }
        };
        (
            code,
            Json(serde_json::json!({"detail": self.0.to_string()})),
        )
            .into_response()
    }
}
pub fn service_token() -> String {
    let t = std::env::var("SERVICE_TOKEN").unwrap_or_default();
    assert!(
        t.len() >= 32,
        "SERVICE_TOKEN must be set to at least 32 random characters"
    );
    t
}
/// Every route needs the internal token. Only the Python API, which checks client keys, should hold it.
pub fn secured(routes: Router, token: String) -> Router {
    routes
        .layer(middleware::from_fn_with_state(token, auth))
        .route("/health", axum::routing::get(|| async { "ok" }))
}
async fn auth(State(token): State<String>, r: Request, next: Next) -> Response {
    let given = r
        .headers()
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .and_then(|v| v.strip_prefix("Bearer "))
        .unwrap_or("");
    let same = given.len() == token.len()
        && given
            .bytes()
            .zip(token.bytes())
            .fold(0, |d, (a, b)| d | (a ^ b))
            == 0;
    if same {
        next.run(r).await
    } else {
        StatusCode::UNAUTHORIZED.into_response()
    }
}
pub async fn serve(app: Router, default: &str) {
    // Loopback by default: these services must not face the internet.
    let addr = std::env::var("LISTEN").unwrap_or_else(|_| default.into());
    let l = tokio::net::TcpListener::bind(&addr)
        .await
        .expect("listen address");
    println!("listening on {addr}");
    axum::serve(l, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
        })
        .await
        .expect("server");
}
