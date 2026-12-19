//! Groups: membership as a signed op **DAG** with a deterministic order.
//!
//! Every op names the heads its author had seen (`parents`), so two admins acting at the
//! same time produce a fork, not a conflict: both ops are kept, and every peer holding the
//! same set of ops folds them in the same order to the same state (an op-based CRDT).
//! What a plain CRDT lacks is *authorization*, so the fold checks, at each op's place in
//! the order, whether its author was allowed to do it:
//!
//! * **Order.** Topological (parents first). Among concurrent ops: higher clearance first,
//!   then seniority (who was admitted earlier), then op hash.
//! * **Tiers.** owner > admin > member > agent. Acting on a member needs clearance at or
//!   above theirs; agents never approve anything.
//! * **Quorum.** Each group has a policy (`add`, `remove`, `tier`, `policy`: approvals
//!   needed). A membership change is a *proposal*; other eligible admins `Approve` it, and
//!   it takes effect where approvals reach the threshold. The threshold is capped at the
//!   number of eligible approvers, so a tier that shrinks doesn't deadlock.
//! * **Trickle-down.** Eligibility is counted from the highest tier still populated: if
//!   every owner leaves, the admins hold owner powers (by quorum); if every admin leaves,
//!   members do. Agents never do.
//! * **Remove wins.** When a removal takes effect, every op the removed device made that
//!   the remover hadn't seen (ordered before the removal, not its ancestor) is void.
//!   Mutual removals between peers of one tier therefore resolve by order: the senior
//!   admin's removal lands, the other's is void.
//!
//! Keys are separate from membership. An epoch is a random 32-byte AES-256 key identified
//! by a random id; `Rekey` starts one wrapped (ML-KEM-1024 + P-384) to every member, and
//! `Share` hands existing epoch keys to members who lack them. The fold tracks who holds
//! which epoch, which turns key hygiene into two derived obligations any member can fix:
//! **tainted** (someone outside the group holds the current key: rekey) and **missing**
//! (a member lacks it: share). Concurrent rekeys just yield two epochs; the later one in
//! the order is current, and both stay readable to whoever holds them.

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;

use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};

use crate::crypto::{self, Card, Device, DeviceId, Id, Key32, Wrap};

pub type OpId = Id;
pub type EpochId = Id;

#[derive(Serialize, Deserialize, Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Tier {
    Owner,
    Admin,
    Member,
    Agent,
}

impl Tier {
    pub fn parse(s: &str) -> Result<Tier> {
        Ok(match s {
            "owner" => Tier::Owner,
            "admin" => Tier::Admin,
            "member" => Tier::Member,
            "agent" => Tier::Agent,
            _ => bail!("unknown tier `{s}` (owner, admin, member, agent)"),
        })
    }
}

impl fmt::Display for Tier {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Tier::Owner => "owner",
            Tier::Admin => "admin",
            Tier::Member => "member",
            Tier::Agent => "agent",
        })
    }
}

/// Approvals needed per kind of change (capped at the number of eligible approvers).
#[derive(Serialize, Deserialize, Clone, Copy, Debug, PartialEq, Eq)]
pub struct Policy {
    pub add: u8,
    pub remove: u8,
    pub tier: u8,
    pub policy: u8,
}

impl Policy {
    pub fn quorum(n: u8) -> Policy {
        let n = n.max(1);
        Policy { add: n, remove: n, tier: n, policy: n }
    }
}

