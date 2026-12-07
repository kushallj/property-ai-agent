//! Where photos live: a folder on the server's disk, or Cloudflare R2 (any S3-compatible store).
use async_trait::async_trait;
use biz_core::{Error, Result, media::Blobs};
use chrono::Utc;
use hmac::{Hmac, Mac};
use sha2::{Digest, Sha256};
use std::{path::PathBuf, time::Duration};

fn safe(key: &str) -> Result<&str> {
    let ok = !key.is_empty()
        && key.len() <= 200
        && !key.starts_with('/')
        && !key.contains("..")
        && key.bytes().all(|b| b.is_ascii_alphanumeric() || b"-_./".contains(&b));
    if ok { Ok(key) } else { Err(Error::Invalid("bad photo name".into())) }
}

/// A folder on this server. Photos are served by the Python app at `{public}/media/...`.
pub struct Disk {
    root: PathBuf,
    public: String,
}
impl Disk {
    pub fn new(root: &str, public: &str) -> Self {
        Self { root: root.into(), public: public.trim_end_matches('/').into() }
    }
}
#[async_trait]
impl Blobs for Disk {
    async fn put(&self, key: &str, bytes: Vec<u8>, _: &str) -> Result<()> {
        let path = self.root.join(safe(key)?);
        let err = |e: std::io::Error| Error::Storage(format!("photo: {e}"));
        tokio::fs::create_dir_all(path.parent().unwrap_or(&self.root)).await.map_err(err)?;
        let tmp = path.with_extension("part");
        tokio::fs::write(&tmp, bytes).await.map_err(err)?;
        tokio::fs::rename(&tmp, &path).await.map_err(err) // never a half-written photo
    }
    async fn delete(&self, key: &str) -> Result<()> {
        match tokio::fs::remove_file(self.root.join(safe(key)?)).await {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(Error::Storage(format!("photo: {e}"))),
            _ => Ok(()),
        }
    }
    fn url(&self, key: &str) -> String {
        format!("{}/media/{key}", self.public)
    }
    async fn get(&self, key: &str) -> Result<Option<Vec<u8>>> {
        match tokio::fs::read(self.root.join(safe(key)?)).await {
            Ok(b) => Ok(Some(b)),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(e) => Err(Error::Storage(format!("photo: {e}"))),
        }
    }
}

