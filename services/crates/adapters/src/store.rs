use biz_core::{Error, Result, Store};
use redb::{Database, ReadableDatabase, ReadableTable, TableDefinition};

const T: TableDefinition<&str, &[u8]> = TableDefinition::new("kv");
pub struct Redb(Database);
fn e(x: impl std::fmt::Display) -> Error {
    Error::Storage(x.to_string())
}
impl Redb {
    pub fn open(path: &str) -> Result<Self> {
        if let Some(dir) = std::path::Path::new(path).parent() {
            std::fs::create_dir_all(dir).map_err(e)?;
        }
        let db = Database::create(path).map_err(e)?;
        let w = db.begin_write().map_err(e)?;
        w.open_table(T).map_err(e)?;
        w.commit().map_err(e)?;
        Ok(Self(db))
    }
}
impl Store for Redb {
    fn get(&self, key: &str) -> Result<Option<Vec<u8>>> {
        let t = self.0.begin_read().map_err(e)?.open_table(T).map_err(e)?;
        let v = t.get(key).map_err(e)?;
        Ok(v.map(|v| v.value().to_vec()))
    }
    fn write(&self, changes: &[(String, Option<Vec<u8>>)]) -> Result<()> {
        let w = self.0.begin_write().map_err(e)?;
        {
            let mut t = w.open_table(T).map_err(e)?;
            for (k, v) in changes {
                match v {
                    Some(v) => drop(t.insert(k.as_str(), v.as_slice()).map_err(e)?),
                    None => drop(t.remove(k.as_str()).map_err(e)?),
                }
            }
        }
        w.commit().map_err(e)
    }
    fn scan(&self, prefix: &str) -> Result<Vec<(String, Vec<u8>)>> {
        let t = self.0.begin_read().map_err(e)?.open_table(T).map_err(e)?;
        let mut out = vec![];
        for row in t.range(prefix..).map_err(e)? {
            let (k, v) = row.map_err(e)?;
            if !k.value().starts_with(prefix) {
                break;
            }
            out.push((k.value().to_string(), v.value().to_vec()));
        }
        Ok(out)
    }
}
