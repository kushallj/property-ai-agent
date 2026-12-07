//! Buyer KYC for wholesale orders: GST number, firm, billing address and transport, asked one at a time.
//!
//! Code decides what was given and whether it is valid. A model never fills these fields.
use crate::{Error, Result, Store, search::tokens, tenant::Tenant};
use async_trait::async_trait;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::sync::{Arc, Mutex};

const CHARS: &[u8; 36] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";

/// A GST number that passed the offline check: format, state code and its check character.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Gstin(String);

impl Gstin {
    pub fn parse(raw: &str) -> std::result::Result<Self, &'static str> {
        let g: String = raw.chars().filter(|c| !c.is_whitespace() && *c != '-').collect::<String>().to_uppercase();
        let b = g.as_bytes();
        if b.len() != 15 || !g.is_ascii() {
            return Err("A GST number has 15 characters, like 24ABCDE1234F1Z5.");
        }
        let digit = |i: usize| b[i].is_ascii_digit();
        let letter = |i: usize| b[i].is_ascii_uppercase();
        let shape = digit(0) && digit(1) && (2..7).all(letter) && (7..11).all(digit) && letter(11)
            && (b[12].is_ascii_alphanumeric() && b[12] != b'0') && b[13] == b'Z' && b[14].is_ascii_alphanumeric();
        if !shape {
            return Err("That doesn't look like a GST number. It should look like 24ABCDE1234F1Z5.");
        }
        if state(&g[..2]).is_none() {
            return Err("The first two digits of a GST number are a state code, and these aren't one.");
        }
        if checksum(&b[..14]) != b[14] {
            return Err("One character of that GST number seems mistyped. Please check and send it again.");
        }
        Ok(Self(g))
    }
    pub fn as_str(&self) -> &str {
        &self.0
    }
    pub fn state(&self) -> &'static str {
        state(&self.0[..2]).unwrap_or("Unknown")
    }
    /// Find a valid GST number anywhere in a message ("mera GST 24ABC... hai").
    pub fn find(text: &str) -> Option<std::result::Result<Self, &'static str>> {
        let up = text.to_uppercase();
        let words: Vec<&str> = up.split(|c: char| !c.is_ascii_alphanumeric()).filter(|w| !w.is_empty()).collect();
        let mut wrong = None;
        for w in &words {
            if w.len() == 15 && w.as_bytes()[0].is_ascii_digit() && w.chars().any(|c| c.is_ascii_uppercase()) {
                match Self::parse(w) {
                    Ok(g) => return Some(Ok(g)),
                    Err(e) => wrong = Some(Err(e)),
                }
            }
        }
        // Typed with spaces: "24 ABCDE 1234 F1Z5"
        let joined: String = words.concat();
        if wrong.is_none() && joined.len() >= 15 {
            for i in 0..=joined.len() - 15 {
                if let Ok(g) = Self::parse(&joined[i..i + 15]) {
                    return Some(Ok(g));
                }
            }
        }
        wrong
    }
}

/// The GST check character: each of the first 14 characters' value times 1 or 2, folded base 36.
fn checksum(first14: &[u8]) -> u8 {
    let mut sum = 0u32;
    for (i, c) in first14.iter().enumerate() {
        let v = CHARS.iter().position(|x| x == c).unwrap_or(0) as u32;
        let p = v * if i % 2 == 0 { 1 } else { 2 };
        sum += p / 36 + p % 36;
    }
    CHARS[((36 - sum % 36) % 36) as usize]
}

