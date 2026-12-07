//! Business rules. Nothing here knows about HTTP, disks or model vendors.
pub mod assistant;
pub mod contract;
pub mod knowledge;
pub mod kyc;
pub mod media;
pub mod money;
pub mod property;
pub mod property_followups;
pub mod property_leads;
pub mod property_visits;
pub mod search;
pub mod tenant;
pub mod work;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("{0}")]
    Invalid(String),
    #[error("not found: {0}")]
    NotFound(String),
    #[error("{0} is unavailable")]
    Unavailable(String),
    #[error("storage failed: {0}")]
    Storage(String),
}
pub type Result<T> = std::result::Result<T, Error>;

/// Ordered key/value storage. Keys always start with the tenant (see `Tenant::key`).
pub trait Store: Send + Sync {
    fn get(&self, key: &str) -> Result<Option<Vec<u8>>>;
    /// Apply every change or none. `None` deletes.
    fn write(&self, changes: &[(String, Option<Vec<u8>>)]) -> Result<()>;
    fn scan(&self, prefix: &str) -> Result<Vec<(String, Vec<u8>)>>;
}
