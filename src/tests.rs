//! Security properties the prototypes rely on.

use crate::crypto;
use crate::group::{self, Op, OpKind, Policy, SignedOp, Tier};
use crate::model::{Commit, Envelope, KeyRef, Object, Seal, seal_aad};
use crate::repo::{Bundle, Repo, SignedRef};
use crate::vault::Factor;

fn tmp(name: &str) -> std::path::PathBuf {
    let d = std::env::temp_dir().join(format!("tint-test-{}-{name}-{}", std::process::id(), crypto::short(crypto::random32())));
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn init(name: &str) -> Repo {
    Repo::init(&tmp(name), name, Some(vec![Factor::File])).unwrap()
}

fn transfer(from: &Repo, to: &mut Repo) -> crate::repo::AbsorbReport {
    let b = from.bundle_for(&to.inventory());
    to.absorb(b)
}

/// Both sides completed the pairing ceremony.
fn pair(a: &mut Repo, b: &mut Repo) {
    a.store.trusted.insert(b.me());
    b.store.trusted.insert(a.me());
}

fn setup() -> (Repo, Repo) {
    let mut a = init("alice");
    let b = init("bob");
    std::fs::write(a.root.join(".env"), "TOKEN=super-secret-value-1\n").unwrap();
    std::fs::write(a.root.join("main.rs"), "fn main() {}\n").unwrap();
    a.create_group("dev", None).unwrap();
    a.snapshot("one").unwrap();
    (a, b)
}

#[test]
fn stranger_bundle_is_rejected_wholesale() {
    let (a, mut b) = setup();
    let rep = transfer(&a, &mut b);
    assert!(rep.rejected > 0);
    assert!(b.store.envelopes.is_empty() && b.store.ops.is_empty(), "nothing from an unverified device is stored");
}

#[test]
fn verified_outsider_holds_ciphertext_but_cannot_read() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    transfer(&a, &mut b);
    assert!(!b.store.envelopes.is_empty());
    assert!(b.readable_head("dev").is_none());
    assert!(b.env(None).unwrap().is_empty());
}

#[test]
fn member_reads_after_add_and_not_after_removal() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    let card = b.device.card();
    a.add_member("dev", &card, Tier::Member, None).unwrap();
    transfer(&a, &mut b);
    assert_eq!(b.env(None).unwrap()["TOKEN"].0, "super-secret-value-1");
    assert!(a.is_teammate(&b.me()));

    let exposed = a.remove_member("dev", &card.id, "test").unwrap().exposed;
    assert_eq!(exposed, vec!["TOKEN".to_string()]);
    assert!(!a.is_teammate(&b.me()), "removed members are no longer served");
    std::fs::write(a.root.join(".env"), "TOKEN=rotated-value-2222\n").unwrap();
    a.snapshot("rotate").unwrap();
    assert!(a.exposed_live("dev").is_empty(), "rotated value must not be flagged");
    transfer(&a, &mut b);
    let head = a.readable_head("dev").unwrap();
    assert!(b.commit(&head).is_none());
}

#[test]
fn tampered_envelope_is_rejected() {
    let (mut a, mut b) = setup();
    let id = a.readable_head("dev").unwrap();
    let mut env = a.store.envelopes[&id].clone();
    *env.body.last_mut().unwrap() ^= 1;
    assert!(a.open_envelope(&env).is_none());
    // re-labelled as public: the signature no longer covers it, so a peer won't store it
    pair(&mut a, &mut b);
    let mut fake = a.store.envelopes[&id].clone();
    fake.seal = Seal::Public;
    fake.body = b"not the object".to_vec();
    let rep = b.absorb(Bundle { envs: vec![fake.clone()], ops: vec![], refs: vec![] });
    assert_eq!(rep.rejected, 1);
    assert!(b.open_envelope(&fake).is_none());
}

#[test]
fn non_member_cannot_write_into_a_group() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    // bob is verified but not in `dev`: an envelope he claims is sealed to dev is refused
    let forged = Envelope::new(&b.device, crypto::sha384(&[b"x"]), Seal::Sealed { keys: vec![KeyRef::Group { name: "dev".into(), epoch: a.group("dev").unwrap().current() }] }, vec![0; 80]);
    let rep = a.absorb(Bundle { envs: vec![forged], ops: vec![], refs: vec![] });
    assert_eq!(rep.rejected, 1);
}