fn state(code: &str) -> Option<&'static str> {
    Some(match code {
        "01" => "Jammu and Kashmir", "02" => "Himachal Pradesh", "03" => "Punjab", "04" => "Chandigarh",
        "05" => "Uttarakhand", "06" => "Haryana", "07" => "Delhi", "08" => "Rajasthan", "09" => "Uttar Pradesh",
        "10" => "Bihar", "11" => "Sikkim", "12" => "Arunachal Pradesh", "13" => "Nagaland", "14" => "Manipur",
        "15" => "Mizoram", "16" => "Tripura", "17" => "Meghalaya", "18" => "Assam", "19" => "West Bengal",
        "20" => "Jharkhand", "21" => "Odisha", "22" => "Chhattisgarh", "23" => "Madhya Pradesh", "24" => "Gujarat",
        "26" => "Dadra and Nagar Haveli and Daman and Diu", "27" => "Maharashtra", "29" => "Karnataka", "30" => "Goa",
        "31" => "Lakshadweep", "32" => "Kerala", "33" => "Tamil Nadu", "34" => "Puducherry",
        "35" => "Andaman and Nicobar Islands", "36" => "Telangana", "37" => "Andhra Pradesh", "38" => "Ladakh",
        "97" => "Other Territory", "99" => "Centre Jurisdiction",
        _ => return None,
    })
}

/// What a GST verification service says about a registration.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Registration {
    pub legal_name: String,
    pub trade_name: String,
    /// As the service reports it, for example "Active" or "Cancelled".
    pub status: String,
    pub address: String,
}
impl Registration {
    pub fn active(&self) -> bool {
        self.status.trim().eq_ignore_ascii_case("active")
    }
}