impl fmt::Display for Policy {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.add == self.remove && self.remove == self.tier && self.tier == self.policy {
            write!(f, "quorum {}", self.add)
        } else {
            write!(f, "add {} · remove {} · tier {} · policy {}", self.add, self.remove, self.tier, self.policy)
        }
    }
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Op {
    pub group: String,
    /// The heads the author had seen (sorted). Empty only for `Create`.
    pub parents: Vec<OpId>,
    pub time: u64,
    pub kind: OpKind,
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub enum OpKind {
    Create { founder: Card, policy: Policy, epoch: EpochId, wrap: Wrap },
    // Proposals: take effect once approvals reach the policy's threshold.
    Add { member: Card, tier: Tier, expires: Option<u64> },
    Remove { member: DeviceId, reason: String },
    SetTier { member: DeviceId, tier: Tier },
    SetPolicy { policy: Policy },
    Approve { proposal: OpId },
    /// Leave the group yourself (always allowed, takes effect at once).
    Leave,
    // Keys.
    Rekey { epoch: EpochId, shares: Vec<(DeviceId, Wrap)> },
    Share { shares: Vec<(DeviceId, EpochId, Wrap)> },
}

impl OpKind {
    pub fn describe(&self, st: &GroupState) -> String {
        let name = |id: &DeviceId| st.cards.get(id).map(|c| c.name.clone()).unwrap_or_else(|| crypto::short(id));
        match self {
            OpKind::Create { founder, policy, .. } => format!("create by {} ({policy})", founder.name),
            OpKind::Add { member, tier, expires } => format!("add {} as {tier}{}", member.label(), if expires.is_some() { " (leased)" } else { "" }),
            OpKind::Remove { member, reason } => format!("remove {} ({reason})", name(member)),
            OpKind::SetTier { member, tier } => format!("make {} {tier}", name(member)),
            OpKind::SetPolicy { policy } => format!("set policy: {policy}"),
            OpKind::Approve { proposal } => format!("approve {}", crypto::short(proposal)),
            OpKind::Leave => "leave".into(),
            OpKind::Rekey { epoch, .. } => format!("rekey → epoch {}", st.epoch_label(epoch)),
            OpKind::Share { shares } => format!("share {} epoch key(s)", shares.len()),
        }
    }
}

#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct SignedOp {
    pub op: Op,
    pub author: DeviceId,
    pub sig: Vec<u8>,
}

impl SignedOp {
    pub fn new(dev: &Device, op: Op) -> Self {
        let sig = dev.sign(&Self::signed_bytes(&op));
        SignedOp { op, author: dev.id(), sig }
    }
    pub fn hash(&self) -> OpId {
        crypto::sha384(&[b"tint/op/v2", &postcard::to_stdvec(self).unwrap()])
    }
    pub fn signed_bytes(op: &Op) -> Vec<u8> {
        postcard::to_stdvec(&("tint op v2", op)).unwrap()
    }
}

pub type Ops = BTreeMap<OpId, SignedOp>;

#[derive(Clone, Debug)]
pub struct Member {
    pub card: Card,
    pub tier: Tier,
    pub expires: Option<u64>,
    /// Position in the fold where they were admitted (seniority).
    pub since: usize,
}

impl Member {
    pub fn is_admin(&self) -> bool {
        self.tier <= Tier::Admin
    }
}

#[derive(Clone, Debug)]
pub struct Proposal {
    pub id: OpId,
    pub author: DeviceId,
    pub kind: OpKind,
    pub time: u64,
    pub approvals: BTreeSet<DeviceId>,
}

#[derive(Clone, Debug, Default)]
pub struct GroupState {
    pub name: String,
    pub genesis: OpId,
    pub policy: Option<Policy>,
    pub members: BTreeMap<DeviceId, Member>,
    /// Removed device -> (card, epochs they held when removed).
    pub removed: BTreeMap<DeviceId, (Card, BTreeSet<EpochId>)>,
    /// Epochs in the order they were started; the last one is current.
    pub epochs: Vec<EpochId>,
    /// Who holds which epoch key (members or not: a key handed out can't be taken back).
    pub held: BTreeMap<DeviceId, BTreeSet<EpochId>>,
    pub pending: BTreeMap<OpId, Proposal>,
    pub heads: Vec<OpId>,
    /// Every op in fold order, with whether it took effect.
    pub log: Vec<(OpId, bool)>,
    pub voided: BTreeSet<OpId>,
    /// Devices that left while holding the current epoch, since the last rekey. They taint the
    /// epoch even if re-added, so a remove-then-re-add can't skip the rotation.
    pub stale: BTreeSet<DeviceId>,
    /// Every card that has appeared in this group's history.
    pub cards: BTreeMap<DeviceId, Card>,
}