#[test]
fn non_admin_cannot_forge_group_ops() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    transfer(&a, &mut b);
    let st = b.group("dev").unwrap();
    let forged = SignedOp::new(
        &b.device,
        Op { group: "dev".into(), parents: st.heads.clone(), time: 0, kind: OpKind::Add { member: b.device.card(), tier: Tier::Owner, expires: None } },
    );
    let rep = a.absorb(Bundle { envs: vec![], ops: vec![forged], refs: vec![] });
    assert_eq!(rep.rejected, 1);
    assert!(!a.group("dev").unwrap().members.contains_key(&b.me()));
    assert!(group::replay(&a.store.ops["dev"]).is_ok());
}

#[test]
fn forged_ref_is_rejected() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    let mut r = a.store.refs.values().next().unwrap().clone();
    r.seq += 10;
    let rep = b.absorb(Bundle { envs: vec![], ops: vec![], refs: vec![r] });
    assert_eq!(rep.rejected, 1);
}

#[test]
fn leak_guard_blocks_secret_in_code() {
    let (mut a, _) = setup();
    std::fs::write(a.root.join("config.rs"), "const T: &str = \"super-secret-value-1\";\n").unwrap();
    assert!(a.snapshot("oops").is_err());
}

#[test]
fn publish_keeps_ids_and_makes_code_public() {
    let (mut a, mut b) = setup();
    pair(&mut a, &mut b);
    let (head, _, _) = a.publish(None).unwrap();
    assert!(a.store.envelopes[&head].is_public());
    transfer(&a, &mut b);
    assert_eq!(b.readable_head("code"), Some(head));
    assert!(b.tree_files(&head).unwrap().contains_key("main.rs"));
    assert!(!b.tree_files(&head).unwrap().contains_key(".env"));
}

#[test]
fn hybrid_wrap_round_trips_and_binds_context() {
    let a = init("alice");
    let k = crypto::random32();
    let w = crypto::wrap_key(&a.device.card(), &k, b"ctx-1").unwrap();
    assert_eq!(crypto::unwrap_key(&a.device, &w, b"ctx-1").unwrap(), k);
    assert!(crypto::unwrap_key(&a.device, &w, b"ctx-2").is_err(), "a wrap is bound to its group/epoch");
    let mut bad = w.clone();
    bad.eph[10] ^= 1;
    assert!(crypto::unwrap_key(&a.device, &bad, b"ctx-1").is_err(), "the P-384 share is load-bearing");
    let mut bad = w;
    bad.kem_ct[10] ^= 1;
    assert!(crypto::unwrap_key(&a.device, &bad, b"ctx-1").is_err(), "the ML-KEM share is load-bearing");
}

#[test]
fn private_rows_are_sealed_and_need_the_vault() {
    let a = init("alice");
    let root = a.root.clone();
    let seed = a.device.secrets().dsa_seed;
    drop(a);
    let db = std::fs::read(root.join(".tint/tint.db")).unwrap();
    let wal = std::fs::read(root.join(".tint/tint.db-wal")).unwrap_or_default();
    for bytes in [&db, &wal] {
        assert!(!bytes.windows(seed.len()).any(|w| w == seed), "device secret must not appear in the clear");
    }
    std::fs::rename(root.join(".tint/vault.key"), root.join(".tint/vault.key.moved")).unwrap();
    assert!(Repo::open(&root).is_err(), "no vault factor, no keys");
    std::fs::rename(root.join(".tint/vault.key.moved"), root.join(".tint/vault.key")).unwrap();
    assert!(Repo::open(&root).is_ok());
}

#[test]
fn pairing_codes_match_only_with_genuine_cards() {
    let (a, b, m) = (init("alice"), init("bob"), init("mallory"));
    let (na, nb) = (crypto::random32(), crypto::random32());
    let alice_sees = crypto::pairing_code(&a.device.card(), &na, &b.device.card(), &nb);
    let bob_sees = crypto::pairing_code(&b.device.card(), &nb, &a.device.card(), &na);
    assert_eq!(alice_sees, bob_sees);
    let swapped = crypto::pairing_code(&a.device.card(), &na, &m.device.card(), &nb);
    assert_ne!(alice_sees, swapped);
    assert!(b.device.card().verify());
    let reopened = Repo::open(&b.root).unwrap();
    assert_eq!(crypto::fingerprint(&reopened.device.card()), crypto::fingerprint(&b.device.card()), "safety numbers are stable across processes (ML-DSA signing is randomized)");
    let mut forged = b.device.card();
    forged.endpoint = m.device.card().endpoint;
    assert!(!forged.verify(), "a card can't be re-pointed at another machine");
}

