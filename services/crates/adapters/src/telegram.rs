//! Telegram long polling. A chat can do nothing until it is paired with a one-time code.
use crate::{models::Endpoint, random_u64};
use biz_core::{Error, Result, Store, assistant::Assistant, tenant::Tenant};
use serde_json::{Value, json};
use std::{
    sync::{Arc, Mutex},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

const MAX_VOICE: usize = 5_000_000;
const CODE_LIFE: u64 = 900;
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs()
}

pub struct Pairing {
    store: Arc<dyn Store>,
    lock: Mutex<()>,
}
impl Pairing {
    pub fn new(store: Arc<dyn Store>) -> Self {
        Self {
            store,
            lock: Mutex::new(()),
        }
    }
    pub fn code(&self, t: &Tenant) -> Result<String> {
        let code = format!("{:016x}", random_u64());
        self.store.write(&[(
            format!("pair/{code}"),
            Some(format!("{} {}", now() + CODE_LIFE, t.as_str()).into_bytes()),
        )])?;
        Ok(code)
    }
    pub fn redeem(&self, code: &str, chat: i64) -> Result<bool> {
        let _one = self.lock.lock().unwrap();
        let key = format!("pair/{code}");
        let Some(b) = self.store.get(&key)? else {
            return Ok(false);
        };
        let s = String::from_utf8_lossy(&b);
        let Some((until, tenant)) = s.split_once(' ') else {
            return Ok(false);
        };
        let live = until.parse::<u64>().unwrap_or(0) >= now();
        let mut changes = vec![(key, None)];
        if live {
            changes.push((format!("chat/{chat}"), Some(tenant.as_bytes().to_vec())));
        }
        self.store.write(&changes)?;
        Ok(live)
    }
    pub fn tenant(&self, chat: i64) -> Result<Option<Tenant>> {
        self.store
            .get(&format!("chat/{chat}"))?
            .map(|b| Tenant::parse(&String::from_utf8_lossy(&b)))
            .transpose()
    }
    /// Disconnect every chat of a business and void its unused codes.
    pub fn unpair(&self, t: &Tenant) -> Result<usize> {
        let _one = self.lock.lock().unwrap();
        let mine = |v: &[u8]| String::from_utf8_lossy(v).rsplit(' ').next() == Some(t.as_str());
        let mut rows = self.store.scan("chat/")?;
        rows.extend(self.store.scan("pair/")?);
        let gone: Vec<_> = rows
            .into_iter()
            .filter(|(_, v)| mine(v))
            .map(|(k, _)| (k, None))
            .collect();
        self.store.write(&gone)?;
        Ok(gone.len())
    }
}

