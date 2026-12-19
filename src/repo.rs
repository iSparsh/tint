//! A tint repo: the working copy, the local envelope store, and the operations on them.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use anyhow::{Context, Result, bail};
use rusqlite::Connection;
use serde::{Deserialize, Serialize};
use zeroize::Zeroizing;

use crate::crypto::{self, Card, Device, DeviceId, Id, Key32};
use crate::group::{self, Admit, EpochId, GroupState, Op, OpId, OpKind, Policy as GroupPolicy, SignedOp, Tier};
use crate::model::*;
use crate::store::{self, Pending, Store};
use crate::vault::{self, Factor, VaultMeta};

pub fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs()
}

pub fn now_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_millis() as u64
}

/// A movable, signed pointer: `draft/code`, `code` (published), `dev`, `prod`, `review/<group>`.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct SignedRef {
    pub name: String,
    pub author: DeviceId,
    pub head: ObjectId,
    pub seq: u64,
    pub time: u64,
    pub sig: Vec<u8>,
}

impl SignedRef {
    fn msg(name: &str, author: &DeviceId, head: &ObjectId, seq: u64, time: u64) -> Vec<u8> {
        postcard::to_stdvec(&("tint ref v1", name, author, head, seq, time)).unwrap()
    }
    pub fn verify(&self, author: &Card) -> bool {
        author.id == self.author && author.check(&Self::msg(&self.name, &self.author, &self.head, self.seq, self.time), &self.sig)
    }
}

/// A capability for an agent: use these env keys, until then. Local, enforced by `tint run`.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Grant {
    pub id: String,
    pub agent: String,
    pub keys: Vec<String>,
    pub created: u64,
    pub expires: u64,
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct AuditEntry {
    pub time: u64,
    pub who: String,
    pub cmd: String,
    pub keys: Vec<String>,
    pub outcome: String,
}

impl AuditEntry {
    /// Append-only, collision-free row key: time-ordered, then content hash.
    pub fn row_key(&self) -> String {
        let h = crypto::sha384(&[&postcard::to_stdvec(self).unwrap()]);
        format!("{:012}-{}", self.time, &hex::encode(h.0)[..12])
    }
}

pub struct Repo {
    pub root: PathBuf,
    pub device: Device,
    pub store: Store,
    pub vault: VaultMeta,
    conn: Connection,
    vault_key: Zeroizing<Key32>,
    /// Replaying a chain verifies every ML-DSA signature, and unwrapping epoch keys runs
    /// ML-KEM + ECDH: both are cached per group, keyed by chain length.
    group_cache: RefCell<BTreeMap<String, (usize, Option<GroupState>)>>,
    key_cache: RefCell<BTreeMap<String, (usize, BTreeMap<EpochId, Key32>)>>,
}

/// What happened to a proposed membership change.
#[derive(Debug)]
pub struct Change {
    pub proposal: OpId,
    /// Took effect (else it waits for more approvals: `have` of `need`).
    pub applied: bool,
    pub have: usize,
    pub need: usize,
    /// Live env keys a removed member could read: rotate these.
    pub exposed: Vec<String>,
    /// Key maintenance that followed (rekey / share), for display.
    pub keys: Option<String>,
}

#[derive(Debug)]
pub struct Leak {
    pub path: String,
    pub key: String,
    pub layer: String,
}

pub struct LayerReport {
    pub layer: String,
    pub files: Vec<String>,
    pub commit: Option<ObjectId>,
    pub label: String,
}

pub struct SnapshotReport {
    pub layers: Vec<LayerReport>,
    pub rotated: Vec<String>,
}

#[derive(Serialize, Deserialize, Default)]
pub struct Inventory {
    pub envs: Vec<(ObjectId, bool)>,
    pub ops: Vec<OpId>,
    pub refs: Vec<((String, DeviceId), u64)>,
}

#[derive(Serialize, Deserialize, Default)]
pub struct Bundle {
    pub envs: Vec<Envelope>,
    pub ops: Vec<SignedOp>,
    pub refs: Vec<SignedRef>,
}

#[derive(Default, Debug)]
pub struct AbsorbReport {
    pub envs: usize,
    pub readable: usize,
    pub ops: usize,
    pub refs: usize,
    pub rejected: usize,
    /// Groups where a peer has a *different* genesis under the same name.
    pub collisions: Vec<String>,
}

const SKIP_DIRS: &[&str] = &[".tint", ".git", ".jj", "target", "node_modules"];

impl Repo {
    // ---------- lifecycle ----------