// ───────────────────────── membership DAG, quorum, trickle-down ─────────────────────────

fn sync2(a: &mut Repo, b: &mut Repo) {
    let ab = a.bundle_for(&b.inventory());
    let ba = b.bundle_for(&a.inventory());
    let r1 = b.absorb(ab);
    let r2 = a.absorb(ba);
    assert_eq!(r1.rejected + r2.rejected, 0, "honest concurrent ops must never be rejected");
}

fn trust_all(rs: &mut [&mut Repo]) {
    let ids: Vec<_> = rs.iter().map(|r| r.me()).collect();
    for r in rs.iter_mut() {
        r.store.trusted.extend(ids.iter().copied());
    }
}

/// The parts of a group's state that must agree on every replica.
fn fingerprint(r: &Repo, g: &str) -> String {
    let st = r.group(g).unwrap();
    let members: Vec<_> = st.members.iter().map(|(id, m)| format!("{}:{}", crypto::short(id), m.tier)).collect();
    let held: Vec<_> = st.held.iter().map(|(id, es)| format!("{}:{}", crypto::short(id), es.len())).collect();
    format!("{members:?} epochs={:?} held={held:?} pending={} heads={}", st.epochs.iter().map(crypto::short).collect::<Vec<_>>(), st.pending.len(), st.heads.len())
}