/// Cloudflare R2 through its S3 API, signed with AWS Signature Version 4.
pub struct R2 {
    http: reqwest::Client,
    endpoint: String,
    host: String,
    bucket: String,
    key_id: String,
    secret: String,
    public: String,
}
impl R2 {
    /// `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_URL`.
    /// `R2_ENDPOINT` replaces the Cloudflare address (for tests or another S3-compatible store).
    pub fn from_env() -> Option<Self> {
        let var = |k: &str| std::env::var(k).ok().filter(|v| !v.trim().is_empty()).map(|v| v.trim().to_string());
        let endpoint = var("R2_ENDPOINT").or_else(|| var("R2_ACCOUNT_ID").map(|a| format!("https://{a}.r2.cloudflarestorage.com")))?;
        Some(Self::new(&endpoint, &var("R2_BUCKET")?, &var("R2_ACCESS_KEY_ID")?, &var("R2_SECRET_ACCESS_KEY")?, &var("R2_PUBLIC_URL")?))
    }
    pub fn new(endpoint: &str, bucket: &str, key_id: &str, secret: &str, public: &str) -> Self {
        let endpoint = endpoint.trim_end_matches('/').to_string();
        let host = endpoint.split("://").nth(1).unwrap_or(&endpoint).to_string();
        let http = reqwest::Client::builder().timeout(Duration::from_secs(30)).build().expect("http client");
        Self { http, endpoint, host, bucket: bucket.into(), key_id: key_id.into(), secret: secret.into(), public: public.trim_end_matches('/').into() }
    }
    async fn send(&self, method: reqwest::Method, key: &str, body: Vec<u8>, content_type: Option<&str>) -> Result<reqwest::StatusCode> {
        let path = format!("/{}/{}", self.bucket, safe(key)?);
        let now = Utc::now();
        let (date, stamp) = (now.format("%Y%m%d").to_string(), now.format("%Y%m%dT%H%M%SZ").to_string());
        let payload = hex(&Sha256::digest(&body));
        let mut headers = vec![("host", self.host.clone()), ("x-amz-content-sha256", payload.clone()), ("x-amz-date", stamp.clone())];
        if let Some(ct) = content_type {
            headers.push(("content-type", ct.into()));
        }
        headers.sort();
        let names = headers.iter().map(|h| h.0).collect::<Vec<_>>().join(";");
        let canonical = format!(
            "{}\n{path}\n\n{}\n{names}\n{payload}",
            method.as_str(),
            headers.iter().map(|(k, v)| format!("{k}:{v}\n")).collect::<String>()
        );
        let scope = format!("{date}/auto/s3/aws4_request");
        let to_sign = format!("AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{}", hex(&Sha256::digest(canonical.as_bytes())));
        let mut k = hmac(format!("AWS4{}", self.secret).as_bytes(), date.as_bytes());
        for part in ["auto", "s3", "aws4_request"] {
            k = hmac(&k, part.as_bytes());
        }
        let auth = format!("AWS4-HMAC-SHA256 Credential={}/{scope}, SignedHeaders={names}, Signature={}", self.key_id, hex(&hmac(&k, to_sign.as_bytes())));
        let mut r = self.http.request(method, format!("{}{path}", self.endpoint)).header("authorization", auth);
        for (k, v) in headers.iter().filter(|h| h.0 != "host") {
            r = r.header(*k, v);
        }
        // The error never includes the request, which carries the signature.
        let res = r.body(body).send().await.map_err(|_| Error::Unavailable("photo storage".into()))?;
        Ok(res.status())
    }
}
fn hmac(key: &[u8], data: &[u8]) -> Vec<u8> {
    let mut m = Hmac::<Sha256>::new_from_slice(key).expect("any key length");
    m.update(data);
    m.finalize().into_bytes().to_vec()
}
fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}
#[async_trait]
impl Blobs for R2 {
    async fn put(&self, key: &str, bytes: Vec<u8>, content_type: &str) -> Result<()> {
        match self.send(reqwest::Method::PUT, key, bytes, Some(content_type)).await? {
            s if s.is_success() => Ok(()),
            s if s == 401 || s == 403 => Err(Error::Unavailable("photo storage (check the R2 keys)".into())),
            _ => Err(Error::Unavailable("photo storage".into())),
        }
    }
    async fn delete(&self, key: &str) -> Result<()> {
        match self.send(reqwest::Method::DELETE, key, vec![], None).await? {
            s if s.is_success() || s == 404 => Ok(()),
            _ => Err(Error::Unavailable("photo storage".into())),
        }
    }
    fn url(&self, key: &str) -> String {
        format!("{}/{key}", self.public)
    }
}

/// New photos go to `new`; files kept before the switch are still served, and deleted, from `old`.
pub struct Moved<N, O> {
    pub new: N,
    pub old: O,
}
#[async_trait]
impl<N: Blobs, O: Blobs> Blobs for Moved<N, O> {
    async fn put(&self, key: &str, bytes: Vec<u8>, content_type: &str) -> Result<()> {
        self.new.put(key, bytes, content_type).await
    }
    async fn delete(&self, key: &str) -> Result<()> {
        let old = self.old.delete(key).await;
        let new = self.new.delete(key).await;
        old.and(new)
    }
    fn url(&self, key: &str) -> String {
        self.new.url(key)
    }
    async fn get(&self, key: &str) -> Result<Option<Vec<u8>>> {
        match self.new.get(key).await? {
            Some(b) => Ok(Some(b)),
            None => self.old.get(key).await,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    /// The published AWS example for signing keys (docs.aws.amazon.com, "Examples of how to derive a signing key").
    #[test]
    fn signing_key_matches_the_aws_example() {
        let mut k = hmac(b"AWS4wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY", b"20120215");
        for part in ["us-east-1", "iam", "aws4_request"] {
            k = hmac(&k, part.as_bytes());
        }
        assert_eq!(hex(&k), "f4780e2d9f65fa895f9c67b32ce1baf0b0d8a43505a000a1a9e090d414db404d");
    }
    #[test]
    fn photo_names_cannot_leave_their_folder() {
        for bad in ["", "../x.jpg", "/etc/passwd", "a/../../b", "a b.jpg", "a\\b.jpg"] {
            assert!(safe(bad).is_err(), "{bad}");
        }
        assert!(safe("asha/cotton-kurti-0a1b.jpg").is_ok());
    }
}
