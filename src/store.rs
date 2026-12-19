//! Persistence: one SQLite database per repo (`.tint/tint.db`, WAL mode).
//!
//! Two kinds of rows:
//!   * **replicated** — envelopes, group ops, refs. These travel to peers anyway and are
//!     already sealed (AES-256-GCM to group keys) and signed (ML-DSA-87), so they're
//!     stored as-is: a stolen disk yields the same ciphertext a peer already holds.
//!   * **private** — this device's private keys, grants, the audit log, the peer list.
//!     Each row is AES-256-GCM under the vault key (see `vault.rs`), with the row's
//!     identity (`kind/key`) as associated data, so rows can't be swapped or replayed
//!     between slots. Without the vault factors these rows are noise.
//!
//! SQLite has no row-level security (it's a library; whoever can read the file can read
//! every row). In tint, the "row policy" is cryptographic: a row you aren't entitled to
//! is a row you can't decrypt. That holds even against someone with the raw file, which
//! server-side RLS can't offer.

use std::collections::{BTreeMap, BTreeSet};
use std::path::Path;

use anyhow::{Context, Result, anyhow, bail};
use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use zeroize::Zeroizing;

use crate::crypto::{self, Card, DeviceId, DeviceSecrets, Key32};
use crate::group::{Ops, SignedOp};
use crate::model::{Envelope, ObjectId};
use crate::repo::{AuditEntry, Grant, SignedRef};
use crate::vault::{Factor, VaultMeta};

pub const SCHEMA_VERSION: i64 = 2;