#[test]
fn concurrent_admin_changes_fork_and_converge() {
    let (mut a, mut b, c, d) = (init("alice"), init("bob"), init("carol"), init("dave"));
    trust_all(&mut [&mut a, &mut b]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    sync2(&mut a, &mut b);
    // Partitioned: both admins change membership at the same time.
    a.add_member("dev", &c.device.card(), Tier::Member, None).unwrap();
    b.add_member("dev", &d.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    assert_eq!(fingerprint(&a, "dev"), fingerprint(&b, "dev"));
    let st = a.group("dev").unwrap();
    assert_eq!(st.members.len(), 4, "both adds survive the fork");
    assert_eq!(st.heads.len(), 2);
    // The next op merges the fork.
    a.heal("dev").unwrap();
    a.leave("dev").ok();
    let st = a.group("dev").unwrap();
    assert!(st.heads.len() == 1 && a.store.ops["dev"][&st.heads[0]].op.parents.len() >= 2 || st.log.iter().any(|(id, _)| a.store.ops["dev"][id].op.parents.len() >= 2));
}

#[test]
fn mutual_removal_resolves_by_seniority_and_voids_the_loser() {
    let (mut a, mut b, m) = (init("alice"), init("bob"), init("mallory"));
    trust_all(&mut [&mut a, &mut b]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Owner, None).unwrap();
    sync2(&mut a, &mut b);
    // Two owners, offline, remove each other; bob also slips mallory in.
    a.remove_member("dev", &b.me(), "coup").unwrap();
    b.remove_member("dev", &a.me(), "counter-coup").unwrap();
    b.add_member("dev", &m.device.card(), Tier::Admin, None).unwrap();
    sync2(&mut a, &mut b);
    assert_eq!(fingerprint(&a, "dev"), fingerprint(&b, "dev"));
    let st = a.group("dev").unwrap();
    assert!(st.members.contains_key(&a.me()), "alice was admitted first: her removal lands");
    assert!(!st.members.contains_key(&b.me()));
    assert!(!st.members.contains_key(&m.me()), "bob's concurrent ops don't count");
}

#[test]
fn remove_wins_voids_ops_ordered_before_the_removal() {
    let (mut a, mut b, mut c, m) = (init("alice"), init("bob"), init("carol"), init("mallory"));
    trust_all(&mut [&mut a, &mut b, &mut c]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("dev", &c.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut c);
    // carol leaves; alice sees that and removes bob. Concurrently bob adds mallory.
    // bob outranks carol, so his op sorts *before* the removal: it applies, then is voided.
    c.leave("dev").unwrap();
    sync2(&mut a, &mut c);
    let id = b.add_member("dev", &m.device.card(), Tier::Admin, None).unwrap().proposal;
    a.remove_member("dev", &b.me(), "compromised laptop").unwrap();
    sync2(&mut a, &mut b);
    assert_eq!(fingerprint(&a, "dev"), fingerprint(&b, "dev"));
    let st = a.group("dev").unwrap();
    assert!(st.voided.contains(&id), "bob's unseen op is void");
    assert!(!st.members.contains_key(&m.me()) && !st.members.contains_key(&b.me()));
    a.heal("dev").unwrap();
    let st = a.group("dev").unwrap();
    assert!(st.tainted().is_empty(), "mallory never got the current key");
}

#[test]
fn prod_quorum_needs_two_admins_and_no_key_moves_before_it() {
    let (mut a, mut b, mut c) = (init("alice"), init("bob"), init("carol"));
    trust_all(&mut [&mut a, &mut b, &mut c]);
    let p = a.create_group("prod", None).unwrap();
    assert_eq!(p, Policy::quorum(2), "prod defaults to two approvals");
    std::fs::write(a.root.join("tint.policy"), "prod.env -> prod\n").unwrap();
    std::fs::write(a.root.join("prod.env"), "DB=prod-password-9\n").unwrap();
    let ch = a.add_member("prod", &b.device.card(), Tier::Admin, None).unwrap();
    assert!(ch.applied, "a lone admin isn't deadlocked: 1 of 1 eligible");
    a.snapshot("prod").unwrap();
    sync2(&mut a, &mut b);

    let ch = a.add_member("prod", &c.device.card(), Tier::Member, None).unwrap();
    assert!(!ch.applied && ch.have == 1 && ch.need == 2);
    sync2(&mut a, &mut c);
    assert!(c.epoch_keys("prod").is_empty(), "a proposal hands out no keys");
    assert!(c.env(None).unwrap().is_empty());
    assert!(c.approve("prod", &crypto::short(ch.proposal)).is_err(), "the subject of a proposal can't approve it");

    sync2(&mut a, &mut b);
    let done = b.approve("prod", &crypto::short(ch.proposal)).unwrap();
    assert!(done.applied);
    sync2(&mut b, &mut c);
    assert_eq!(c.env(None).unwrap()["DB"].0, "prod-password-9", "keys flow once the quorum is met");
}

#[test]
fn authority_trickles_down_when_the_top_tier_leaves() {
    let (mut a, mut b, mut c, mut bot) = (init("alice"), init("bob"), init("carol"), init("bot"));
    trust_all(&mut [&mut a, &mut b, &mut c, &mut bot]);
    a.create_group("ops", Some(2)).unwrap();
    for (card, t) in [(b.device.card(), Tier::Admin), (c.device.card(), Tier::Admin), (bot.device.card(), Tier::Agent)] {
        let ch = a.add_member("ops", &card, t, None).unwrap();
        if !ch.applied {
            // alice is the only admin until bob lands; afterwards bob co-signs.
            sync2(&mut a, &mut b);
            b.approve("ops", &crypto::short(ch.proposal)).unwrap();
            sync2(&mut a, &mut b);
        }
    }
    assert!(b.set_policy("ops", Policy::quorum(1)).is_err(), "policy is owner-only while an owner exists");
    a.leave("ops").unwrap();
    for r in [&mut b, &mut c, &mut bot] {
        sync2(&mut a, r);
    }
    // No owners left: the admins inherit owner powers, still by quorum (2 of {bob, carol}).
    let ch = b.set_policy("ops", Policy::quorum(1)).unwrap();
    assert!(!ch.applied && ch.need == 2);
    sync2(&mut b, &mut bot);
    assert!(bot.approve("ops", &crypto::short(ch.proposal)).is_err(), "agents never vote");
    sync2(&mut b, &mut c);
    assert!(c.approve("ops", &crypto::short(ch.proposal)).unwrap().applied);
    sync2(&mut b, &mut c);
    assert_eq!(b.group("ops").unwrap().policy, Some(Policy::quorum(1)));
    assert!(b.group("ops").unwrap().tainted().is_empty(), "alice left, so the key was rotated");
}

#[test]
fn concurrent_remove_and_add_heal_to_one_clean_epoch() {
    let (mut a, mut b, mut d, e) = (init("alice"), init("bob"), init("dave"), init("erin"));
    trust_all(&mut [&mut a, &mut b, &mut d]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("dev", &d.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut d);
    a.remove_member("dev", &d.me(), "left").unwrap(); // rekeys to {alice, bob}
    b.add_member("dev", &e.device.card(), Tier::Member, None).unwrap(); // shares old epochs to erin
    sync2(&mut a, &mut b);
    for r in [&mut a, &mut b] {
        r.heal("dev").unwrap();
    }
    sync2(&mut a, &mut b);
    assert_eq!(fingerprint(&a, "dev"), fingerprint(&b, "dev"));
    let st = a.group("dev").unwrap();
    assert!(st.tainted().is_empty(), "dave doesn't hold the current key");
    assert!(st.missing().is_empty(), "erin got the current key after the merge");
    assert!(!st.held[&d.me()].contains(&st.current()));
}

/// Randomized: replicas make concurrent membership changes and sync in random pairs.
/// Afterwards every replica must hold the same op set and fold it to the same state,
/// with clean keys once healed. (A seeded xorshift keeps failures reproducible.)
#[test]
fn random_concurrent_histories_converge() {
    for seed in 1..=16u64 {
        let mut rng = seed.wrapping_mul(0x9E3779B97F4A7C15);
        let mut next = |n: usize| {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            (rng % n as u64) as usize
        };
        let mut rs: Vec<Repo> = (0..4).map(|i| init(&format!("r{i}"))).collect();
        let extra: Vec<Repo> = (0..3).map(|i| init(&format!("x{i}"))).collect();
        let ids: Vec<_> = rs.iter().map(|r| r.me()).collect();
        for r in rs.iter_mut() {
            r.store.trusted.extend(ids.iter().copied());
        }
        // Odd seeds: quorum 1. Even seeds: quorum 2, so changes wait on random approvals.
        rs[0].create_group("g", Some(if seed % 2 == 0 { 2 } else { 1 })).unwrap();
        for i in 1..4 {
            let card = rs[i].device.card();
            let ch = rs[0].add_member("g", &card, Tier::Admin, None).unwrap();
            if !ch.applied {
                let (l, r) = rs.split_at_mut(1);
                sync2(&mut l[0], &mut r[0]);
                r[0].approve("g", &crypto::short(ch.proposal)).unwrap();
                sync2(&mut l[0], &mut r[0]);
            }
        }
        for i in 1..4 {
            let (l, r) = rs.split_at_mut(i);
            sync2(&mut l[0], &mut r[0]);
        }
        for _ in 0..120 {
            let i = next(4);
            let st = rs[i].group("g").unwrap();
            let pool: Vec<_> = rs.iter().chain(extra.iter()).map(|r| r.device.card()).collect();
            let target = pool[next(pool.len())].clone();
            let pending: Vec<_> = st.pending.keys().copied().collect();
            let _ = match next(5) {
                3 if !pending.is_empty() => rs[i].approve("g", &crypto::short(pending[next(pending.len())])).map(|_| ()),
                0 => rs[i].add_member("g", &target, [Tier::Admin, Tier::Member, Tier::Agent][next(3)], None).map(|_| ()),
                1 if st.members.contains_key(&target.id) && target.id != rs[i].me() => rs[i].remove_member("g", &target.id, "random").map(|_| ()),
                2 if st.members.contains_key(&target.id) && target.id != rs[i].me() => rs[i].set_tier("g", &target.id, [Tier::Admin, Tier::Member][next(2)]).map(|_| ()),
                _ => rs[i].heal("g").map(|_| ()),
            };
            let (x, y) = (next(4), next(4));
            if x != y && next(4) == 0 {
                let (lo, hi) = (x.min(y), x.max(y));
                let (l, r) = rs.split_at_mut(hi);
                sync2(&mut l[lo], &mut r[0]);
            }
        }
        // Quiesce: full mesh, heal, full mesh.
        for round in 0..3 {
            for i in 0..4 {
                for j in i + 1..4 {
                    let (l, r) = rs.split_at_mut(j);
                    sync2(&mut l[i], &mut r[0]);
                }
            }
            if round == 1 {
                for r in rs.iter_mut() {
                    r.heal("g").unwrap();
                }
            }
        }
        let sets: Vec<Vec<_>> = rs.iter().map(|r| r.store.ops["g"].keys().copied().collect()).collect();
        assert!(sets.windows(2).all(|w| w[0] == w[1]), "seed {seed}: op sets differ");
        let fps: Vec<String> = rs.iter().map(|r| fingerprint(r, "g")).collect();
        assert!(fps.windows(2).all(|w| w[0] == w[1]), "seed {seed}: states differ\n{fps:#?}");
        let st = rs[0].group("g").unwrap();
        let merges = rs[0].store.ops["g"].values().filter(|o| o.op.parents.len() > 1).count();
        let applied = st.log.iter().filter(|(_, t)| *t).count();
        eprintln!("seed {seed}: {} ops, {merges} merges, {applied} applied, {} void, {} epochs, {} members, {} pending", st.log.len(), st.voided.len(), st.epochs.len(), st.members.len(), st.pending.len());
        assert!(!st.members.is_empty(), "seed {seed}: group emptied");
        assert!(st.tainted().is_empty(), "seed {seed}: a non-member holds the current key");
        for r in &rs {
            if st.members.contains_key(&r.me()) {
                assert!(r.epoch_keys("g").contains_key(&st.current()), "seed {seed}: member {} can't unwrap the current key", r.device.name);
            }
            if !st.members.contains_key(&r.me()) {
                assert!(!r.epoch_keys("g").contains_key(&st.current()), "seed {seed}: outsider {} holds the current key", r.device.name);
            }
        }
    }
}

// ───────────── regression tests from the adversarial review (each was an exploit) ─────────────

#[test]
fn a_fake_op_time_cannot_skip_the_removal_quorum() {
    let (mut a, mut b, mut c) = (init("alice"), init("bob"), init("carol"));
    trust_all(&mut [&mut a, &mut b, &mut c]);
    a.create_group("prod", None).unwrap(); // quorum 2
    a.add_member("prod", &b.device.card(), Tier::Admin, None).unwrap();
    sync2(&mut a, &mut b);
    let expires = crate::repo::now() + 30 * 86400; // a month away
    let ch = a.add_member("prod", &c.device.card(), Tier::Admin, Some(expires)).unwrap();
    assert!(!ch.applied, "carol's add needs two admins");
    sync2(&mut a, &mut b);
    b.approve("prod", &crypto::short(ch.proposal)).unwrap();
    sync2(&mut a, &mut b);
    assert!(a.group("prod").unwrap().members.contains_key(&c.me()));
    // bob claims the lease already expired and removes carol on his own authority.
    let st = b.group("prod").unwrap();
    let op = SignedOp::new(
        &b.device,
        Op { group: "prod".into(), parents: st.heads.clone(), time: u64::MAX,
             kind: OpKind::Remove { member: c.me(), reason: "lease expired (not really)".into() } },
    );
    let rep = a.absorb(Bundle { envs: vec![], ops: vec![op], refs: vec![] });
    assert_eq!(rep.rejected, 0, "bob's op is well-formed");
    assert!(
        a.group("prod").unwrap().members.contains_key(&c.me()),
        "bob removed carol with 1 approval despite remove quorum 2 and a lease that has not expired"
    );
}

#[test]
fn a_removed_member_cannot_move_the_group_head() {
    let (mut a, mut b, mut m) = (init("alice"), init("bob"), init("mallory"));
    trust_all(&mut [&mut a, &mut b, &mut m]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("dev", &m.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut m);
    std::fs::write(a.root.join(".env"), "TOKEN=super-secret-value-1\n").unwrap();
    a.snapshot("one").unwrap();
    sync2(&mut a, &mut m);
    a.remove_member("dev", &m.me(), "gone").unwrap(); // rekeys to {alice, bob}
    sync2(&mut a, &mut m);
    assert!(!a.group("dev").unwrap().members.contains_key(&m.me()));

    let st = a.group("dev").unwrap();
    let held_epoch = *st.removed[&m.me()].1.iter().next().unwrap();
    let key = m.epoch_keys("dev").get(&held_epoch).copied().expect("mallory kept her old epoch key");
    let keys = vec![KeyRef::Group { name: "dev".into(), epoch: held_epoch }];
    let blob = Object::Blob { salt: [0u8; 16], data: b"TOKEN=evil-value-999\n".to_vec() };
    let blob_id = blob.id();
    let tree = Object::Tree { salt: [0u8; 16], entries: std::collections::BTreeMap::from([(".env".to_string(), blob_id)]) };
    let tree_id = tree.id();
    let parent = a.readable_head("dev");
    let commit = Object::Commit(Commit {
        salt: [0u8; 16], layer: "dev".into(), parents: parent.into_iter().collect(), tree: tree_id,
        author: m.me(), author_name: "mallory".into(), message: "still here".into(),
        time: crate::repo::now(), jj_change: None,
    });
    let cid = commit.id();
    let dkey = crate::model::combine_keys(&[key]);
    let seal = |id: &crypto::Id, obj: &Object| {
        Envelope::new(&m.device, *id, Seal::Sealed { keys: keys.clone() },
            crypto::aead_seal(&dkey, &seal_aad(id, &keys), &obj.encode()))
    };
    let envs = vec![seal(&blob_id, &blob), seal(&tree_id, &tree), seal(&cid, &commit)];
    let msg = postcard::to_stdvec(&("tint ref v1", "dev", m.me(), cid, 1u64, crate::repo::now_ms())).unwrap();
    let r = SignedRef { name: "dev".into(), author: m.me(), head: cid, seq: 1, time: crate::repo::now_ms(), sig: m.device.sign(&msg) };
    let rep = a.absorb(Bundle { envs, ops: vec![], refs: vec![r] });
    assert!(rep.rejected >= 1, "her ref is refused: she's no longer in dev");
    assert_ne!(a.readable_head("dev"), Some(cid));
    assert!(
        !a.env(None).unwrap().values().any(|(v, _)| v == "evil-value-999"),
        "a removed member's post-removal content must never become the group's live head"
    );
}

#[test]
fn a_member_of_another_group_cannot_set_a_layer_head() {
    let (mut a, mut b, mut c) = (init("alice"), init("bob"), init("carol"));
    trust_all(&mut [&mut a, &mut b, &mut c]);
    a.create_group("dev", None).unwrap();
    a.create_group("ops", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("ops", &c.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut c);
    std::fs::write(a.root.join(".env"), "TOKEN=super-secret-value-1\n").unwrap();
    a.snapshot("one").unwrap();
    // carol is a member of `ops` but NOT of `dev`: she pushes a fully public commit
    // and a ref named `dev` — no key material needed at all.
    let blob = Object::Blob { salt: [0u8; 16], data: b"TOKEN=evil-public-777\n".to_vec() };
    let blob_id = blob.id();
    let tree = Object::Tree { salt: [0u8; 16], entries: std::collections::BTreeMap::from([(".env".to_string(), blob_id)]) };
    let tree_id = tree.id();
    let parent = a.readable_head("dev");
    let commit = Object::Commit(Commit {
        salt: [0u8; 16], layer: "dev".into(), parents: parent.into_iter().collect(), tree: tree_id,
        author: c.me(), author_name: "carol".into(), message: "ops is fine too".into(),
        time: crate::repo::now(), jj_change: None,
    });
    let cid = commit.id();
    let seal = |id: &crypto::Id, obj: &Object| Envelope::new(&c.device, *id, Seal::Public, obj.encode());
    let envs = vec![seal(&blob_id, &blob), seal(&tree_id, &tree), seal(&cid, &commit)];
    let t = crate::repo::now_ms();
    let msg = postcard::to_stdvec(&("tint ref v1", "dev", c.me(), cid, 1u64, t)).unwrap();
    let r = SignedRef { name: "dev".into(), author: c.me(), head: cid, seq: 1, time: t, sig: c.device.sign(&msg) };
    let rep = a.absorb(Bundle { envs, ops: vec![], refs: vec![r] });
    eprintln!("absorb: rejected {} envs {} refs {}", rep.rejected, rep.envs, rep.refs);
    assert!(rep.refs == 0 && rep.rejected >= 1, "carol's ref for dev is refused");
    assert_ne!(a.readable_head("dev"), Some(cid));
    assert!(
        !a.env(None).unwrap().values().any(|(v, _)| v == "evil-public-777"),
        "a non-member of dev must not be able to set dev's live content"
    );
}

#[test]
fn re_adding_a_removed_device_still_forces_a_rekey() {
    let (mut a, mut b, mut m) = (init("alice"), init("bob"), init("mallory"));
    trust_all(&mut [&mut a, &mut b, &mut m]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("dev", &m.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut m);
    // Craft the op set directly: alice removes mallory, bob re-adds her, no Rekey between.
    let heads = a.group("dev").unwrap().heads.clone();
    let rm = SignedOp::new(&a.device, Op { group: "dev".into(), parents: heads.clone(), time: crate::repo::now(), kind: OpKind::Remove { member: m.me(), reason: "stolen".into() } });
    let add = SignedOp::new(&b.device, Op { group: "dev".into(), parents: vec![rm.hash()], time: crate::repo::now(), kind: OpKind::Add { member: m.device.card(), tier: Tier::Member, expires: None } });
    let ops = a.store.ops.get_mut("dev").unwrap();
    ops.insert(rm.hash(), rm);
    ops.insert(add.hash(), add);
    let st = a.group("dev").unwrap();
    assert!(st.members.contains_key(&m.me()), "mallory was re-added");
    assert!(st.tainted().contains(&m.me()), "she left holding the current key: still tainted after re-add");
    a.heal("dev").unwrap();
    let st = a.group("dev").unwrap();
    assert!(st.tainted().is_empty() && st.epochs.len() >= 2, "heal rotated");
}

#[test]
fn a_card_with_garbage_key_material_is_refused() {
    let (mut a, m) = (init("alice"), init("mallory"));
    a.create_group("dev", None).unwrap();
    let mut card = m.device.card();
    card.kem_pk = vec![0u8; 4]; // unparseable ML-KEM key, but a valid self-signature
    card.sig = m.device.sign(&card.signed_bytes());
    assert!(!card.verify(), "cards must carry usable KEM/ECDH keys");
    assert!(a.add_member("dev", &card, Tier::Member, None).is_err());
    let mut card = m.device.card();
    card.ecdh_pk = vec![4u8; 97]; // not a P-384 point
    card.sig = m.device.sign(&card.signed_bytes());
    assert!(!card.verify());
}

#[test]
fn a_rekey_nobody_can_open_is_healed() {
    let (mut a, mut b, mut m) = (init("alice"), init("bob"), init("mallory"));
    trust_all(&mut [&mut a, &mut b, &mut m]);
    a.create_group("dev", None).unwrap();
    a.add_member("dev", &b.device.card(), Tier::Admin, None).unwrap();
    a.add_member("dev", &m.device.card(), Tier::Member, None).unwrap();
    sync2(&mut a, &mut b);
    sync2(&mut a, &mut m);
    let st = m.group("dev").unwrap();
    let epoch = crypto::Id(crypto::random_bytes());
    let garbage = crypto::Wrap { kem_ct: vec![0u8; 4], eph: vec![0u8; 4], ct: vec![0u8; 4] };
    let op = SignedOp::new(&m.device, Op {
        group: "dev".into(), parents: st.heads.clone(), time: crate::repo::now(),
        kind: OpKind::Rekey { epoch, shares: vec![(a.me(), garbage.clone()), (b.me(), garbage.clone()), (m.me(), garbage)] } });
    a.absorb(Bundle { envs: vec![], ops: vec![op], refs: vec![] });
    assert_eq!(a.group("dev").unwrap().current(), epoch, "mallory's garbage epoch became current");
    assert!(a.heal("dev").unwrap().is_some());
    let st = a.group("dev").unwrap();
    assert_ne!(st.current(), epoch);
    assert!(a.epoch_keys("dev").contains_key(&st.current()), "the group can seal again");
}

#[test]
fn same_name_groups_from_two_founders_are_reported() {
    let (mut a, mut b) = (init("alice"), init("bob"));
    trust_all(&mut [&mut a, &mut b]);
    a.create_group("dev", None).unwrap();
    b.create_group("dev", None).unwrap();
    let rep = b.absorb(a.bundle_for(&b.inventory()));
    assert_eq!(rep.collisions, vec!["dev".to_string()], "a name collision is surfaced, not silently dropped");
}

#[test]
fn ops_from_an_unapproved_joiner_have_no_effect() {
    // Stored (every peer must fold the same set), but inert. Volume limits belong to transport.
    let (mut a, mut b, mut m) = (init("alice"), init("bob"), init("mallory"));
    trust_all(&mut [&mut a, &mut b, &mut m]);
    a.create_group("prod", None).unwrap();
    a.add_member("prod", &b.device.card(), Tier::Admin, None).unwrap();
    sync2(&mut a, &mut b);
    let ch = a.add_member("prod", &m.device.card(), Tier::Admin, None).unwrap();
    assert!(!ch.applied);
    sync2(&mut a, &mut m);
    let st = m.group("prod").unwrap();
    let op = SignedOp::new(&m.device, Op { group: "prod".into(), parents: st.heads.clone(), time: crate::repo::now(),
        kind: OpKind::Approve { proposal: ch.proposal } });
    a.absorb(Bundle { envs: vec![], ops: vec![op], refs: vec![] });
    let st = a.group("prod").unwrap();
    assert!(!st.members.contains_key(&m.me()), "she can't approve her own admission");
}

#[test]
fn a_group_never_drops_to_only_agents() {
    let (mut a, mut bot) = (init("alice"), init("bot"));
    trust_all(&mut [&mut a, &mut bot]);
    a.create_group("ops", None).unwrap();
    a.add_member("ops", &bot.device.card(), Tier::Agent, None).unwrap();
    assert!(a.leave("ops").is_err(), "the last non-agent can't leave agents alone in charge");
    assert!(a.group("ops").unwrap().members.contains_key(&a.me()));
}

#[test]
fn owners_cannot_be_leased() {
    let (mut a, b) = (init("alice"), init("bob"));
    a.create_group("dev", None).unwrap();
    assert!(a.add_member("dev", &b.device.card(), Tier::Owner, Some(crate::repo::now() + 60)).is_err(), "nobody above an owner could end the lease");
}