pub fn wrap_context(group: &str, epoch: &EpochId) -> Vec<u8> {
    format!("tint/group/{group}/epoch/{}", hex::encode(epoch)).into_bytes()
}

impl GroupState {
    pub fn current(&self) -> EpochId {
        *self.epochs.last().unwrap_or(&Id::ZERO)
    }

    /// 1-based position of an epoch, for humans.
    pub fn epoch_label(&self, e: &EpochId) -> String {
        match self.epochs.iter().position(|x| x == e) {
            Some(i) => (i + 1).to_string(),
            None => crypto::short(e),
        }
    }

    pub fn epoch_no(&self) -> usize {
        self.epochs.len()
    }

    pub fn is_admin(&self, id: &DeviceId) -> bool {
        self.members.get(id).is_some_and(|m| m.is_admin())
    }

    /// Someone outside the group holds the current key: the next writer must rekey.
    pub fn tainted(&self) -> Vec<DeviceId> {
        let cur = self.current();
        let mut out: BTreeSet<DeviceId> =
            self.held.iter().filter(|(id, es)| es.contains(&cur) && !self.members.contains_key(id)).map(|(id, _)| *id).collect();
        out.extend(self.stale.iter().copied());
        out.into_iter().collect()
    }

    /// Members who lack the current key: any holder should share it.
    pub fn missing(&self) -> Vec<DeviceId> {
        let cur = self.current();
        self.members.keys().filter(|id| !self.held.get(id).is_some_and(|es| es.contains(&cur))).copied().collect()
    }

    fn holds(&self, id: &DeviceId, e: &EpochId) -> bool {
        self.held.get(id).is_some_and(|es| es.contains(e))
    }

    /// The highest clearance still present among non-agents (trickle-down starts here).
    fn top(&self) -> Tier {
        self.members.values().map(|m| m.tier).filter(|t| *t <= Tier::Member).min().unwrap_or(Tier::Agent)
    }

    /// What a proposal needs: the clearance an approver must have, the policy's approvals,
    /// and the member it acts on (who can't approve their own removal or promotion).
    /// `None`: the proposal no longer makes sense (e.g. its subject already left).
    fn rule(&self, kind: &OpKind) -> Option<(Tier, u8, Option<DeviceId>)> {
        let p = self.policy?;
        Some(match kind {
            OpKind::Add { member, tier, expires } => {
                // Owners can't be leased: nobody above them could end it.
                if self.members.contains_key(&member.id) || (*tier == Tier::Owner && expires.is_some()) {
                    return None;
                }
                ((*tier).min(Tier::Admin), p.add, None)
            }
            OpKind::Remove { member, .. } => {
                let m = self.members.get(member)?;
                // No shortcut for expired leases: op times are author-claimed, so "the lease has
                // passed" would let one admin skip the quorum whenever they liked.
                (m.tier.min(Tier::Admin), p.remove, Some(*member))
            }
            OpKind::SetTier { member, tier } => {
                let m = self.members.get(member)?;
                (m.tier.min(*tier).min(Tier::Admin), p.tier, Some(*member))
            }
            OpKind::SetPolicy { .. } => (Tier::Owner, p.policy, None),
            _ => return None,
        })
    }

    /// Who may approve `kind` right now, and how many approvals it takes.
    pub fn eligible(&self, kind: &OpKind) -> Option<(BTreeSet<DeviceId>, usize)> {
        let (need_tier, k, subject) = self.rule(kind)?;
        let ceiling = need_tier.max(self.top()).min(Tier::Member);
        let who: BTreeSet<DeviceId> =
            self.members.iter().filter(|(id, m)| m.tier <= ceiling && Some(**id) != subject).map(|(id, _)| *id).collect();
        if who.is_empty() {
            return None;
        }
        let need = (k as usize).min(who.len()).max(1);
        Some((who, need))
    }

