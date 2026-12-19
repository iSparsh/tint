//! Content-addressed objects, sealed envelopes, and the path policy.
//!
//! The central trick: an object's id is `SHA-384(plaintext)`, and every plaintext
//! carries a *keyed salt* derived from the key it is sealed under. So:
//!   * readers verify integrity after decrypting (id == hash(plaintext));
//!   * outsiders can't brute-force low-entropy contents from the id;
//!   * the id stays the same when an object is declassified (published),
//!     which is what lets "publish" be an ACL flip rather than a rewrite.

use std::collections::BTreeMap;
use std::fmt;

use anyhow::{Context, Result};
use globset::{Glob, GlobMatcher};
use serde::{Deserialize, Serialize};

use crate::crypto::{self, Device, DeviceId, Id, Key32};

pub const CODE: &str = "code";

pub type ObjectId = Id;

#[derive(Serialize, Deserialize, Clone, Debug)]
pub enum Object {
    Blob { salt: [u8; 16], data: Vec<u8> },
    Tree { salt: [u8; 16], entries: BTreeMap<String, ObjectId> },
    Commit(Commit),
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Commit {
    pub salt: [u8; 16],
    /// Which layer of the working copy this commit snapshots (`code`, `dev`, `prod`, ...).
    pub layer: String,
    pub parents: Vec<ObjectId>,
    pub tree: ObjectId,
    pub author: DeviceId,
    pub author_name: String,
    pub message: String,
    pub time: u64,
    /// The jj change this snapshot was taken alongside, if run inside a jj repo.
    pub jj_change: Option<String>,
}

impl Object {
    pub fn encode(&self) -> Vec<u8> {
        postcard::to_stdvec(self).expect("serialize object")
    }
    pub fn decode(bytes: &[u8]) -> Result<Self> {
        postcard::from_bytes(bytes).context("decode object")
    }
    pub fn id(&self) -> ObjectId {
        crypto::sha384(&[b"tint/object/v1", &self.encode()])
    }
}

/// Deterministic for key holders (so unchanged files dedupe), unguessable for everyone else.
pub fn keyed_salt(salt_key: &Key32, parts: &[&[u8]]) -> [u8; 16] {
    crypto::hmac384(salt_key, parts)[..16].try_into().unwrap()
}

/// Which keys an object is sealed under. Multiple keys = all are needed (intersection of readers).
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum KeyRef {
    /// A group epoch, by its random id (epochs form a DAG under concurrency, so no counter).
    Group { name: String, epoch: Id },
    SelfKey(DeviceId),
}

impl fmt::Display for KeyRef {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            KeyRef::Group { name, epoch } => write!(f, "group:{name}@{}", &crate::crypto::short(epoch)[..6]),
            KeyRef::SelfKey(id) => write!(f, "self:{}", crate::crypto::short(id)),
        }
    }
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub enum Seal {
    Public,
    /// `body` is `salt ‖ nonce ‖ AES-256-GCM(ciphertext)` (see `crypto::aead_seal`).
    Sealed { keys: Vec<KeyRef> },
}

/// What actually travels between peers. Members may hold any envelope; only key holders
/// can open a sealed one. Every envelope is signed (ML-DSA-87) by the device that sealed
/// it, so peers only store envelopes written by someone allowed to write them.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Envelope {
    pub id: ObjectId,
    pub seal: Seal,
    pub body: Vec<u8>,
    pub author: DeviceId,
    pub sig: Vec<u8>,
}

impl Envelope {
    fn signed_bytes(id: &ObjectId, seal: &Seal, body: &[u8], author: &DeviceId) -> Vec<u8> {
        let digest = crypto::sha384(&[body]);
        postcard::to_stdvec(&("tint envelope v1", id, seal, digest, author)).unwrap()
    }
    pub fn new(dev: &Device, id: ObjectId, seal: Seal, body: Vec<u8>) -> Self {
        let author = dev.id();
        let sig = dev.sign(&Self::signed_bytes(&id, &seal, &body, &author));
        Envelope { id, seal, body, author, sig }
    }
    pub fn verify(&self, author: &crypto::Card) -> bool {
        author.id == self.author && author.check(&Self::signed_bytes(&self.id, &self.seal, &self.body, &self.author), &self.sig)
    }
    pub fn keys(&self) -> &[KeyRef] {
        match &self.seal {
            Seal::Public => &[],
            Seal::Sealed { keys } => keys,
        }
    }
    pub fn is_public(&self) -> bool {
        matches!(self.seal, Seal::Public)
    }
    pub fn label(&self) -> String {
        match &self.seal {
            Seal::Public => "public".into(),
            Seal::Sealed { keys } => keys.iter().map(|k| k.to_string()).collect::<Vec<_>>().join("+"),
        }
    }
}

pub fn seal_aad(id: &ObjectId, keys: &[KeyRef]) -> Vec<u8> {
    let mut aad = b"tint/seal/v1".to_vec();
    aad.extend(id.0);
    aad.extend(postcard::to_stdvec(keys).unwrap());
    aad
}

pub fn combine_keys(keys: &[Key32]) -> Key32 {
    crypto::hkdf384(b"tint/object-key/v1", &keys.concat(), &[])
}

/// `tint.policy`: first matching rule decides which layer a path belongs to.
pub struct Policy {
    rules: Vec<(String, GlobMatcher, String)>,
}

pub const DEFAULT_POLICY: &str = "\
# tint.policy: route paths to layers. First match wins; unmatched paths are `code`.
# `code` is draft-private to its author until published.
# Any other layer is sealed to the group of the same name.
**/.env*           -> dev
deploy/prod.env    -> prod
";

impl Policy {
    pub fn parse(text: &str) -> Result<Self> {
        let mut rules = vec![];
        for (n, line) in text.lines().enumerate() {
            let line = line.split('#').next().unwrap().trim();
            if line.is_empty() {
                continue;
            }
            let (pat, layer) = line.split_once("->").with_context(|| format!("tint.policy:{}: expected `glob -> layer`", n + 1))?;
            let (pat, layer) = (pat.trim(), layer.trim());
            rules.push((pat.to_string(), Glob::new(pat)?.compile_matcher(), layer.to_string()));
        }
        Ok(Policy { rules })
    }

    pub fn layer_for(&self, path: &str) -> &str {
        self.rules.iter().find(|(_, m, _)| m.is_match(path)).map(|(_, _, l)| l.as_str()).unwrap_or(CODE)
    }

    pub fn secret_globs(&self) -> Vec<String> {
        self.rules.iter().filter(|(_, _, l)| l != CODE).map(|(p, _, _)| p.clone()).collect()
    }
}

/// Parse `KEY=value` lines (dotenv-ish). Good enough for a playground.
pub fn parse_env(text: &str) -> Vec<(String, String)> {
    text.lines()
        .filter_map(|l| {
            let l = l.trim();
            let l = l.strip_prefix("export ").unwrap_or(l);
            if l.starts_with('#') {
                return None;
            }
            let (k, v) = l.split_once('=')?;
            let v = v.trim().trim_matches('"').trim_matches('\'');
            let k = k.trim();
            (!k.is_empty() && k.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')).then(|| (k.to_string(), v.to_string()))
        })
        .collect()
}
