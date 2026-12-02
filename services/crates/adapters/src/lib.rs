pub mod blobs;
pub mod gst;
pub mod http;
pub mod models;
pub mod peers;
pub mod store;
pub mod telegram;

use biz_core::assistant::{Clock, Codes};
pub struct India;
impl Clock for India {
    fn today(&self) -> chrono::NaiveDate {
        chrono::Utc::now()
            .with_timezone(&chrono::FixedOffset::east_opt(19_800).unwrap())
            .date_naive()
    }
}
pub struct SecureCodes;
impl Codes for SecureCodes {
    fn four_digits(&self) -> String {
        format!("{:04}", random_u64() % 10_000)
    }
}
pub fn random_u64() -> u64 {
    let mut b = [0; 8];
    getrandom::fill(&mut b).expect("system randomness");
    u64::from_le_bytes(b)
}