    pub fn init(root: &Path, name: &str, factors: Option<Vec<Factor>>) -> Result<Repo> {
        let dir = root.join(".tint");
        if store::db_path(&dir).exists() {
            bail!("{} is already a tint repo", root.display());
        }
        if dir.join("store").exists() {
            bail!("{} has a tint 0.1 store (pre-CNSA crypto, not readable by this version): move .tint/ aside and re-init", root.display());
        }
        fs::create_dir_all(&dir)?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&dir, fs::Permissions::from_mode(0o700))?;
        }
        // Keys and the local store must never be snapshotted by git or jj.
        fs::write(dir.join(".gitignore"), "*\n")?;
        let factors = match factors {
            Some(f) => f,
            None => vault::default_factors()?,
        };
        let (meta, key) = vault::create(&dir, &factors)?;
        let mut conn = store::connect(&dir)?;
        store::write_vault_meta(&conn, &meta)?;
        let device = Device::generate(name)?;
        store::save_device(&conn, &key, device.secrets())?;
        if !root.join("tint.policy").exists() {
            fs::write(root.join("tint.policy"), DEFAULT_POLICY)?;
        }
        let mut st = Store::default();
        st.trusted.insert(device.id());
        st.save(&mut conn, &key)?;
        Ok(Repo::assemble(root, device, st, meta, conn, key))
    }

    fn assemble(root: &Path, device: Device, store: Store, vault: VaultMeta, conn: Connection, vault_key: Zeroizing<Key32>) -> Repo {
        Repo { root: root.to_path_buf(), device, store, vault, conn, vault_key, group_cache: Default::default(), key_cache: Default::default() }
    }

    pub fn open(root: &Path) -> Result<Repo> {
        let dir = root.join(".tint");
        if !store::db_path(&dir).exists() {
            if dir.join("store").exists() {
                bail!("{} has a tint 0.1 store (pre-CNSA crypto): move .tint/ aside and re-init", root.display());
            }
            bail!("no tint repo at {} (run `tint init`)", root.display());
        }
        let conn = store::connect(&dir)?;
        let meta = store::read_vault_meta(&conn)?;
        let key = vault::open(&dir, &meta)?;
        let device = Device::from_secrets(store::load_device(&conn, &key)?)?;
        let st = Store::load(&conn, &key)?;
        Ok(Repo::assemble(root, device, st, meta, conn, key))
    }

    /// Find the repo: `JJ_WORKSPACE_ROOT` (set by `jj util exec`), else walk up from cwd.
    pub fn discover() -> Result<Repo> {
        if let Ok(r) = std::env::var("TINT_ROOT").or_else(|_| std::env::var("JJ_WORKSPACE_ROOT")) {
            return Repo::open(Path::new(&r));
        }
        let mut dir = std::env::current_dir()?;
        loop {
            if store::db_path(&dir.join(".tint")).exists() {
                return Repo::open(&dir);
            }
            if !dir.pop() {
                bail!("not inside a tint repo (run `tint init <name>`)");
            }
        }
    }

    pub fn save(&mut self) -> Result<()> {
        self.store.save(&mut self.conn, &self.vault_key)
    }

    pub fn me(&self) -> DeviceId {
        self.device.id()
    }

    pub fn policy(&self) -> Result<Policy> {
        Policy::parse(&fs::read_to_string(self.root.join("tint.policy")).unwrap_or_else(|_| DEFAULT_POLICY.into()))
    }

    // ---------- groups ----------

    pub fn group(&self, name: &str) -> Option<GroupState> {
        let ops = self.store.ops.get(name)?;
        if let Some((n, st)) = self.group_cache.borrow().get(name)
            && *n == ops.len() {
                return st.clone();
            }
        let st = group::replay(ops).ok();
        self.group_cache.borrow_mut().insert(name.to_string(), (ops.len(), st.clone()));
        st
    }

    /// Epoch keys of `name` this device can unwrap (cached per op count).
    pub fn epoch_keys(&self, name: &str) -> BTreeMap<EpochId, Key32> {
        let Some(ops) = self.store.ops.get(name) else { return BTreeMap::new() };
        if let Some((n, k)) = self.key_cache.borrow().get(name)
            && *n == ops.len() {
                return k.clone();
            }
        let k = group::epoch_keys(ops, &self.device);
        self.key_cache.borrow_mut().insert(name.to_string(), (ops.len(), k.clone()));
        k
    }

    // ---------- trust ----------

    /// Devices whose word we take: self, cards verified in a pairing ceremony, and (to a
    /// fixpoint) members of every group that one of those devices has signed an op in.
    /// A group nobody we trust has ever signed for is somebody else's forgery.
    pub fn anchors(&self) -> BTreeSet<DeviceId> {
        let mut a: BTreeSet<DeviceId> = self.store.trusted.clone();
        a.insert(self.me());
        loop {
            let before = a.len();
            for st in self.trusted_groups_with(&a) {
                a.extend(st.members.keys().copied());
            }
            if a.len() == before {
                return a;
            }
        }
    }

    fn trusted_groups_with(&self, anchors: &BTreeSet<DeviceId>) -> Vec<GroupState> {
        self.store
            .ops
            .iter()
            .filter(|(_, ops)| ops.values().any(|o| anchors.contains(&o.author)))
            .filter_map(|(g, _)| self.group(g))
            .collect()
    }

    /// The card for a device, if it's one we have reason to believe in.
    pub fn card_of(&self, id: &DeviceId) -> Option<Card> {
        if *id == self.me() {
            return Some(self.device.card());
        }
        let anchors = self.anchors();
        for st in self.trusted_groups_with(&anchors) {
            if let Some(m) = st.members.get(id) {
                return Some(m.card.clone());
            }
            if let Some((c, _)) = st.removed.get(id) {
                return Some(c.clone());
            }
        }
        None
    }

    /// A current teammate: a member of some group we trust. Only teammates may sync with
    /// us. Verified-but-not-yet-approved joiners and removed members get nothing.
    pub fn is_teammate(&self, id: &DeviceId) -> bool {
        *id == self.me() || self.trusted_groups_with(&self.anchors()).iter().any(|g| g.members.contains_key(id))
    }

    pub fn device_for_endpoint(&self, endpoint: &[u8; 32]) -> Option<Card> {
        let anchors = self.anchors();
        if self.device.card().endpoint == *endpoint {
            return Some(self.device.card());
        }
        self.trusted_groups_with(&anchors)
            .into_iter()
            .flat_map(|st| st.members.into_values().map(|m| m.card))
            .find(|c| c.endpoint == *endpoint)
    }

    pub fn groups(&self) -> Vec<GroupState> {
        self.store.ops.keys().filter_map(|g| self.group(g)).collect()
    }

    /// Sign an op on top of every head we know and add it to the group's DAG.
    fn push_op(&mut self, name: &str, kind: OpKind) -> Result<OpId> {
        let mut parents = self.group(name).map(|st| st.heads).unwrap_or_default();
        parents.sort();
        let op = SignedOp::new(&self.device, Op { group: name.into(), parents, time: now(), kind });
        let id = op.hash();
        self.store.ops.entry(name.into()).or_default().insert(id, op);
        group::replay(&self.store.ops[name]).context("internal: produced an invalid op")?;
        Ok(id)
    }

    /// `quorum`: approvals needed for membership changes. Default 2 for `prod`, else 1.
    pub fn create_group(&mut self, name: &str, quorum: Option<u8>) -> Result<GroupPolicy> {
        if self.store.ops.contains_key(name) {
            bail!("group `{name}` already exists");
        }
        let policy = GroupPolicy::quorum(quorum.unwrap_or(if name == "prod" { 2 } else { 1 }));
        let key = crypto::random32();
        let epoch = Id(crypto::random_bytes());
        let card = self.device.card();
        let wrap = crypto::wrap_key(&card, &key, &group::wrap_context(name, &epoch))?;
        self.push_op(name, OpKind::Create { founder: card, policy, epoch, wrap })?;
        Ok(policy)
    }

    /// Propose a membership change (it applies at once if our approval is enough), then
    /// fix up keys. Fails early, with a reason, if we aren't eligible to propose it.
    fn propose(&mut self, name: &str, kind: OpKind) -> Result<Change> {
        let st = self.group(name).with_context(|| format!("no group `{name}`"))?;
        let (who, need) = st.eligible(&kind).with_context(|| format!("that change doesn't apply to `{name}` (already done, or nobody is eligible to approve it)"))?;
        if !who.contains(&self.me()) {
            let mine = st.members.get(&self.me()).map(|m| m.tier.to_string()).unwrap_or_else(|| "not a member".into());
            bail!("you ({mine}) can't propose that in `{name}`: it needs {need} approval(s) from {}", self.names(&st, &who));
        }
        let id = self.push_op(name, kind)?;
        self.settle(name, id)
    }

    /// Approve someone's pending proposal (by id prefix).
    pub fn approve(&mut self, name: &str, proposal: &str) -> Result<Change> {
        let st = self.group(name).with_context(|| format!("no group `{name}`"))?;
        let mut hits = st.pending.values().filter(|p| hex::encode(p.id).starts_with(proposal));
        let p = hits.next().with_context(|| format!("no pending proposal `{proposal}` in `{name}` (see `tint group ls`)"))?.clone();
        if hits.next().is_some() {
            bail!("`{proposal}` is ambiguous");
        }
        let (who, _) = st.eligible(&p.kind).context("that proposal no longer applies")?;
        if !who.contains(&self.me()) {
            bail!("you aren't eligible to approve this; eligible: {}", self.names(&st, &who));
        }
        if p.approvals.contains(&self.me()) {
            bail!("you already approved it");
        }
        self.push_op(name, OpKind::Approve { proposal: p.id })?;
        self.settle(name, p.id)
    }

    fn settle(&mut self, name: &str, proposal: OpId) -> Result<Change> {
        let st = self.group(name).context("group vanished")?;
        if let Some(p) = st.pending.get(&proposal) {
            let (have, need) = st.approvals(p);
            return Ok(Change { proposal, applied: false, have, need, exposed: vec![], keys: None });
        }
        let keys = self.heal(name)?;
        Ok(Change { proposal, applied: true, have: 0, need: 0, exposed: self.exposed_live(name).into_iter().map(|(k, _)| k).collect(), keys })
    }

    fn names(&self, st: &GroupState, ids: &BTreeSet<DeviceId>) -> String {
        ids.iter().map(|id| st.cards.get(id).map(|c| c.name.clone()).unwrap_or_else(|| crypto::short(id))).collect::<Vec<_>>().join(", ")
    }

    pub fn add_member(&mut self, name: &str, card: &Card, tier: Tier, expires: Option<u64>) -> Result<Change> {
        if !card.verify() {
            bail!("that card's signature doesn't verify; it was altered");
        }
        let ch = self.propose(name, OpKind::Add { member: card.clone(), tier, expires })?;
        self.store.pending.remove(&card.id);
        self.store.pending_done.insert(card.id);
        self.store.trusted.insert(card.id);
        Ok(ch)
    }

    /// Remove `member`. Once it applies, the next epoch is wrapped only to those who remain;
    /// `exposed` lists the env keys they could read that are still live.
    pub fn remove_member(&mut self, name: &str, member: &DeviceId, reason: &str) -> Result<Change> {
        self.propose(name, OpKind::Remove { member: *member, reason: reason.into() })
    }

    pub fn set_tier(&mut self, name: &str, member: &DeviceId, tier: Tier) -> Result<Change> {
        self.propose(name, OpKind::SetTier { member: *member, tier })
    }

    pub fn set_policy(&mut self, name: &str, policy: GroupPolicy) -> Result<Change> {
        self.propose(name, OpKind::SetPolicy { policy })
    }

    pub fn leave(&mut self, name: &str) -> Result<()> {
        let st = self.group(name).with_context(|| format!("no group `{name}`"))?;
        if !st.members.contains_key(&self.me()) {
            bail!("you're not in `{name}`");
        }
        if !st.members.iter().any(|(id, m)| *id != self.me() && m.tier <= Tier::Member) {
            bail!("you're the last non-agent member of `{name}`; add or promote someone first (agents can't run a group)");
        }
        self.push_op(name, OpKind::Leave)?;
        Ok(())
    }

    /// Key hygiene, derived from the fold: if anyone outside the group holds the current
    /// key, start a new epoch for the members; if a member lacks keys we hold, share them.
    /// Safe to run any time, by any member above agent; concurrent heals just add epochs.
    pub fn heal(&mut self, name: &str) -> Result<Option<String>> {
        let Some(st) = self.group(name) else { return Ok(None) };
        if !st.members.get(&self.me()).is_some_and(|m| m.tier <= Tier::Member) {
            return Ok(None);
        }
        let tainted = st.tainted();
        // The fold says we hold the current key but we can't open it: someone wrapped garbage
        // (a broken or malicious rekey/share). Starting a fresh epoch is the way out.
        let unopenable = st.held.get(&self.me()).is_some_and(|h| h.contains(&st.current())) && !self.epoch_keys(name).contains_key(&st.current());
        if !tainted.is_empty() || unopenable {
            let key = crypto::random32();
            let epoch = Id(crypto::random_bytes());
            let ctx = group::wrap_context(name, &epoch);
            let mut shares = vec![];
            for (id, m) in &st.members {
                // One member's unusable card must not block rotation for everyone else.
                if let Ok(w) = crypto::wrap_key(&m.card, &key, &ctx) {
                    shares.push((*id, w));
                }
            }
            self.push_op(name, OpKind::Rekey { epoch, shares })?;
            let after = self.group(name).context("group vanished")?;
            // Newcomers also need the history they were admitted to.
            self.share_missing(name, &after)?;
            let who = tainted.iter().map(|id| st.cards.get(id).map(|c| c.name.clone()).unwrap_or_else(|| crypto::short(id))).collect::<Vec<_>>().join(", ");
            let why = if tainted.is_empty() { "the previous key couldn't be opened".to_string() } else { format!("key no longer held by {who}") };
            return Ok(Some(format!("`{name}` → epoch {} ({why})", after.epoch_no())));
        }
        Ok(self.share_missing(name, &st)?.then(|| format!("`{name}`: shared epoch keys with new members")))
    }

    fn share_missing(&mut self, name: &str, st: &GroupState) -> Result<bool> {
        let keys = self.epoch_keys(name);
        let mut shares = vec![];
        for (id, m) in &st.members {
            let have = st.held.get(id).cloned().unwrap_or_default();
            for e in &st.epochs {
                if have.contains(e) || !st.held.get(&self.me()).is_some_and(|h| h.contains(e)) {
                    continue;
                }
                if let Some(Ok(w)) = keys.get(e).map(|k| crypto::wrap_key(&m.card, k, &group::wrap_context(name, e))) {
                    shares.push((*id, *e, w));
                }
            }
        }
        if shares.is_empty() {
            return Ok(false);
        }
        self.push_op(name, OpKind::Share { shares })?;
        Ok(true)
    }

    pub fn heal_all(&mut self) -> Result<Vec<String>> {
        let names: Vec<String> = self.store.ops.keys().cloned().collect();
        let mut out = vec![];
        for n in names {
            out.extend(self.heal(&n)?);
        }
        Ok(out)
    }

    /// Lease enforcement by rotation: the next admin who writes proposes removing expired
    /// members. That needs the group's normal removal quorum: the fold has no trusted clock, so
    /// a "lease passed" shortcut would let any one admin skip the quorum by lying about time.
    fn rotate_expired(&mut self) -> Result<Vec<String>> {
        let mut out = vec![];
        let t = now();
        for st in self.groups() {
            if !st.is_admin(&self.me()) {
                continue;
            }
            for (id, m) in &st.members {
                let proposed = st.pending.values().any(|p| matches!(&p.kind, OpKind::Remove { member, .. } if member == id) && p.approvals.contains(&self.me()));
                if m.expires.is_some_and(|e| e <= t) && !proposed {
                    let ch = self.remove_member(&st.name, id, "lease expired")?;
                    if ch.applied {
                        let n = self.group(&st.name).map_or(0, |s| s.epoch_no());
                        out.push(format!("{} removed from `{}` (lease expired) → epoch {n}", m.card.label(), st.name));
                    }
                }
            }
        }
        out.extend(self.heal_all()?);
        Ok(out)
    }

    // ---------- sealing ----------

    fn key_for(&self, k: &KeyRef) -> Option<Key32> {
        match k {
            KeyRef::SelfKey(id) if *id == self.me() => Some(self.device.self_key()),
            KeyRef::SelfKey(_) => None,
            KeyRef::Group { name, epoch } => self.epoch_keys(name).get(epoch).copied(),
        }
    }

    fn combined_key(&self, keys: &[KeyRef]) -> Option<Key32> {
        let ks: Option<Vec<_>> = keys.iter().map(|k| self.key_for(k)).collect();
        Some(combine_keys(&ks?))
    }

    /// The seal for new content in `layer`: drafts to self, secret layers to the group's current epoch.
    fn seal_for_layer(&self, layer: &str) -> Result<Vec<KeyRef>> {
        if layer == CODE {
            return Ok(vec![KeyRef::SelfKey(self.me())]);
        }
        let st = self.group(layer).with_context(|| format!("tint.policy routes files to layer `{layer}`, but no group `{layer}` exists here (create it, or sync with a teammate who has it)"))?;
        if !st.members.contains_key(&self.me()) {
            bail!("you're not a member of `{layer}`, so you can't write its files (ask an admin to add you)");
        }
        if !st.tainted().is_empty() {
            bail!("`{layer}`'s current key is held by someone who left, and you can't rekey it (agents can't): ask a member to run `tint snapshot` first");
        }
        Ok(vec![KeyRef::Group { name: layer.into(), epoch: st.current() }])
    }

    fn seal(&self, obj: &Object, keys: &[KeyRef]) -> Result<Envelope> {
        let id = obj.id();
        if keys.is_empty() {
            return Ok(Envelope::new(&self.device, id, Seal::Public, obj.encode()));
        }
        let key = Zeroizing::new(self.combined_key(keys).context("missing key to seal object")?);
        let body = crypto::aead_seal(&key, &seal_aad(&id, keys), &obj.encode());
        Ok(Envelope::new(&self.device, id, Seal::Sealed { keys: keys.to_vec() }, body))
    }

    pub fn open_envelope(&self, env: &Envelope) -> Option<Object> {
        let bytes = match &env.seal {
            Seal::Public => env.body.clone(),
            Seal::Sealed { keys } => {
                let key = Zeroizing::new(self.combined_key(keys)?);
                crypto::aead_open(&key, &seal_aad(&env.id, keys), &env.body).ok()?.to_vec()
            }
        };
        let obj = Object::decode(&bytes).ok()?;
        (obj.id() == env.id).then_some(obj) // integrity: id must be the plaintext hash
    }

    pub fn get(&self, id: &ObjectId) -> Option<Object> {
        self.open_envelope(self.store.envelopes.get(id)?)
    }

    fn put(&mut self, obj: &Object, keys: &[KeyRef]) -> Result<ObjectId> {
        let env = self.seal(obj, keys)?;
        let id = env.id;
        // A public copy supersedes a sealed one; never downgrade public -> sealed.
        if !self.store.envelopes.get(&id).is_some_and(|e| e.is_public()) {
            self.store.envelopes.insert(id, env);
        }
        Ok(id)
    }

    pub fn commit(&self, id: &ObjectId) -> Option<Commit> {
        match self.get(id)? {
            Object::Commit(c) => Some(c),
            _ => None,
        }
    }

    pub fn tree_files(&self, commit: &ObjectId) -> Option<BTreeMap<String, Vec<u8>>> {
        let c = self.commit(commit)?;
        let Object::Tree { entries, .. } = self.get(&c.tree)? else { return None };
        entries
            .iter()
            .map(|(p, id)| match self.get(id)? {
                Object::Blob { data, .. } => Some((p.clone(), data)),
                _ => None,
            })
            .collect()
    }

    // ---------- refs ----------

    fn set_ref(&mut self, name: &str, head: ObjectId) {
        let me = self.me();
        let seq = self.store.refs.get(&(name.into(), me)).map_or(0, |r| r.seq + 1);
        let time = now_ms();
        let sig = self.device.sign(&SignedRef::msg(name, &me, &head, seq, time));
        self.store.refs.insert((name.into(), me), SignedRef { name: name.into(), author: me, head, seq, time, sig });
    }

    /// Who may move a ref: a layer's ref only a current member of that layer's group;
    /// `review/<g>` only a member of `<g>`; `code` and drafts only a current teammate.
    /// Removed members keep their old refs in history but can't move any head.
    pub fn may_move_ref(&self, r: &SignedRef) -> bool {
        if r.author == self.me() {
            return true;
        }
        let member_of = |g: &str| self.group(g).is_some_and(|st| st.members.contains_key(&r.author));
        match r.name.as_str() {
            "code" | "draft/code" => self.is_teammate(&r.author),
            n => match n.strip_prefix("review/") {
                Some(g) => member_of(g),
                None => member_of(n),
            },
        }
    }

    pub fn heads(&self, name: &str) -> Vec<&SignedRef> {
        // Filtered again on read: membership changes after a ref was stored.
        let mut v: Vec<_> = self.store.refs.values().filter(|r| r.name == name && self.may_move_ref(r)).collect();
        v.sort_by_key(|r| std::cmp::Reverse((r.time, r.seq)));
        v
    }

    /// Best head of `name` (any author) this device can read: one that isn't an ancestor
    /// of another candidate, newest first. (Divergent heads would be a jj-style conflict.)
    pub fn readable_head(&self, name: &str) -> Option<ObjectId> {
        self.pick_head(self.heads(name).into_iter().map(|r| r.head).collect())
    }

    fn pick_head(&self, cands: Vec<ObjectId>) -> Option<ObjectId> {
        let cands: Vec<_> = cands.into_iter().filter(|h| self.commit(h).is_some()).collect();
        cands.iter().find(|c| !cands.iter().any(|o| o != *c && self.is_ancestor(c, o))).or(cands.first()).copied()
    }

    pub fn is_ancestor(&self, a: &ObjectId, b: &ObjectId) -> bool {
        let mut todo = vec![*b];
        let mut seen = BTreeSet::new();
        while let Some(id) = todo.pop() {
            if !seen.insert(id) {
                continue;
            }
            if let Some(c) = self.commit(&id) {
                if c.parents.contains(a) {
                    return true;
                }
                todo.extend(c.parents);
            }
        }
        false
    }

    pub fn author_name(&self, id: &DeviceId) -> String {
        if *id == self.me() {
            return self.device.name.clone();
        }
        for st in self.groups() {
            if let Some(m) = st.members.get(id) {
                return m.card.name.clone();
            }
            if let Some((c, _)) = st.removed.get(id) {
                return c.name.clone();
            }
        }
        crypto::short(id)
    }

    // ---------- working copy ----------

    pub fn working_files(&self) -> Result<BTreeMap<String, Vec<u8>>> {
        let mut out = BTreeMap::new();
        walk(&self.root, &self.root, &mut out)?;
        Ok(out)
    }

    pub fn secret_layers(&self) -> Result<BTreeSet<String>> {
        let policy = self.policy()?;
        let mut layers: BTreeSet<String> = self.groups().into_iter().map(|g| g.name).collect();
        for (p, _) in self.working_files()? {
            let l = policy.layer_for(&p);
            if l != CODE {
                layers.insert(l.to_string());
            }
        }
        Ok(layers)
    }

    /// Every secret value this device knows: from the working copy and from readable layer heads.
    pub fn known_secrets(&self) -> Result<Vec<(String, String, String)>> {
        let policy = self.policy()?;
        let mut out = vec![];
        for (p, data) in self.working_files()? {
            let l = policy.layer_for(&p);
            if l != CODE {
                for (k, v) in parse_env(&String::from_utf8_lossy(&data)) {
                    out.push((k, v, l.to_string()));
                }
            }
        }
        for (k, (v, l)) in self.env(None)? {
            out.push((k, v, l));
        }
        out.retain(|(_, v, _)| v.len() >= 8);
        out.sort();
        out.dedup();
        Ok(out)
    }

    pub fn leak_check(&self, files: &BTreeMap<String, Vec<u8>>) -> Result<Vec<Leak>> {
        let secrets = self.known_secrets()?;
        let mut leaks = vec![];
        for (path, data) in files {
            for (k, v, l) in &secrets {
                if memfind(data, v.as_bytes()) {
                    leaks.push(Leak { path: path.clone(), key: k.clone(), layer: l.clone() });
                }
            }
        }
        Ok(leaks)
    }

    fn jj_change(&self) -> Option<String> {
        if !self.root.join(".jj").exists() {
            return None;
        }
        let out = std::process::Command::new("jj")
            .args(["log", "--ignore-working-copy", "-r", "@", "--no-graph", "-T", "change_id.short()"])
            .current_dir(&self.root)
            .output()
            .ok()?;
        out.status.success().then(|| String::from_utf8_lossy(&out.stdout).trim().to_string())
    }

    /// Snapshot the working copy. Each file is routed to its layer by `tint.policy`; each layer
    /// becomes its own commit sealed to that layer's readers. There is no staging area and no
    /// "add": like jj, everything is recorded, and confidentiality is decided by policy, not memory.
    pub fn snapshot(&mut self, message: &str) -> Result<SnapshotReport> {
        // Leases, rekeys after removals, keys for new members: all before anything is sealed.
        let rotated = self.rotate_expired()?;
        let policy = self.policy()?;
        let files = self.working_files()?;
        let mut by_layer: BTreeMap<String, BTreeMap<String, Vec<u8>>> = BTreeMap::new();
        for (p, d) in files {
            by_layer.entry(policy.layer_for(&p).to_string()).or_default().insert(p, d);
        }
        if let Some(code) = by_layer.get(CODE) {
            let leaks = self.leak_check(code)?;
            if !leaks.is_empty() {
                let lines: Vec<_> = leaks.iter().map(|l| format!("  {} contains the value of {} (layer `{}`)", l.path, l.key, l.layer)).collect();
                bail!("refusing to snapshot: secret values would land in the `code` layer\n{}\nreference them via the environment instead (`tint run -- …`)", lines.join("\n"));
            }
        }
        let jj_change = self.jj_change();
        let mut layers = vec![];
        for (layer, files) in by_layer {
            let keys = self.seal_for_layer(&layer)?;
            let ref_name = if layer == CODE { "draft/code".to_string() } else { layer.clone() };
            let parent = if layer == CODE {
                let mut cands: Vec<_> = self.store.refs.get(&(ref_name.clone(), self.me())).into_iter().chain(self.heads("code")).cloned().collect();
                cands.sort_by_key(|r| std::cmp::Reverse((r.time, r.seq)));
                self.pick_head(cands.into_iter().map(|r| r.head).collect())
            } else {
                self.readable_head(&layer)
            };
            let label = keys.iter().map(|k| k.to_string()).collect::<Vec<_>>().join("+");
            let names: Vec<String> = files.keys().cloned().collect();
            if parent.and_then(|p| self.tree_files(&p)).is_some_and(|old| old == files) {
                layers.push(LayerReport { layer, files: names, commit: None, label });
                continue;
            }
            let salt_key = crypto::derive(&self.combined_key(&keys).unwrap(), "tint salt v1");
            let mut entries = BTreeMap::new();
            for (p, data) in files {
                let blob = Object::Blob { salt: keyed_salt(&salt_key, &[b"blob", &data]), data };
                entries.insert(p, self.put(&blob, &keys)?);
            }
            let tree_bytes = postcard::to_stdvec(&entries)?;
            let tree = self.put(&Object::Tree { salt: keyed_salt(&salt_key, &[b"tree", &tree_bytes]), entries }, &keys)?;
            let time = now();
            let commit = Object::Commit(Commit {
                salt: keyed_salt(&salt_key, &[b"commit", &tree.0, &time.to_le_bytes(), message.as_bytes()]),
                layer: layer.clone(),
                parents: parent.into_iter().collect(),
                tree,
                author: self.me(),
                author_name: self.device.name.clone(),
                message: message.into(),
                time,
                jj_change: jj_change.clone(),
            });
            let cid = self.put(&commit, &keys)?;
            self.set_ref(&ref_name, cid);
            layers.push(LayerReport { layer, files: names, commit: Some(cid), label });
        }
        Ok(SnapshotReport { layers, rotated })
    }

    /// Declassify your draft code: flip its seal to public (or to a review group).
    /// Ids don't change: the same commit is now readable by more people.
    pub fn publish(&mut self, to: Option<&str>) -> Result<(ObjectId, usize, String)> {
        let head = self.store.refs.get(&("draft/code".into(), self.me())).map(|r| r.head).context("nothing to publish: no draft (run `tint snapshot`)")?;
        let files = self.tree_files(&head).context("can't read your own draft?")?;
        let leaks = self.leak_check(&files)?;
        if !leaks.is_empty() {
            bail!("refusing to publish: {} contains the value of {}", leaks[0].path, leaks[0].key);
        }
        let keys = match to {
            None => vec![],
            Some(g) => {
                let st = self.group(g).with_context(|| format!("no group `{g}`"))?;
                vec![KeyRef::Group { name: g.into(), epoch: st.current() }]
            }
        };
        let mut todo = vec![head];
        let mut flipped = 0;
        let mut seen = BTreeSet::new();
        while let Some(id) = todo.pop() {
            if !seen.insert(id) || self.store.envelopes.get(&id).is_some_and(|e| e.is_public()) {
                continue;
            }
            let Some(obj) = self.get(&id) else { continue };
            match &obj {
                Object::Commit(c) => {
                    todo.push(c.tree);
                    todo.extend(c.parents.iter().copied());
                }
                Object::Tree { entries, .. } => todo.extend(entries.values().copied()),
                Object::Blob { .. } => {}
            }
            let env = self.seal(&obj, &keys)?;
            self.store.envelopes.insert(id, env);
            flipped += 1;
        }
        let (name, label) = match to {
            None => ("code".to_string(), "public".to_string()),
            Some(g) => (format!("review/{g}"), format!("group:{g}")),
        };
        self.set_ref(&name, head);
        Ok((head, flipped, label))
    }

    /// Write the latest published code into the working copy. Secrets stay off disk unless asked.
    pub fn checkout(&mut self, with_secrets: bool) -> Result<Vec<String>> {
        let head = self.readable_head("code").context("nothing published yet (sync with a teammate, or `tint publish`)")?;
        let mut written = vec![];
        let mut files = self.tree_files(&head).unwrap();
        if with_secrets {
            for l in self.secret_layers()? {
                if let Some(h) = self.readable_head(&l) {
                    files.extend(self.tree_files(&h).unwrap_or_default());
                }
            }
        }
        for (p, d) in files {
            let path = self.root.join(&p);
            if let Some(dir) = path.parent() {
                fs::create_dir_all(dir)?;
            }
            fs::write(path, d)?;
            written.push(p);
        }
        Ok(written)
    }

    /// The environment you're allowed to see: KEY -> (value, layer), from readable layer heads.
    pub fn env(&self, layers: Option<&[String]>) -> Result<BTreeMap<String, (String, String)>> {
        let mut out = BTreeMap::new();
        let all = self.secret_layers()?;
        for l in all.iter().filter(|l| layers.is_none_or(|ls| ls.contains(l))) {
            let Some(h) = self.readable_head(l) else { continue };
            for (p, d) in self.tree_files(&h).unwrap_or_default() {
                if p.rsplit('/').next().unwrap_or(&p).contains(".env") {
                    for (k, v) in parse_env(&String::from_utf8_lossy(&d)) {
                        out.insert(k, (v, l.clone()));
                    }
                }
            }
        }
        Ok(out)
    }

    /// Values in `group`'s current head that a removed member may have seen: rotate these.
    pub fn exposed_live(&self, group: &str) -> Vec<(String, Vec<String>)> {
        let Some(st) = self.group(group) else { return vec![] };
        let mut seen: BTreeMap<Id, BTreeSet<String>> = BTreeMap::new();
        for (card, held) in st.removed.values() {
            for env in self.store.envelopes.values() {
                let Seal::Sealed { keys } = &env.seal else { continue };
                let hit = keys.iter().any(|k| matches!(k, KeyRef::Group { name, epoch } if name == group && held.contains(epoch)));
                if !hit {
                    continue;
                }
                if let Some(Object::Blob { data, .. }) = self.open_envelope(env) {
                    for (_, v) in parse_env(&String::from_utf8_lossy(&data)) {
                        seen.entry(crypto::sha384(&[v.as_bytes()])).or_default().insert(card.name.clone());
                    }
                }
            }
        }
        let live = self.env(Some(&[group.to_string()])).unwrap_or_default();
        live.into_iter()
            .filter_map(|(k, (v, _))| seen.get(&crypto::sha384(&[v.as_bytes()])).map(|who| (k, who.iter().cloned().collect())))
            .collect()
    }

    // ---------- sync ----------

    pub fn inventory(&self) -> Inventory {
        Inventory {
            envs: self.store.envelopes.values().map(|e| (e.id, e.is_public())).collect(),
            ops: self.store.ops.values().flat_map(|set| set.keys().copied()).collect(),
            refs: self.store.refs.iter().map(|(k, r)| (k.clone(), r.seq)).collect(),
        }
    }

    pub fn bundle_for(&self, theirs: &Inventory) -> Bundle {
        let envs: BTreeMap<_, _> = theirs.envs.iter().copied().collect();
        let ops: BTreeSet<OpId> = theirs.ops.iter().copied().collect();
        let refs: BTreeMap<_, _> = theirs.refs.iter().cloned().collect();
        Bundle {
            envs: self
                .store
                .envelopes
                .values()
                .filter(|e| match envs.get(&e.id) {
                    None => true,
                    Some(pub_there) => e.is_public() && !pub_there,
                })
                .cloned()
                .collect(),
            ops: self.store.ops.values().flat_map(|set| set.iter().filter(|(h, _)| !ops.contains(*h)).map(|(_, o)| o.clone())).collect(),
            refs: self.store.refs.iter().filter(|(k, r)| refs.get(*k).is_none_or(|s| r.seq > *s)).map(|(_, r)| r.clone()).collect(),
        }
    }

    /// May `env.author` have written this envelope? Signature valid, author known, and
    /// the author was a member of every group it's sealed to (or it's their own draft).
    fn may_write(&self, env: &Envelope) -> bool {
        let Some(card) = self.card_of(&env.author) else { return false };
        if !env.verify(&card) {
            return false;
        }
        match &env.seal {
            // Publishing is for current teammates; removed members and merely-verified devices can't.
            Seal::Public => env.author == self.me() || self.is_teammate(&env.author),
            Seal::Sealed { keys } => keys.iter().all(|k| match k {
                KeyRef::SelfKey(id) => *id == env.author,
                // You can only write under a key you held: members under any epoch they
                // hold, removed devices only under epochs they held before leaving.
                KeyRef::Group { name, epoch } => self.group(name).is_some_and(|st| {
                    (st.members.contains_key(&env.author) && st.held.get(&env.author).is_some_and(|h| h.contains(epoch)))
                        || st.removed.get(&env.author).is_some_and(|(_, held)| held.contains(epoch))
                }),
            }),
        }
    }

    /// Fold in what a peer sent. Order matters: membership first (it decides whose
    /// signatures count), then refs, then envelopes. Anything not provably written by
    /// someone allowed to write it is dropped and counted in `rejected`.
    pub fn absorb(&mut self, b: Bundle) -> AbsorbReport {
        let mut rep = AbsorbReport::default();
        let known_groups: BTreeSet<String> = self.store.ops.keys().cloned().collect();
        // Ops may arrive in any order (from a peer, or a git mailbox): admit what we can,
        // retry the rest as their parents land, until nothing more fits.
        // Parents before children, so each op is checked (and its ML-DSA signature verified) once.
        let mut todo = topo_order(b.ops);
        loop {
            let mut progress = false;
            let mut later = vec![];
            for op in todo {
                let h = op.hash();
                let set = self.store.ops.entry(op.op.group.clone()).or_default();
                if set.contains_key(&h) {
                    continue;
                }
                match group::admit(set, &op) {
                    Admit::Yes => {
                        set.insert(h, op);
                        rep.ops += 1;
                        progress = true;
                    }
                    Admit::Later => later.push(op),
                    Admit::No => rep.rejected += 1,
                    Admit::Collision => {
                        rep.rejected += 1;
                        rep.collisions.push(op.op.group.clone());
                    }
                }
            }
            todo = later;
            if !progress || todo.is_empty() {
                rep.rejected += todo.len();
                break;
            }
        }
        self.store.ops.retain(|_, v| !v.is_empty());
        // A brand-new group must be vouched for by someone we already trust.
        let anchors = self.anchors();
        let unvouched: Vec<String> = self
            .store
            .ops
            .iter()
            .filter(|(g, ops)| !known_groups.contains(*g) && !ops.values().any(|o| anchors.contains(&o.author)))
            .map(|(g, _)| g.clone())
            .collect();
        for g in unvouched {
            let n = self.store.ops.remove(&g).map_or(0, |v| v.len());
            rep.ops -= n;
            rep.rejected += n;
        }
        for r in b.refs {
            let key = (r.name.clone(), r.author);
            let ok = self.card_of(&r.author).is_some_and(|c| r.verify(&c)) && self.may_move_ref(&r);
            if !ok {
                rep.rejected += 1;
            } else if self.store.refs.get(&key).is_none_or(|x| r.seq > x.seq) {
                self.store.refs.insert(key, r);
                rep.refs += 1;
            }
        }
        for e in b.envs {
            let have_public = self.store.envelopes.get(&e.id).is_some_and(|x| x.is_public());
            if have_public || (self.store.envelopes.contains_key(&e.id) && !e.is_public()) {
                continue;
            }
            if !self.may_write(&e) {
                rep.rejected += 1;
                continue;
            }
            if self.open_envelope(&e).is_some() {
                rep.readable += 1;
            }
            self.store.envelopes.insert(e.id, e);
            rep.envs += 1;
        }
        rep
    }

    /// Record a join request from a live pairing ceremony (bounded, so strangers can't fill the disk).
    pub fn add_pending(&mut self, card: Card, code: String) {
        const MAX_PENDING: usize = 32;
        if self.is_teammate(&card.id) {
            return;
        }
        if self.store.pending.len() >= MAX_PENDING && !self.store.pending.contains_key(&card.id)
            && let Some(oldest) = self.store.pending.values().min_by_key(|p| p.time).map(|p| p.card.id) {
                self.store.pending.remove(&oldest);
            }
        self.store.pending.insert(card.id, Pending { card, code: Some(code), time: now() });
    }

    pub fn audit(&mut self, who: &str, cmd: &str, keys: Vec<String>, outcome: &str) {
        self.store.audit.push(AuditEntry { time: now(), who: who.into(), cmd: cmd.into(), keys, outcome: outcome.into() });
    }
}

