//! Task boards and the daily plan.
use crate::{Error, Result, Store, tenant::Tenant};
use chrono::NaiveDate;
use serde::{Deserialize, Serialize};
use std::sync::{Arc, Mutex};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    Todo,
    Doing,
    Blocked,
    Done,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Task {
    pub id: u64,
    pub title: String,
    pub board: String,
    pub status: Status,
    /// 1 is most urgent.
    pub priority: u8,
    pub due: Option<NaiveDate>,
    pub assignee: Option<String>,
}
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NewTask {
    pub title: String,
    #[serde(default = "general")]
    pub board: String,
    #[serde(default = "normal")]
    pub priority: u8,
    pub due: Option<NaiveDate>,
    pub assignee: Option<String>,
    /// Retrying with the same key returns the first task instead of a duplicate.
    pub request_id: Option<String>,
}
fn general() -> String {
    "General".into()
}
fn normal() -> u8 {
    2
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Plan {
    pub overdue: Vec<Task>,
    pub today: Vec<Task>,
    pub next: Vec<Task>,
}

pub struct Work {
    store: Arc<dyn Store>,
    lock: Mutex<()>,
}

impl Work {
    pub fn new(store: Arc<dyn Store>) -> Self {
        Self {
            store,
            lock: Mutex::new(()),
        }
    }
    pub fn add(&self, t: &Tenant, new: NewTask) -> Result<Task> {
        let title = new.title.trim();
        if title.is_empty() || title.chars().count() > 300 {
            return Err(Error::Invalid(
                "a task needs a title of 1-300 characters".into(),
            ));
        }
        if !(1..=3).contains(&new.priority) {
            return Err(Error::Invalid("priority must be 1, 2 or 3".into()));
        }
        let _guard = self.lock.lock().unwrap();
        let request = new.request_id.as_ref().map(|r| t.key("request", r));
        if let Some(b) = request
            .as_ref()
            .map(|k| self.store.get(k))
            .transpose()?
            .flatten()
        {
            return self.get(t, decode(&b)?);
        }
        let counter = t.key("counter", "task");
        let id: u64 = self
            .store
            .get(&counter)?
            .map(|b| decode(&b))
            .transpose()?
            .unwrap_or(0)
            + 1;
        let task = Task {
            id,
            title: title.into(),
            board: new.board,
            status: Status::Todo,
            priority: new.priority,
            due: new.due,
            assignee: new.assignee,
        };
        let mut changes = vec![
            (counter, Some(encode(&id)?)),
            (key(t, id), Some(encode(&task)?)),
        ];
        if let Some(k) = request {
            changes.push((k, Some(encode(&id)?)));
        }
        self.store.write(&changes)?;
        Ok(task)
    }
    pub fn get(&self, t: &Tenant, id: u64) -> Result<Task> {
        decode(
            &self
                .store
                .get(&key(t, id))?
                .ok_or_else(|| Error::NotFound(format!("task {id}")))?,
        )
    }
    pub fn set_status(&self, t: &Tenant, id: u64, status: Status) -> Result<Task> {
        let _guard = self.lock.lock().unwrap();
        let mut task = self.get(t, id)?;
        task.status = status;
        self.store.write(&[(key(t, id), Some(encode(&task)?))])?;
        Ok(task)
    }
    pub fn list(&self, t: &Tenant) -> Result<Vec<Task>> {
        self.store
            .scan(&t.key("task", ""))?
            .iter()
            .map(|(_, b)| decode(b))
            .collect()
    }
    pub fn plan(&self, t: &Tenant, today: NaiveDate) -> Result<Plan> {
        let mut open: Vec<Task> = self
            .list(t)?
            .into_iter()
            .filter(|x| x.status != Status::Done)
            .collect();
        open.sort_by_key(|x| (x.due.unwrap_or(NaiveDate::MAX), x.priority, x.id));
        let (overdue, rest): (Vec<_>, Vec<_>) = open
            .into_iter()
            .partition(|x| x.due.is_some_and(|d| d < today));
        let (mut now, mut next): (Vec<_>, Vec<_>) =
            rest.into_iter().partition(|x| x.due == Some(today));
        now.sort_by_key(|x| (x.priority, x.id));
        next.truncate(5);
        Ok(Plan {
            overdue,
            today: now,
            next,
        })
    }
}
fn key(t: &Tenant, id: u64) -> String {
    t.key("task", &format!("{id:012}"))
}
fn encode<T: Serialize>(v: &T) -> Result<Vec<u8>> {
    serde_json::to_vec(v).map_err(|e| Error::Storage(e.to_string()))
}
fn decode<T: serde::de::DeserializeOwned>(b: &[u8]) -> Result<T> {
    serde_json::from_slice(b).map_err(|e| Error::Storage(e.to_string()))
}