    pub fn approvals(&self, p: &Proposal) -> (usize, usize) {
        match self.eligible(&p.kind) {
            Some((who, need)) => (p.approvals.intersection(&who).count(), need),
            None => (0, 0),
        }
    }
}

/// All cards admitted in a group's history (the keys its ops may be signed with).
pub fn cards(ops: &Ops) -> BTreeMap<DeviceId, Card> {
    let mut out = BTreeMap::new();
    for s in ops.values() {
        match &s.op.kind {
            OpKind::Create { founder, .. } => {
                out.insert(founder.id, founder.clone());
            }
            OpKind::Add { member, .. } => {
                out.insert(member.id, member.clone());
            }
            _ => {}
        }
    }
    out
}

/// Should this op be stored? Signed by a card already in the group's history (or a
/// well-formed genesis for a group we don't have), with every parent already present.
pub enum Admit {
    Yes,
    /// Parents not here yet: retry after more ops arrive.
    Later,
    No,
    /// A genesis for a name we already have under a different genesis.
    Collision,
}

pub fn admit(ops: &Ops, s: &SignedOp) -> Admit {
    if let OpKind::Create { founder, .. } = &s.op.kind {
        if !ops.is_empty() {
            return Admit::Collision;
        }
        if !s.op.parents.is_empty() || founder.id != s.author || !founder.verify() || !founder.check(&SignedOp::signed_bytes(&s.op), &s.sig) {
            return Admit::No;
        }
        return Admit::Yes;
    }
    if ops.is_empty() || s.op.parents.is_empty() {
        return Admit::Later;
    }
    if !s.op.parents.iter().all(|p| ops.contains_key(p)) {
        return Admit::Later;
    }
    let cards = cards(ops);
    match cards.get(&s.author) {
        Some(c) if c.check(&SignedOp::signed_bytes(&s.op), &s.sig) => {
            if let OpKind::Add { member, .. } = &s.op.kind
                && !member.verify() {
                    return Admit::No;
                }
            Admit::Yes
        }
        Some(_) => Admit::No,
        None => Admit::No,
    }
}

/// Fold a group's op set into its state. Errors only for a malformed DAG (no genesis,
/// two genesis ops, missing parents, cycles); ops that aren't authorized just don't
/// take effect, and stay in the set so every peer folds the same thing.
pub fn replay(ops: &Ops) -> Result<GroupState> {
    let creates: Vec<&OpId> = ops.iter().filter(|(_, s)| matches!(s.op.kind, OpKind::Create { .. })).map(|(id, _)| id).collect();
    match creates.len() {
        0 => bail!("group has no genesis op"),
        1 => {}
        _ => bail!("group has two genesis ops"),
    }
    for (id, s) in ops {
        if s.op.parents.iter().any(|p| !ops.contains_key(p)) {
            bail!("op {} references a missing parent", crypto::short(id));
        }
    }
    let mut void = BTreeSet::new();
    loop {
        let (mut st, removals, pos) = fold(ops, &void)?;
        let mut grew = false;
        for (x, r) in removals {
            let anc = ancestors(ops, &r);
            for (id, s) in ops {
                if s.author == x && pos[id] < pos[&r] && !anc.contains(id) && void.insert(*id) {
                    grew = true;
                }
            }
        }
        if !grew {
            st.voided = void;
            return Ok(st);
        }
    }
}

fn ancestors(ops: &Ops, of: &OpId) -> BTreeSet<OpId> {
    let mut seen = BTreeSet::new();
    let mut todo: Vec<OpId> = ops[of].op.parents.clone();
    while let Some(id) = todo.pop() {
        if seen.insert(id) {
            todo.extend(ops[&id].op.parents.iter().copied());
        }
    }
    seen
}