/// Order ops so parents inside the batch come before their children (depth in the batch's DAG).
fn topo_order(ops: Vec<SignedOp>) -> Vec<SignedOp> {
    let by_id: BTreeMap<OpId, &SignedOp> = ops.iter().map(|o| (o.hash(), o)).collect();
    let mut depth: BTreeMap<OpId, usize> = BTreeMap::new();
    fn d(id: OpId, by_id: &BTreeMap<OpId, &SignedOp>, depth: &mut BTreeMap<OpId, usize>) -> usize {
        if let Some(x) = depth.get(&id) {
            return *x;
        }
        depth.insert(id, 0); // cycle guard
        let v = by_id[&id].op.parents.iter().filter(|p| by_id.contains_key(p)).map(|p| d(*p, by_id, depth) + 1).max().unwrap_or(0);
        depth.insert(id, v);
        v
    }
    let ids: Vec<OpId> = by_id.keys().copied().collect();
    for id in &ids {
        d(*id, &by_id, &mut depth);
    }
    let mut ops = ops;
    ops.sort_by_cached_key(|o| depth[&o.hash()]);
    ops
}

fn walk(root: &Path, dir: &Path, out: &mut BTreeMap<String, Vec<u8>>) -> Result<()> {
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        let ft = entry.file_type()?;
        if ft.is_dir() {
            if !SKIP_DIRS.contains(&name.as_str()) {
                walk(root, &path, out)?;
            }
        } else if ft.is_file() {
            let rel = path.strip_prefix(root).unwrap().to_string_lossy().replace('\\', "/");
            out.insert(rel, fs::read(&path)?);
        }
    }
    Ok(())
}

pub fn memfind(hay: &[u8], needle: &[u8]) -> bool {
    !needle.is_empty() && hay.windows(needle.len()).any(|w| w == needle)
}
