//! GST verification through a paid GSP / verification API. Providers differ, so the address is configured,
//! and the reply is read by the field names the GST portal itself uses (lgnm, tradeNam, sts, pradr), which most
//! providers pass through, plus common English spellings.
//!
//! Not yet tested against a real provider: check one reply from your provider before relying on it.
use async_trait::async_trait;
use biz_core::{Error, Result, kyc::{GstRegistry, Gstin, Registration}};
use serde_json::Value;
use std::time::Duration;

pub struct GstApi {
    http: reqwest::Client,
    url: String,
    header: String,
    key: String,
}

impl GstApi {
    /// `GST_VERIFY_URL` with `{gstin}` where the number goes, `GST_VERIFY_KEY`, and optionally
    /// `GST_VERIFY_HEADER` (default `Authorization`, sent as `Bearer <key>`; any other header gets the key as is).
    pub fn from_env() -> Option<Self> {
        let var = |k: &str| std::env::var(k).ok().filter(|v| !v.trim().is_empty()).map(|v| v.trim().to_string());
        let url = var("GST_VERIFY_URL")?;
        if !url.starts_with("https://") || !url.contains("{gstin}") {
            eprintln!("GST_VERIFY_URL must be https and contain {{gstin}}; GST portal checks are off");
            return None;
        }
        Some(Self::new(&url, &var("GST_VERIFY_HEADER").unwrap_or("Authorization".into()), &var("GST_VERIFY_KEY")?))
    }
    pub fn new(url: &str, header: &str, key: &str) -> Self {
        let http = reqwest::Client::builder().timeout(Duration::from_secs(10)).build().expect("http client");
        Self { http, url: url.into(), header: header.into(), key: key.into() }
    }
}

#[async_trait]
impl GstRegistry for GstApi {
    async fn lookup(&self, g: &Gstin) -> Result<Option<Registration>> {
        let value = if self.header.eq_ignore_ascii_case("authorization") { format!("Bearer {}", self.key) } else { self.key.clone() };
        // The key is never in an error message.
        let down = |_| Error::Unavailable("GST verification".into());
        let r = self.http.get(self.url.replace("{gstin}", g.as_str())).header(&self.header, value).send().await.map_err(down)?;
        if r.status() == 404 {
            return Ok(None);
        }
        if !r.status().is_success() {
            return Err(Error::Unavailable("GST verification".into()));
        }
        let v: Value = r.json().await.map_err(down)?;
        Ok(read(&v))
    }
}

/// The first string found under any of these keys, at any depth.
fn find(v: &Value, keys: &[&str]) -> Option<String> {
    match v {
        Value::Object(m) => {
            for k in keys {
                if let Some(Value::String(s)) = m.get(*k).filter(|x| x.as_str().is_some_and(|s| !s.trim().is_empty())) {
                    return Some(s.trim().to_string());
                }
            }
            m.values().find_map(|x| find(x, keys))
        }
        Value::Array(a) => a.iter().find_map(|x| find(x, keys)),
        _ => None,
    }
}

fn address(v: &Value) -> String {
    if let Some(s) = find(v, &["address", "adr", "principalAddress", "principal_address"]) {
        return s;
    }
    // The portal's own shape: pradr.addr { bno, st, loc, dst, stcd, pncd }
    let addr = v.pointer("/pradr/addr").or_else(|| v.pointer("/data/pradr/addr")).or_else(|| v.pointer("/result/pradr/addr"));
    addr.map(|a| ["bno", "bnm", "flno", "st", "loc", "dst", "stcd", "pncd"].iter()
        .filter_map(|k| a.get(*k).and_then(Value::as_str).filter(|s| !s.trim().is_empty()))
        .collect::<Vec<_>>().join(", "))
        .unwrap_or_default()
}

pub fn read(v: &Value) -> Option<Registration> {
    let legal_name = find(v, &["lgnm", "legalName", "legal_name", "LegalName", "legal_name_of_business"]).unwrap_or_default();
    let status = find(v, &["sts", "status", "gstinStatus", "gstin_status", "Status"]).unwrap_or_default();
    if legal_name.is_empty() && status.is_empty() {
        return None; // the provider's way of saying "no such number"
    }
    Some(Registration {
        legal_name,
        trade_name: find(v, &["tradeNam", "tradeName", "trade_name", "TradeName"]).unwrap_or_default(),
        status,
        address: address(v),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn reads_the_portal_shape_and_common_spellings() {
        let portal = json!({"flag": true, "data": {"lgnm": "ASHA TEXTILES PRIVATE LIMITED", "tradeNam": "Asha Textiles", "sts": "Active",
            "pradr": {"addr": {"bno": "12", "st": "Ring Road", "loc": "Surat", "stcd": "Gujarat", "pncd": "395002"}}}});
        let r = read(&portal).unwrap();
        assert_eq!((r.legal_name.as_str(), r.trade_name.as_str(), r.status.as_str()), ("ASHA TEXTILES PRIVATE LIMITED", "Asha Textiles", "Active"));
        assert_eq!(r.address, "12, Ring Road, Surat, Gujarat, 395002");
        let other = read(&json!({"result": {"legalName": "Ravi Traders", "status": "Cancelled", "address": "Delhi"}})).unwrap();
        assert_eq!((other.status.as_str(), other.address.as_str()), ("Cancelled", "Delhi"));
        assert!(read(&json!({"error": true, "message": "Invalid GSTIN"})).is_none());
    }
}
