use crate::{Error, Result};

/// One client business. The character set excludes `/`, so one tenant's key prefix
/// can never be a prefix of another's.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub struct Tenant(String);

impl Tenant {
    pub fn parse(raw: &str) -> Result<Self> {
        let ok = (1..=40).contains(&raw.len())
            && raw
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        if ok {
            Ok(Self(raw.into()))
        } else {
            Err(Error::Invalid("bad tenant id".into()))
        }
    }
    pub fn as_str(&self) -> &str {
        &self.0
    }
    pub fn key(&self, kind: &str, id: &str) -> String {
        format!("{}/{kind}/{id}", self.0)
    }
}