pub struct Telegram {
    http: reqwest::Client,
    base: String,
    token: String,
    stt: Option<Endpoint>,
    assistant: Arc<Assistant>,
    pairing: Arc<Pairing>,
    store: Arc<dyn Store>,
}
impl Telegram {
    pub fn new(
        base: &str,
        token: String,
        stt: Option<Endpoint>,
        assistant: Arc<Assistant>,
        pairing: Arc<Pairing>,
        store: Arc<dyn Store>,
    ) -> Self {
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(60))
            .build()
            .expect("http client");
        Self {
            http,
            base: base.into(),
            token,
            stt,
            assistant,
            pairing,
            store,
        }
    }
    /// Errors never carry the URL, because Telegram puts the bot token in it.
    async fn api(&self, method: &str, body: Value) -> Result<Value> {
        let down = |_| Error::Unavailable("Telegram".into());
        let v: Value = self
            .http
            .post(format!("{}/bot{}/{method}", self.base, self.token))
            .json(&body)
            .send()
            .await
            .map_err(down)?
            .json()
            .await
            .map_err(down)?;
        if v["ok"] == true {
            Ok(v["result"].clone())
        } else {
            Err(Error::Unavailable("Telegram".into()))
        }
    }
    pub async fn run(self) {
        loop {
            if let Err(e) = self.poll(50).await {
                eprintln!("telegram: {e}");
                tokio::time::sleep(Duration::from_secs(5)).await;
            }
        }
    }
    pub async fn poll(&self, wait: u64) -> Result<()> {
        let key = "telegram/offset".to_string();
        let offset: i64 = self
            .store
            .get(&key)?
            .and_then(|b| String::from_utf8(b).ok()?.parse().ok())
            .unwrap_or(0);
        let updates = self
            .api(
                "getUpdates",
                json!({"offset": offset, "timeout": wait, "allowed_updates": ["message"]}),
            )
            .await?;
        for u in updates.as_array().into_iter().flatten() {
            let Some(id) = u["update_id"].as_i64() else {
                continue;
            };
            // Saved first: after a crash a message may be lost, but an action never runs twice.
            self.store
                .write(&[(key.clone(), Some((id + 1).to_string().into_bytes()))])?;
            if let Err(e) = self.handle(&u["message"], id).await {
                eprintln!("telegram message: {e}");
            }
        }
        Ok(())
    }
    async fn handle(&self, m: &Value, update: i64) -> Result<()> {
        let Some(chat) = m["chat"]["id"]
            .as_i64()
            .filter(|_| m["chat"]["type"] == "private")
        else {
            return Ok(());
        };
        let typed = m["text"].as_str().unwrap_or("").trim();
        if let Some(code) = typed.strip_prefix("/start ") {
            let ok = self.pairing.redeem(code.trim(), chat)?;
            return self
                .say(
                    chat,
                    if ok {
                        "Connected. Say \"help\" to see what I can do."
                    } else {
                        "That code is wrong, used or expired. Please ask for a new one."
                    },
                )
                .await;
        }
        let Some(t) = self.pairing.tenant(chat)? else {
            return self.say(chat, "This chat isn't connected to a business. Open the link your provider sent you.").await;
        };
        let spoken = m["voice"].is_object();
        let heard = if spoken {
            self.listen(&m["voice"]).await
        } else {
            Ok(typed.to_string())
        };
        let text = match heard {
            Ok(s) if !s.is_empty() => s,
            Ok(_) => return self.say(chat, "I can read text and voice notes.").await,
            Err(Error::Invalid(why)) => return self.say(chat, &why).await,
            Err(_) => {
                return self
                    .say(chat, "I couldn't hear that. Please try again or type it.")
                    .await;
            }
        };
        let answer = match self
            .assistant
            .owner(&t, &format!("tg:{chat}"), &text, &format!("tg:{update}"))
            .await
        {
            Ok(r) => r.text,
            Err(Error::Invalid(m)) => m,
            Err(Error::NotFound(_)) => "I couldn't find that.".into(),
            Err(e) => {
                eprintln!("assistant: {e}");
                "Something isn't working right now. Please try again shortly.".into()
            }
        };
        self.say(
            chat,
            &if spoken {
                format!("I heard: \"{text}\"\n\n{answer}")
            } else {
                answer
            },
        )
        .await
    }
    async fn listen(&self, v: &Value) -> Result<String> {
        let long = || Error::Invalid("Please keep voice notes under 2 minutes.".into());
        let stt = self.stt.as_ref().ok_or_else(|| {
            Error::Invalid("Voice isn't set up yet. Please type your message.".into())
        })?;
        if v["duration"].as_u64().unwrap_or(0) > 120
            || v["file_size"].as_u64().unwrap_or(0) as usize > MAX_VOICE
        {
            return Err(long());
        }
        let f = self
            .api("getFile", json!({"file_id": v["file_id"]}))
            .await?;
        let path = f["file_path"]
            .as_str()
            .ok_or_else(|| Error::Unavailable("Telegram".into()))?;
        let down = |_| Error::Unavailable("Telegram".into());
        let r = self
            .http
            .get(format!("{}/file/bot{}/{path}", self.base, self.token))
            .send()
            .await
            .map_err(down)?
            .error_for_status()
            .map_err(down)?;
        if r.content_length().unwrap_or(0) as usize > MAX_VOICE {
            return Err(long());
        }
        stt.transcribe(r.bytes().await.map_err(down)?.to_vec(), "audio/ogg")
            .await
    }
    async fn say(&self, chat: i64, text: &str) -> Result<()> {
        let text: String = text.chars().take(4000).collect();
        self.api("sendMessage", json!({"chat_id": chat, "text": text}))
            .await
            .map(|_| ())
    }
}