type Removals = Vec<(DeviceId, OpId)>;

fn fold(ops: &Ops, void: &BTreeSet<OpId>) -> Result<(GroupState, Removals, BTreeMap<OpId, usize>)> {
    let mut children: BTreeMap<OpId, Vec<OpId>> = BTreeMap::new();
    let mut indeg: BTreeMap<OpId, usize> = BTreeMap::new();
    for (id, s) in ops {
        let mut ps = s.op.parents.clone();
        ps.sort();
        ps.dedup();
        indeg.insert(*id, ps.len());
        for p in ps {
            children.entry(p).or_default().push(*id);
        }
    }
    let mut ready: BTreeSet<OpId> = indeg.iter().filter(|(_, n)| **n == 0).map(|(id, _)| *id).collect();
    let mut st = GroupState { cards: cards(ops), ..Default::default() };
    let mut removals = vec![];
    let mut pos = BTreeMap::new();
    while !ready.is_empty() {
        // Concurrent ops: higher clearance, then seniority, then hash.
        let id = *ready
            .iter()
            .min_by_key(|id| {
                let a = &ops[*id].author;
                match st.members.get(a) {
                    Some(m) => (m.tier as u8, m.since, **id),
                    None => (u8::MAX, usize::MAX, **id),
                }
            })
            .unwrap();
        ready.remove(&id);
        pos.insert(id, pos.len());
        for c in children.get(&id).into_iter().flatten() {
            let n = indeg.get_mut(c).unwrap();
            *n -= 1;
            if *n == 0 {
                ready.insert(*c);
            }
        }
        let took = !void.contains(&id) && apply(&mut st, &ops[&id], id, pos.len(), &mut removals);
        st.log.push((id, took));
    }
    if pos.len() != ops.len() {
        bail!("group ops contain a cycle");
    }
    st.heads = ops.keys().filter(|id| !children.contains_key(*id)).copied().collect();
    Ok((st, removals, pos))
}

fn apply(st: &mut GroupState, s: &SignedOp, id: OpId, step: usize, removals: &mut Removals) -> bool {
    let op = &s.op;
    if let OpKind::Create { founder, policy, epoch, .. } = &op.kind {
        if founder.id != s.author || !founder.verify() || !founder.check(&SignedOp::signed_bytes(op), &s.sig) {
            return false;
        }
        st.name = op.group.clone();
        st.genesis = id;
        st.policy = Some(*policy);
        st.members.insert(founder.id, Member { card: founder.clone(), tier: Tier::Owner, expires: None, since: step });
        st.epochs.push(*epoch);
        st.held.entry(founder.id).or_default().insert(*epoch);
        return true;
    }
    // Everything else: the author must be a member here, and the signature must be theirs.
    let Some(author) = st.members.get(&s.author).cloned() else { return false };
    if !author.card.check(&SignedOp::signed_bytes(op), &s.sig) {
        return false;
    }
    match &op.kind {
        OpKind::Create { .. } => unreachable!(),
        OpKind::Add { .. } | OpKind::Remove { .. } | OpKind::SetTier { .. } | OpKind::SetPolicy { .. } => {
            let Some((who, _)) = st.eligible(&op.kind) else { return false };
            if !who.contains(&s.author) {
                return false;
            }
            st.pending.insert(id, Proposal { id, author: s.author, kind: op.kind.clone(), time: op.time, approvals: BTreeSet::from([s.author]) });
            finalize(st, id, id, step, removals);
            true
        }
        OpKind::Approve { proposal } => {
            let Some(p) = st.pending.get(proposal) else { return false };
            let Some((who, _)) = st.eligible(&p.kind) else { return false };
            if !who.contains(&s.author) {
                return false;
            }
            st.pending.get_mut(proposal).unwrap().approvals.insert(s.author);
            finalize(st, *proposal, id, step, removals);
            true
        }
        OpKind::Leave => {
            if !leaves_a_steward(st, &s.author) {
                return false;
            }
            remove(st, &s.author);
            true
        }
        OpKind::Rekey { epoch, shares } => {
            if author.tier > Tier::Member || st.epochs.contains(epoch) {
                return false;
            }
            st.epochs.push(*epoch);
            st.stale.clear();
            st.held.entry(s.author).or_default().insert(*epoch);
            for (to, _) in shares {
                st.held.entry(*to).or_default().insert(*epoch);
            }
            true
        }
        OpKind::Share { shares } => {
            if author.tier > Tier::Member {
                return false;
            }
            for (to, e, _) in shares {
                if st.epochs.contains(e) && st.holds(&s.author, e) {
                    st.held.entry(*to).or_default().insert(*e);
                }
            }
            true
        }
    }
}