#[async_trait]
pub trait GstRegistry: Send + Sync {
    /// None when the service has no record of this number.
    async fn lookup(&self, g: &Gstin) -> Result<Option<Registration>>;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Step {
    Gstin,
    Firm,
    Address,
    Transport,
    Done,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Check {
    /// Not asked yet, or still being filled in.
    Pending,
    /// The buyer said they have no GST registration. The owner decides.
    NoGst,
    /// Passed the offline check; no verification service is set up.
    FormatOk,
    /// The verification service confirmed an active registration.
    Verified,
    /// The service has no record, or the registration isn't active.
    Failed,
    /// The service couldn't be reached; checked offline only for now.
    Unchecked,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Record {
    pub customer: String,
    pub step: Step,
    pub check: Check,
    pub gstin: Option<String>,
    pub state: Option<String>,
    pub firm: Option<String>,
    pub registration: Option<Registration>,
    /// The firm name given doesn't resemble the registered names. Shown to the owner; the buyer isn't blocked.
    pub name_mismatch: bool,
    pub address: Option<String>,
    pub city: Option<String>,
    pub transport: Option<String>,
    pub updated: String,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    paused: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    generation: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    completion: Option<Completion>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub(crate) struct Completion {
    pub request_id: String,
    pub owner_note: String,
}
impl Record {
    fn new(customer: &str) -> Result<Self> {
        Ok(Self { customer: customer.into(), step: Step::Gstin, check: Check::Pending, gstin: None, state: None, firm: None,
               registration: None, name_mismatch: false, address: None, city: None, transport: None, updated: String::new(),
               paused: false, generation: Some(event_id()?), completion: None })
    }
    pub fn complete(&self) -> bool {
        self.step == Step::Done
    }
}

/// What to say next, and whether the owner should hear about it.
#[derive(Debug, Clone, PartialEq)]
pub struct Turn {
    pub text: String,
    pub done: bool,
    pub tell_owner: Option<String>,
}

pub struct Kyc {
    store: Arc<dyn Store>,
    registry: Option<Arc<dyn GstRegistry>>,
    writing: Mutex<()>,
}

const ASK_GSTIN: &str = "Order ke liye aapka GST bill banega. Please apna 15-digit GST number bhejiye (jaise 24ABCDE1234F1Z5). GST nahi hai to \"no GST\" likhiye.";
const ASK_FIRM: &str = "Dhanyavaad. Aapki firm ka naam kya hai?";
const ASK_ADDRESS: &str = "Billing address kya hai? Shehar ka naam bhi likhiye.";
const ASK_TRANSPORT: &str = "Maal kis transport se bhejein, aur kis shehar mein delivery chahiye?";
const STOP_WORDS: [&str; 4] = ["cancel", "stop", "baad", "later"];

impl Kyc {
    pub fn new(store: Arc<dyn Store>, registry: Option<Arc<dyn GstRegistry>>) -> Self {
        Self { store, registry, writing: Mutex::new(()) }
    }

    pub fn get(&self, t: &Tenant, customer: &str) -> Result<Option<Record>> {
        let _guard = self.writing.lock().unwrap();
        Ok(self.load(t, customer)?.map(|(_, record)| record))
    }

    fn load(&self, t: &Tenant, customer: &str) -> Result<Option<(String, Record)>> {
        for id in [key(customer), legacy_key(customer)] {
            let key = t.key("kyc", &id);
            if let Some(bytes) = self.store.get(&key)? {
                let record: Record = serde_json::from_slice(&bytes).map_err(|e| Error::Storage(e.to_string()))?;
                if record.customer == customer {
                    return Ok(Some((key, record)));
                }
            }
        }
        Ok(None)
    }
    pub fn list(&self, t: &Tenant) -> Result<Vec<Record>> {
        self.store
            .scan(&t.key("kyc", ""))?
            .into_iter()
            .map(|(_, v)| serde_json::from_slice(&v).map_err(|e| Error::Storage(e.to_string())))
            .collect()
    }
    /// The owner can delete a buyer's details at any time, for example when asked to.
    pub fn delete(&self, t: &Tenant, customer: &str) -> Result<()> {
        let _guard = self.writing.lock().unwrap();
        let Some((key, _)) = self.load(t, customer)? else {
            return Err(Error::NotFound(customer.into()));
        };
        self.store.write(&[(key, None)])
    }
    fn save(&self, t: &Tenant, r: &mut Record, today: &str, previous_key: Option<String>) -> Result<()> {
        r.updated = today.into();
        let v = serde_json::to_vec(r).map_err(|e| Error::Storage(e.to_string()))?;
        let key = t.key("kyc", &key(&r.customer));
        let mut changes = vec![(key.clone(), Some(v))];
        if let Some(previous) = previous_key.filter(|previous| previous != &key) {
            changes.push((previous, None));
        }
        self.store.write(&changes)
    }

    pub(crate) fn completion(&self, t: &Tenant, customer: &str) -> Result<Option<Completion>> {
        Ok(self.get(t, customer)?.and_then(|record| record.completion))
    }

    pub fn acknowledge(&self, t: &Tenant, customer: &str, request_id: &str) -> Result<()> {
        let _guard = self.writing.lock().unwrap();
        if let Some((key, mut record)) = self.load(t, customer)?
            && record.completion.as_ref().is_some_and(|event| event.request_id == request_id)
        {
            record.completion = None;
            let updated = record.updated.clone();
            self.save(t, &mut record, &updated, Some(key))?;
        }
        Ok(())
    }

    /// Start asking, unless this buyer has already finished or is part way through.
    pub fn start(&self, t: &Tenant, customer: &str, today: &str) -> Result<Option<String>> {
        let _guard = self.writing.lock().unwrap();
        match self.load(t, customer)? {
            Some((_, r)) if r.complete() => Ok(None),
            Some((key, mut r)) => {
                if r.paused {
                    r.paused = false;
                    self.save(t, &mut r, today, Some(key))?;
                }
                Ok(Some(question(r.step).into()))
            }
            None => {
                let mut r = Record::new(customer)?;
                self.save(t, &mut r, today, None)?;
                Ok(Some(ASK_GSTIN.into()))
            }
        }
    }

    /// True while this buyer is part way through, so their next message is read as an answer.
    pub fn in_progress(&self, t: &Tenant, customer: &str) -> Result<bool> {
        Ok(self.get(t, customer)?.is_some_and(|r| !r.complete() && !r.paused))
    }

    /// Read one answer. None means the message isn't an answer (a question, say), so answer it normally.
    pub async fn answer(&self, t: &Tenant, customer: &str, text: &str, today: &str) -> Result<Option<Turn>> {
        let Some(snapshot) = self.get(t, customer)? else { return Ok(None) };
        let mut r = snapshot.clone();
        if r.complete() || r.paused {
            return Ok(None);
        }
        let words = tokens(text);
        if words.iter().any(|w| STOP_WORDS.contains(&w.as_str())) && words.len() <= 3 {
            r.paused = true;
            if !self.save_answer(t, &snapshot, &mut r, today)? {
                return Ok(None);
            }
            return Ok(Some(Turn { text: "Theek hai. Order ke time hum details phir maang lenge.".into(), done: false, tell_owner: None }));
        }
        let say = |t: &str| Some(Turn { text: t.into(), done: false, tell_owner: None });
        let question_like = text.contains('?') || words.iter().any(|w| ["rate", "price", "photo", "kitna", "kya"].contains(&w.as_str()));
        let mut tell = None;
        match r.step {
            Step::Gstin => {
                let no_gst = text.to_lowercase().replace(['.', '-'], " ").split_whitespace().collect::<Vec<_>>().join(" ");
                if ["no gst", "gst nahi", "gst nahin", "not registered", "unregistered", "gst nahi hai"].iter().any(|p| no_gst.contains(p)) {
                    r.check = Check::NoGst;
                    r.step = Step::Firm;
                    tell = Some(format!("{customer} says they have no GST registration."));
                } else {
                    match Gstin::find(text) {
                        None if question_like => return Ok(None),
                        None => return Ok(say(ASK_GSTIN)),
                        Some(Err(why)) => return Ok(say(why)),
                        Some(Ok(g)) => {
                            r.state = Some(g.state().into());
                            r.gstin = Some(g.as_str().into());
                            r.check = Check::FormatOk;
                            if let Some(reg) = &self.registry {
                                match reg.lookup(&g).await {
                                    Ok(Some(found)) => {
                                        r.check = if found.active() { Check::Verified } else { Check::Failed };
                                        if !found.active() {
                                            tell = Some(format!("{customer}'s GST number {} shows status \"{}\" on the GST portal.", g.as_str(), found.status));
                                        }
                                        r.registration = Some(found);
                                    }
                                    Ok(None) => {
                                        r.check = Check::Failed;
                                        tell = Some(format!("{customer}'s GST number {} was not found on the GST portal.", g.as_str()));
                                    }
                                    Err(_) => r.check = Check::Unchecked,
                                }
                            }
                            r.step = Step::Firm;
                        }
                    }
                }
            }
            Step::Firm if question_like => return Ok(None),
            Step::Firm => {
                let firm = clean(text, 80);
                if firm.chars().filter(|c| c.is_alphabetic()).count() < 2 {
                    return Ok(say(ASK_FIRM));
                }
                if let Some(reg) = &r.registration {
                    r.name_mismatch = !resembles(&firm, &reg.legal_name) && !resembles(&firm, &reg.trade_name);
                }
                r.firm = Some(firm);
                r.step = Step::Address;
            }
            Step::Address if question_like => return Ok(None),
            Step::Address => {
                let addr = clean(text, 200);
                if addr.chars().filter(|c| c.is_alphabetic()).count() < 6 {
                    return Ok(say(ASK_ADDRESS));
                }
                r.city = addr.rsplit([',', '\n']).map(str::trim).find(|p| p.chars().any(char::is_alphabetic)).map(|c| clean(c, 40));
                r.address = Some(addr);
                r.step = Step::Transport;
            }
            Step::Transport if question_like => return Ok(None),
            Step::Transport => {
                let tr = clean(text, 120);
                if tr.chars().filter(|c| c.is_alphabetic()).count() < 3 {
                    return Ok(say(ASK_TRANSPORT));
                }
                r.transport = Some(tr);
                r.step = Step::Done;
            }
            Step::Done => return Ok(None),
        }
        if r.complete() {
            let note = match r.check {
                Check::Verified if r.name_mismatch => " The firm name doesn't match the GST registration; please check.",
                Check::Verified => " GST verified on the portal.",
                Check::FormatOk => " GST number format checked (not verified on the portal).",
                Check::Unchecked => " The GST portal couldn't be reached; format checked only.",
                Check::Failed => " The GST number did not verify; please check before billing.",
                Check::NoGst => " No GST registration.",
                Check::Pending => "",
            };
            let summary = format!("KYC done for {}: {} {}, {}.{note}", customer, r.firm.as_deref().unwrap_or("?"),
                                  r.gstin.as_deref().unwrap_or("no GST"), r.city.as_deref().unwrap_or("?"));
            let owner_note = tell.map_or(summary.clone(), |x| format!("{x} {summary}"));
            r.completion = Some(Completion { request_id: event_id()?, owner_note: owner_note.clone() });
            if !self.save_answer(t, &snapshot, &mut r, today)? {
                return Ok(None);
            }
            return Ok(Some(Turn { text: "Dhanyavaad, aapki details save ho gayi hain. Hamari team order confirm karke aapse baat karegi.".into(),
                                  done: true, tell_owner: Some(owner_note) }));
        }
        if !self.save_answer(t, &snapshot, &mut r, today)? {
            return Ok(None);
        }
        Ok(Some(Turn { text: question(r.step).into(), done: false, tell_owner: tell }))
    }

    fn save_answer(&self, t: &Tenant, snapshot: &Record, record: &mut Record, today: &str) -> Result<bool> {
        let _guard = self.writing.lock().unwrap();
        let Some((key, current)) = self.load(t, &snapshot.customer)? else { return Ok(false) };
        if current != *snapshot {
            return Ok(false);
        }
        self.save(t, record, today, Some(key))?;
        Ok(true)
    }
}

fn question(s: Step) -> &'static str {
    match s {
        Step::Gstin => ASK_GSTIN,
        Step::Firm => ASK_FIRM,
        Step::Address => ASK_ADDRESS,
        Step::Transport | Step::Done => ASK_TRANSPORT,
    }
}

fn key(customer: &str) -> String {
    format!("v2-{:x}", Sha256::digest(customer.as_bytes()))
}

fn event_id() -> Result<String> {
    let mut bytes = [0; 16];
    getrandom::fill(&mut bytes).map_err(|e| Error::Storage(e.to_string()))?;
    Ok(format!("kyc-{:032x}", u128::from_be_bytes(bytes)))
}

fn legacy_key(customer: &str) -> String {
    customer.chars().filter(|c| c.is_ascii_alphanumeric() || *c == '+').take(40).collect()
}

/// One line, no control characters, at most `max` characters.
fn clean(text: &str, max: usize) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ").chars().filter(|c| !c.is_control()).take(max).collect()
}

/// "Asha Textiles" resembles "ASHA TEXTILES PRIVATE LIMITED"; "Ravi Traders" doesn't.
fn resembles(given: &str, registered: &str) -> bool {
    const FILLER: [&str; 8] = ["m", "s", "pvt", "private", "ltd", "limited", "llp", "and"];
    let words = |s: &str| tokens(s).into_iter().filter(|w| w.len() > 1 && !FILLER.contains(&w.as_str())).collect::<Vec<_>>();
    let (a, b) = (words(given), words(registered));
    !a.is_empty() && !b.is_empty() && a.iter().filter(|w| b.contains(w)).count() * 2 >= a.len().min(b.len())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn check_character_matches_known_numbers() {
        // Published examples of valid GSTINs, and their check characters.
        for g in ["27AAPFU0939F1ZV", "29AAGCB7383J1Z4"] {
            assert_eq!(checksum(&g.as_bytes()[..14]) as char, g.chars().last().unwrap(), "{g}");
        }
    }
}