const SCHEMA: &str = "
CREATE TABLE IF NOT EXISTS meta     (k TEXT PRIMARY KEY, v BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS envelopes(id BLOB PRIMARY KEY, public INTEGER NOT NULL, author BLOB NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS ops      (hash BLOB PRIMARY KEY, grp TEXT NOT NULL, author BLOB NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS refs     (name TEXT NOT NULL, author BLOB NOT NULL, seq INTEGER NOT NULL, body BLOB NOT NULL,
                                     PRIMARY KEY (name, author));
CREATE TABLE IF NOT EXISTS pending  (id BLOB PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS trusted  (id BLOB PRIMARY KEY);
CREATE TABLE IF NOT EXISTS private  (kind TEXT NOT NULL, k TEXT NOT NULL, ct BLOB NOT NULL, PRIMARY KEY (kind, k));
";

/// A join request waiting for an admin. `code` is the pairing code from the live ceremony.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Pending {
    pub card: Card,
    pub code: Option<String>,
    pub time: u64,
}

/// A peer we sync with: its iroh ticket and (once known) which device it is.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Peer {
    pub name: String,
    pub ticket: String,
    pub device: Option<DeviceId>,
}

#[derive(Default)]
pub struct Store {
    pub envelopes: BTreeMap<ObjectId, Envelope>,
    /// Each group's op DAG, as a set keyed by op hash (grow-only).
    pub ops: BTreeMap<String, Ops>,
    pub refs: BTreeMap<(String, DeviceId), SignedRef>,
    pub pending: BTreeMap<DeviceId, Pending>,
    /// Keyed by iroh endpoint id.
    pub peers: BTreeMap<[u8; 32], Peer>,
    pub grants: BTreeMap<String, Grant>,
    pub audit: Vec<AuditEntry>,
    /// Devices whose cards were verified directly (pairing code or fingerprint), plus self.
    pub trusted: BTreeSet<DeviceId>,
    /// Join requests resolved (approved or dropped) since load: deleted on save.
    pub pending_done: BTreeSet<DeviceId>,
}

pub fn db_path(dir: &Path) -> std::path::PathBuf {
    dir.join("tint.db")
}

pub fn connect(dir: &Path) -> Result<Connection> {
    let conn = Connection::open(db_path(dir)).context("open .tint/tint.db")?;
    conn.busy_timeout(std::time::Duration::from_secs(10))?;
    conn.pragma_update(None, "journal_mode", "WAL")?;
    conn.pragma_update(None, "synchronous", "NORMAL")?;
    conn.execute_batch(SCHEMA)?;
    Ok(conn)
}

fn enc<T: Serialize>(v: &T) -> Vec<u8> {
    postcard::to_stdvec(v).expect("serialize")
}

fn dec<T: DeserializeOwned>(b: &[u8]) -> Result<T> {
    postcard::from_bytes(b).context("corrupt row")
}

fn private_aad(kind: &str, k: &str) -> Vec<u8> {
    format!("tint/private/v1/{kind}/{k}").into_bytes()
}

pub fn put_meta(conn: &Connection, k: &str, v: &[u8]) -> Result<()> {
    conn.execute("INSERT OR REPLACE INTO meta (k, v) VALUES (?1, ?2)", params![k, v])?;
    Ok(())
}

pub fn get_meta(conn: &Connection, k: &str) -> Result<Option<Vec<u8>>> {
    Ok(conn.query_row("SELECT v FROM meta WHERE k = ?1", [k], |r| r.get(0)).optional()?)
}

pub fn write_vault_meta(conn: &Connection, m: &VaultMeta) -> Result<()> {
    put_meta(conn, "schema", &SCHEMA_VERSION.to_be_bytes())?;
    put_meta(conn, "vault.id", m.id.as_bytes())?;
    put_meta(conn, "vault.factors", m.describe_csv().as_bytes())?;
    put_meta(conn, "vault.pass_salt", &m.pass_salt)?;
    Ok(())
}

pub fn read_vault_meta(conn: &Connection) -> Result<VaultMeta> {
    let schema = get_meta(conn, "schema")?.context("not a tint database (missing schema)")?;
    let v = i64::from_be_bytes(schema.as_slice().try_into().map_err(|_| anyhow!("bad schema row"))?);
    if v != SCHEMA_VERSION {
        bail!("this repo uses store schema {v}; this tint understands {SCHEMA_VERSION} (schema 1 predates the membership DAG: re-run `tint init` and re-join)");
    }
    let id = String::from_utf8(get_meta(conn, "vault.id")?.context("missing vault id")?)?;
    let factors = Factor::parse_list(&String::from_utf8(get_meta(conn, "vault.factors")?.context("missing vault factors")?)?)?;
    let pass_salt = get_meta(conn, "vault.pass_salt")?
        .context("missing vault salt")?
        .as_slice()
        .try_into()
        .map_err(|_| anyhow!("bad vault salt"))?;
    Ok(VaultMeta { id, factors, pass_salt })
}

impl VaultMeta {
    pub fn describe_csv(&self) -> String {
        self.factors.iter().map(|f| f.name()).collect::<Vec<_>>().join(",")
    }
}

fn put_private<T: Serialize>(conn: &Connection, key: &Key32, kind: &str, k: &str, v: &T) -> Result<()> {
    let pt = Zeroizing::new(enc(v));
    let ct = crypto::aead_seal(key, &private_aad(kind, k), &pt);
    conn.execute("INSERT OR REPLACE INTO private (kind, k, ct) VALUES (?1, ?2, ?3)", params![kind, k, ct])?;
    Ok(())
}

fn get_private<T: DeserializeOwned>(conn: &Connection, key: &Key32, kind: &str) -> Result<Vec<(String, T)>> {
    let mut stmt = conn.prepare("SELECT k, ct FROM private WHERE kind = ?1 ORDER BY k")?;
    let rows = stmt.query_map([kind], |r| Ok((r.get::<_, String>(0)?, r.get::<_, Vec<u8>>(1)?)))?;
    let mut out = vec![];
    for row in rows {
        let (k, ct) = row?;
        let pt = crypto::aead_open(key, &private_aad(kind, &k), &ct)
            .map_err(|_| anyhow!("can't decrypt private row {kind}/{k}: wrong vault key (or tampered database)"))?;
        out.push((k, dec(&pt)?));
    }
    Ok(out)
}

pub fn save_device(conn: &Connection, key: &Key32, sk: &DeviceSecrets) -> Result<()> {
    put_private(conn, key, "device", "self", sk)
}

pub fn load_device(conn: &Connection, key: &Key32) -> Result<DeviceSecrets> {
    get_private::<DeviceSecrets>(conn, key, "device")?.into_iter().next().map(|(_, d)| d).context("no device secrets in this repo")
}

impl Store {
    pub fn load(conn: &Connection, key: &Key32) -> Result<Store> {
        let mut st = Store::default();
        {
            let mut q = conn.prepare("SELECT body FROM envelopes")?;
            for b in q.query_map([], |r| r.get::<_, Vec<u8>>(0))? {
                let e: Envelope = dec(&b?)?;
                st.envelopes.insert(e.id, e);
            }
            let mut q = conn.prepare("SELECT body FROM ops")?;
            for b in q.query_map([], |r| r.get::<_, Vec<u8>>(0))? {
                let op: SignedOp = dec(&b?)?;
                st.ops.entry(op.op.group.clone()).or_default().insert(op.hash(), op);
            }
            let mut q = conn.prepare("SELECT body FROM refs")?;
            for b in q.query_map([], |r| r.get::<_, Vec<u8>>(0))? {
                let r: SignedRef = dec(&b?)?;
                st.refs.insert((r.name.clone(), r.author), r);
            }
            let mut q = conn.prepare("SELECT body FROM pending")?;
            for b in q.query_map([], |r| r.get::<_, Vec<u8>>(0))? {
                let p: Pending = dec(&b?)?;
                st.pending.insert(p.card.id, p);
            }
            let mut q = conn.prepare("SELECT id FROM trusted")?;
            for b in q.query_map([], |r| r.get::<_, Vec<u8>>(0))? {
                st.trusted.insert(crypto::Id(b?.as_slice().try_into().map_err(|_| anyhow!("bad trusted id"))?));
            }
        }
        for (_, g) in get_private::<Grant>(conn, key, "grant")? {
            st.grants.insert(g.id.clone(), g);
        }
        st.audit = get_private::<AuditEntry>(conn, key, "audit")?.into_iter().map(|(_, a)| a).collect();
        for (_, p) in get_private::<(Vec<u8>, Peer)>(conn, key, "peer")? {
            st.peers.insert(p.0.as_slice().try_into().map_err(|_| anyhow!("bad peer id"))?, p.1);
        }
        Ok(st)
    }

    /// Write everything back in one transaction. (Playground-sized: rewrites all rows. The
    /// next step is write-through mutations so large repos don't pay O(n) per command.)
    pub fn save(&self, conn: &mut Connection, key: &Key32) -> Result<()> {
        let tx = conn.transaction_with_behavior(rusqlite::TransactionBehavior::Immediate)?;
        {
            let mut q = tx.prepare("INSERT OR REPLACE INTO envelopes (id, public, author, body) VALUES (?1, ?2, ?3, ?4)")?;
            for e in self.envelopes.values() {
                q.execute(params![e.id.0.as_slice(), e.is_public(), e.author.0.as_slice(), enc(e)])?;
            }
            let mut q = tx.prepare("INSERT OR IGNORE INTO ops (hash, grp, author, body) VALUES (?1, ?2, ?3, ?4)")?;
            for (g, set) in &self.ops {
                for (h, op) in set {
                    q.execute(params![h.0.as_slice(), g, op.author.0.as_slice(), enc(op)])?;
                }
            }
            let mut q = tx.prepare("INSERT OR REPLACE INTO refs (name, author, seq, body) VALUES (?1, ?2, ?3, ?4)")?;
            for r in self.refs.values() {
                q.execute(params![r.name, r.author.0.as_slice(), r.seq as i64, enc(r)])?;
            }
            // Union semantics everywhere (nothing is rewritten from a stale copy), so two tint
            // processes on one repo — `tint serve` plus a command — never clobber each other.
            let mut q = tx.prepare("DELETE FROM pending WHERE id = ?1")?;
            for id in &self.pending_done {
                q.execute(params![id.0.as_slice()])?;
            }
            let mut q = tx.prepare("INSERT OR REPLACE INTO pending (id, body) VALUES (?1, ?2)")?;
            for p in self.pending.values() {
                q.execute(params![p.card.id.0.as_slice(), enc(p)])?;
            }
            let mut q = tx.prepare("INSERT OR IGNORE INTO trusted (id) VALUES (?1)")?;
            for id in &self.trusted {
                q.execute(params![id.0.as_slice()])?;
            }
            for g in self.grants.values() {
                put_private(&tx, key, "grant", &g.id, g)?;
            }
            for a in &self.audit {
                put_private(&tx, key, "audit", &a.row_key(), a)?;
            }
            for (id, p) in &self.peers {
                put_private(&tx, key, "peer", &hex::encode(id), &(id.to_vec(), p.clone()))?;
            }
        }
        tx.commit()?;
        Ok(())
    }
}