/// A group must keep at least one non-agent member: agents can't approve, rekey or share,
/// so a group of only agents could never change again.
fn leaves_a_steward(st: &GroupState, who: &DeviceId) -> bool {
    st.members.iter().any(|(id, m)| id != who && m.tier <= Tier::Member)
}

fn remove(st: &mut GroupState, who: &DeviceId) {
    if let Some(m) = st.members.remove(who) {
        let held = st.held.get(who).cloned().unwrap_or_default();
        if held.contains(&st.current()) {
            st.stale.insert(*who);
        }
        st.removed.insert(*who, (m.card, held));
    }
}

/// Apply a proposal if its approvals (counted against who is eligible *now*) suffice.
/// `deciding` is the op being folded (the proposal itself, or the approval that completes it).
fn finalize(st: &mut GroupState, pid: OpId, deciding: OpId, step: usize, removals: &mut Removals) {
    let p = st.pending[&pid].clone();
    let Some((who, need)) = st.eligible(&p.kind) else {
        st.pending.remove(&pid);
        return;
    };
    if p.approvals.intersection(&who).count() < need {
        return;
    }
    st.pending.remove(&pid);
    match p.kind {
        OpKind::Add { member, tier, expires } => {
            st.removed.remove(&member.id);
            st.members.insert(member.id, Member { card: member, tier, expires, since: step });
        }
        OpKind::Remove { member, .. } => {
            if leaves_a_steward(st, &member) {
                remove(st, &member);
                // The op that made the removal effective: the removed device's ops it hadn't seen are void.
                removals.push((member, deciding));
            }
        }
        OpKind::SetTier { member, tier } => {
            if let Some(m) = st.members.get_mut(&member) {
                m.tier = tier;
            }
        }
        OpKind::SetPolicy { policy } => st.policy = Some(policy),
        _ => {}
    }
}

/// Every epoch key of this group that `dev` can unwrap, by epoch id.
pub fn epoch_keys(ops: &Ops, dev: &Device) -> BTreeMap<EpochId, Key32> {
    let me = dev.id();
    let mut keys = BTreeMap::new();
    for s in ops.values() {
        let g = &s.op.group;
        let mut try_wrap = |e: &EpochId, w: &Wrap| {
            if !keys.contains_key(e)
                && let Ok(k) = crypto::unwrap_key(dev, w, &wrap_context(g, e)) {
                    keys.insert(*e, k);
                }
        };
        match &s.op.kind {
            OpKind::Create { founder, epoch, wrap, .. } if founder.id == me => try_wrap(epoch, wrap),
            OpKind::Rekey { epoch, shares } => {
                for (_, w) in shares.iter().filter(|(to, _)| *to == me) {
                    try_wrap(epoch, w);
                }
            }
            OpKind::Share { shares } => {
                for (_, e, w) in shares.iter().filter(|(to, _, _)| *to == me) {
                    try_wrap(e, w);
                }
            }
            _ => {}
        }
    }
    keys
}
