# tint design notes: storage, crypto, trust, membership

Status as of 2026-12-19. Everything here is **implemented** and covered by `cargo test`, except where a
section says "not built" or "next".

---

## 1. Keys at rest: vault key from factors (implemented)

`.tint/tint.db` is SQLite in WAL mode. It holds two kinds of rows:

| rows | stored as | why |
|---|---|---|
| envelopes, group ops, refs (replicated) | as-is: already AES-256-GCM sealed and ML-DSA-87 signed | peers hold the same bytes anyway |
| device private keys, grants, audit log, peer list (private) | AES-256-GCM under the **vault key**, with `kind/key` as associated data | a copied `.tint/` reveals nothing; rows can't be swapped between slots |

The vault key is never stored. It's HKDF-SHA-384 over every configured factor (all are required):
`keyring` (Keychain / Credential Manager / Secret Service), `hardware` (TPM 2.0 / Secure Enclave via
GoDaddy's [`hardware-enclave`](https://github.com/godaddy/hardware-enclave), the same crate FactorSeal
builds on), `passphrase` (PBKDF2-HMAC-SHA-384, 600k), `env` (CI), and `file` (tests only).

**Why the default is `hardware + keyring`, not hardware alone.** A Secure Enclave only does P-256, so
the hardware factor is an ECIES-P-256 blob. Someone who copies the disk today and has a quantum
computer later could open that blob. The keyring factor is protected by symmetric OS keys (DPAPI,
the Keychain's AES keys, the Secret Service collection key), so a vault that needs both stays sealed.

**Compared with FactorSeal** ([repo](https://github.com/cachix/factorseal)):
- Same as FactorSeal: a hardware-wrapped random 256-bit vault key, an optional password layer, and
  encrypted documents in a local database.
- FactorSeal goes further in two ways we should copy:
  - a separate **worker process** owns the keys; clients talk to it over a socket, and it is killed on "seal";
  - per-program permissions, bound to a hash of the caller's binary.
- That worker is the right shape for `tint broker`, which closes the "agent runs as your user" hole:
  - today, any process running as you can ask the keyring for the factor;
  - with a broker, only the broker can.
- FactorSeal requires TPM 2.0 or a Secure Enclave. tint falls back to the keyring alone, because
  CI runners and WSL often have no TPM.

**SQLite and row-level security.** SQLite has no RLS. It's a library, so anyone who can read the file
can read every row. In tint, the row policy is cryptographic: a row you aren't entitled to is a row
you can't decrypt, even with the raw file. Server-side RLS can't offer that. If a broker later serves
queries to agents, we can add `sqlite3_set_authorizer` on the broker's connection as defense in depth.
The guarantee itself stays in the encryption.

**Concurrency.** All writes are unions: `INSERT OR IGNORE/REPLACE`, no rewrite-from-memory. The only
deletions are explicit ones (resolved join requests). So `tint serve` and a CLI command on the same
repo can't clobber each other. Audit rows are append-only, keyed by time and content hash.

**Validation still needed per OS:**
- Linux with Secret Service: tested here.
- Not yet tested:
  - macOS Keychain;
  - Windows Credential Manager;
  - TPM on Linux (`--features hardware-linux-tpm` needs `/dev/tpmrm0` access: the `tss` group);
  - TPM on Windows;
  - Secure Enclave on macOS.
- Windows also needs an ACL on `.tint/`, the equivalent of the Unix `0700`.

## 2. Crypto suite: CNSA 2.0 (implemented)

| purpose | before | now |
|---|---|---|
| key establishment | X-Wing (X25519 + ML-KEM-768) | **ML-KEM-1024** + ECDH **P-384**, combined per SP 800-56C (`Z = Z_mlkem ‖ Z_ecdh`) with **HKDF-SHA-384** |
| signatures | ed25519 | **ML-DSA-87**, pure mode, on cards, group ops, refs and every envelope |
| symmetric | XChaCha20-Poly1305 | **AES-256-GCM**, one HKDF-derived key per message (random 32-byte salt), so GCM nonce limits never apply |
| hashing / ids / MACs | BLAKE3 | **SHA-384**, **HMAC-SHA-384** |
| library | RustCrypto + x-wing | **AWS-LC** (`aws-lc-rs`). `--features fips` links the FIPS 140-3 validated module |

**Why AWS-LC rather than RustCrypto.**
- RustCrypto's `ml-kem` and `ml-dsa` crates are explicitly unaudited.
- AWS-LC's ML-KEM is inside a FIPS 140-3 validated module.
- That gives one library and one review surface for the whole suite.

**Why keep P-384.**
- ML-KEM-1024 alone satisfies CNSA 2.0.
- P-384 is CNSA 1.0, and keeping it hedges against an implementation bug in a young lattice scheme.
- The combiner puts the ML-KEM secret first, as SP 800-56C wants.
- If a profile ever forbids the hybrid, removing P-384 is a one-line change in `wrap_key`.

**What is not CNSA:**
- The iroh transport: ed25519 endpoint ids, and TLS with X25519MLKEM768. That's acceptable because
  tint treats it as defense in depth: every byte that matters is sealed and signed at the envelope
  layer, whatever the transport.
- The hardware factor's P-256 ECIES. See §1 for why it's always paired with the keyring factor.

**Costs.** ML-DSA-87 signatures are 4.6 KB and cards are about 4.3 KB. Every envelope now carries a
signature, so a 50-byte `.env` blob costs about 4.8 KB on the wire. That's fine for secrets. For
large code trees, a later step can sign a commit's Merkle root once instead of each blob.

## 3. "Anyone with a ticket can push data" (fixed)

**Before.** A ticket is just "dial this iroh endpoint". `tint serve` answered every dialer the same way:
1. It sent the dialer every envelope and every group op.
2. It stored whatever the dialer sent back.
3. It treated the dialer's card as a join request.

So anyone holding a ticket from a Slack paste, a screenshot or shell history could:
- **Pull** all ciphertext and membership metadata: who is in which group, sizes, timing.
- **Push** unlimited junk envelopes and fill your disk.
- **Inject a forged group.** A chain they founded themselves validates on its own, so a peer could
  adopt a fake `dev` group that lists the attacker as a member.

**Now.**
- `serve` only syncs with **teammates**, meaning current members of a group we trust.
- Everyone else gets exactly one thing: the pairing ceremony (§4). Pre-admission frames are capped
  at 64 KB, and pending requests are capped at 32.
- An envelope is stored only if it's signed by a device allowed to write it: a member of every
  group it's sealed to, or the owner of the draft key.
- A new group is adopted only if some device we already trust signed an op in it.
- A removed member stops being served by everyone.
- A ticket is now an address, not a credential.

## 4. Verifying new members (implemented)

How others do it:

| system | ceremony | binding |
|---|---|---|
| **Bitwarden** "log in with device" | Both screens show a fingerprint phrase derived from the request's public key. The approving device encrypts the user key to that key. Requests expire after 15 min | human compares the phrase ([docs](https://bitwarden.com/help/log-in-with-device/)) |
| **Signal** | Safety numbers (60 digits) or a QR scan of the other phone | scanning is the out-of-band channel |
| **Matrix** SAS | ECDH, then the **joiner commits to its key before seeing the other's**, then both show 7 emoji or digits | the commitment stops offline grinding |
| **Keybase** | A new device is provisioned by an existing one (QR or a secret phrase) and recorded in the user's signed sigchain | existing device vouches |
| **FactorSeal** | QR pairing is planned. A single "membership controller" device approves members | controller vouches |

**What tint does.**
1. `tint join <ticket>` runs a **commit–reveal** ceremony, in the Matrix style:
   - the joiner sends `H(card‖nonce)`;
   - the inviter sends its card and nonce;
   - the joiner reveals.
2. Both sides compute the same **8-digit pairing code**, but only if neither card was swapped.
3. Because of the commitment, a machine-in-the-middle can't search for colliding keys. It gets one
   blind guess at 1 in 10⁸.
4. The joiner confirms the code (prompt, or `--code`).
5. The admin approves with `tint group add dev bob --code NNNN-NNNN`. A mismatch is refused with an
   impersonation warning.

Two more pieces:
- Cards can also be pasted (`tintcard…`) with no live ceremony. Those must be verified with the full
  **60-digit safety number** (`tint whoami`), the way Signal does it.
- Every card is signed by its ML-DSA key, and the card names the iroh endpoint. Peers check that
  endpoint against the one TLS authenticated, so a card can't be replayed from another machine.

`tint serve --qr` prints the join command as a QR code.

**Next:**
- Expire pending requests after 15 min, as Bitwarden does.
- Put the inviter's card fingerprint in the QR. A phone that scans it can then skip one direction
  of the code comparison (Signal-style).
- A companion phone app to approve requests, also Bitwarden-style.

## 5. Membership as a DAG with deterministic order (implemented)

Code: [group.rs](../src/group.rs). Tests: the last seven in [tests.rs](../src/tests.rs).

### What changed
The old log was a linear chain (`seq`, `prev`). Two admins acting at once both claimed the same
`seq`, and each peer kept whichever it saw first, so peers could disagree forever. Now:

1. **Ops form a DAG.** Each op lists the heads its author had seen (`parents`). An op's id is
   SHA-384 over the signed op. The store keeps a grow-only *set* of ops per group (schema v2), so two
   peers that have exchanged everything hold identical sets.
2. **Deterministic order.** `replay` runs a topological sort. When several ops are ready, it picks
   by `(author's tier, author's seniority, op id)`, evaluated against the state folded so far. Same
   set gives the same order and the same state, whatever order the ops arrived in.
3. **Authorization at each op's place in the order.** An op takes effect only if its author was
   allowed to do it right there. Unauthorized ops stay in the set without effect; dropping them would
   let peers' sets drift. They show as `–` in `tint group log`.
4. **Remove wins.** A removal takes effect at some op R. Any op by the removed device that is ordered
   before R but is not an ancestor of R (the remover hadn't seen it) is **void**. Voiding can change
   which removals happen, so `replay` refolds until the void set stops growing. That set only grows,
   so the loop terminates.
5. **Keys are a derived obligation, not part of a membership op.**
   - `Rekey` starts a new epoch (random 48-byte id, a fresh AES-256 key wrapped to every member).
   - `Share` hands existing epoch keys to members who lack them.
   - The fold tracks who holds what. A key handed out can't be taken back, so this includes non-members.
   - **`tainted`**: someone outside the group holds the current epoch, so the next writer rekeys.
   - **`missing`**: a member lacks it, so any holder shares.
   - `heal` fixes both. It runs before every snapshot, after every sync, and right after a change is
     approved.
   - Concurrent rekeys just produce two epochs. The later one in the order is current, and both stay
     readable to whoever holds them.
6. **Envelope admission follows `held`.** A member may write under epochs it holds. A removed device
   may write only under epochs it held at removal, which covers its old work that is still in flight.
7. **Op admission** (`group::admit`):
   - a genesis must be self-signed and the first op of its group;
   - every other op must be signed by a card that already appears in the group's history, and all its
     parents must be present;
   - `absorb` retries out-of-order ops until nothing more fits, so a git mailbox can hand them over in
     any order.

### Do CRDTs help?
Yes, as the frame: the order-then-fold above is an op-based CRDT. A general document CRDT
(Automerge, Yjs) would not help here, because it merges without asking whether the writer was
allowed to write, and authorization is the whole problem. The closest prior art:
- Ink & Switch's **Keyhive/Beelay**, for capability-based membership with revocation;
- **p2panda-auth**, for strong removal;
- **Matrix state resolution v2**, for ordering by power level.

### How it's tested
- **Unit cases:**
  - concurrent adds fork and converge;
  - mutual removal between two owners: the senior owner's removal lands;
  - remove-wins: a removed admin's op that sorts *before* the removal is applied, then voided;
  - a concurrent remove plus add heals to one clean epoch.
- **Randomized:** 16 seeds × 120 steps.
  - Four admin replicas make random adds, removes, tier changes, approvals and heals, and sync in rare
    random pairs.
  - Half the seeds use quorum 2.
  - After quiescing, all replicas must hold the same op set and fold it to the same members, epochs,
    holders and pending proposals.
  - The current key must be unwrappable by every member and by no outsider.
  - The runs produce real forks: up to 21 merge ops and 8 voided ops per seed.

### Limits
- Groups are still addressed by **name**. A second genesis for a known name is refused, so two founders
  who create `dev` before ever syncing end up with permanently separate groups.
- Next: address groups by genesis hash, with names bound by a repo-level root group.
- `replay` is O(n²) in ops per group (ready-set scan plus ancestor walks). That's fine for membership
  logs; past ~10⁴ ops it needs snapshots/checkpoints.

## 6. Admin quorum and clearance tiers (implemented)

**Tiers:** `owner > admin > member > agent`. The founder is an owner.
`tint group add … --tier …`, `tint group tier <g> <who> <tier>`.

**Policy per group:** approvals needed for `add`, `remove`, `tier` and `policy` changes.
- `tint group create <g> --quorum N` sets it; **`prod` defaults to 2**, everything else to 1.
- `tint group quorum <g> N` changes it, which itself needs the policy quorum.

**Who may approve:**

| change | approver needs |
|---|---|
| add someone as tier t | tier ≤ min(t, admin) |
| remove / re-tier someone at tier t | tier ≤ min(t, admin), and not the subject |
| change policy | owner |

Agents never approve.

**Proposals.**
- A change is a proposal. Its author's approval counts.
- Other eligible members run `tint group approve <g> <id>`, which is a signed `Approve` op in the DAG.
- The change takes effect at the op where approvals reach the threshold. Approvals are recounted
  against who is eligible *at that point*, so an approver who has since been removed no longer counts.
- No keys move until the change takes effect: the new member gets nothing from a pending proposal.

**The threshold is capped at the number of eligible approvers.**
- A lone founder isn't deadlocked by `quorum 2`.
- Someone being removed doesn't count toward the approvers of their own removal.
- The cost: an owner alone can act until a second admin exists. To get there, a team adds its second
  admin first. The demo shows exactly this.

**Trickle-down.**
- Eligibility counts from the highest tier still populated (excluding agents).
- If every owner leaves, admins hold owner powers, still by quorum among themselves. If every admin
  leaves too, members do.
- A lower tier can never act *against* a populated higher tier: removing an owner needs an owner.
- `tint group leave <g>` is always allowed except for the last member.

**Leases.**
- When a lease (`--ttl`) passes, the next admin who writes *proposes* the removal.
- It needs the group's normal removal quorum, so in a quorum-1 group it applies at once.
- There is deliberately no one-admin shortcut. Op timestamps are author-claimed, so "the lease has
  passed" could be faked by any single admin to skip the quorum (finding F2 below).
- Owners can't be leased: nobody above them could end the lease.

**Not built: timelocked devolution.** "Owners exist but don't respond for 72h, so admins take over
unless vetoed" needs trusted time. Op timestamps are author-claimed, so a lower tier could backdate a
claim. Options:
- signed timestamps from several peers (Roughtime-style);
- a time-stamping service;
- ordering by observed sync rounds.

Until one of those exists, the fix for a vanished owner is the owners' own quorum, or adding a
second owner early.

## 7. Do we need always-on peers or relays? (git mailbox implemented)

These are two different things.

**iroh relays** are for *connectivity*, not storage.
- When two laptops sit behind different NATs, iroh uses a relay to find each other and coordinate a
  hole punch. If the punch fails, traffic goes through the relay, still end-to-end encrypted.
- Without any relay, peers on different networks often can't reach each other at all.
- So yes, you need one. n0's public relays work today for free, but they're rate-limited and have no
  SLA. `iroh-relay` is easy to self-host, and teams can point tint at theirs.
- Relays are stateless and only ever see encrypted QUIC.

**Always-on storage peers** are only about *availability*. You don't need one when teammates'
online hours overlap: the ship demo shows CI pulling everything from Bob while Alice is offline.
You do need one when:
- the only device holding new data goes offline before anyone syncs (Alice rotates a key at 11 pm
  and closes her laptop; the 2 am deploy can't get it);
- **ephemeral CI runners** are in play, since every run starts empty and needs *someone* reachable;
- the team is small, or spread across time zones.

**Options, cheapest first:**
1. **Your git remote is already an always-on peer.**
   - Envelopes are sealed and signed, so they can be pushed into a hidden ref namespace
     (`refs/tint/*`) on the repo's existing remote (GitHub, GitLab, a bare repo).
   - No new infrastructure. The host learns only metadata.
   - iroh stays the fast path between laptops; git is the mailbox.
   - This fits "team members are sharing a repo" exactly, and it's my recommended default.
2. **A blind replica**: `tint serve --blind` on any always-on machine (a teammate's desktop, a $5 VPS).
   It joins as a device in no secret group, so it holds ciphertext it can't open.
3. Managed blind storage as a paid product.

**Decided and built: the git remote is the default mailbox** ([mailbox.rs](../src/mailbox.rs)).
- **Layout.** `refs/tint/data` is a commit whose tree holds `envs/<id>`, `ops/<hash>` and
  `refs/<hash(name, author)>`, each a postcard-encoded sealed or signed item.
- **Push is a union merge.** Start from the remote tree, add every local item, and keep a public
  envelope over a sealed one with the same id (publish) and the higher-`seq` ref. Then write one
  commit with `git fast-import` and push without force. On a non-fast-forward: refetch, re-merge,
  retry (5 times).
- **Never delete.** Items the pusher can't validate (other groups, unverified devices) are kept, so
  one member's narrow view can't erase another's data.
- **Pull** reads the tree in one `cat-file --batch` and hands the bundle to `absorb`, which admits ops
  in any order and applies the same checks as for a live peer.
- **Healing.** Key fixes (`heal`) run between pull and push, so an approval pulled from git gets its
  key shares pushed back in the same `tint sync`.
- **Fully asynchronous onboarding** works by pasted card plus safety number in both directions
  (`tint group add <g> <tintcard> --code …`, `tint trust <tintcard> --code …`). No live
  ceremony is needed.
- **Verified end to end** with the real binary over a bare remote: onboarding, reading, removal plus
  rotation, and the removed member pulling only ciphertext they can't open.
- **Exposure:**
  - the host, and anyone who can read the repo, sees metadata: sizes, group names, member cards and
    the op DAG;
  - git's access control, not tint, decides who can pull;
  - use a private remote, or `TINT_MAILBOX=off`.

## 8. Adversarial review (2026-12-19)

A separate model (DeepSeek V4 Pro) reviewed the membership DAG and its integration, and wrote a
failing test for each finding. Every test is now in [tests.rs](../src/tests.rs) as a regression
test asserting the fix.

| # | finding | fix |
|---|---|---|
| F1 high | A removed member, or a member of a *different* group, could push a signed ref (and public envelopes) that became `dev`'s or `code`'s live head. Teammates' `env`/`checkout` would then serve the attacker's values or code | Ref-moving rights are checked when a ref is stored and again when it is read (`may_move_ref`). A layer's ref needs a current member of that group; `review/<g>` needs a member of `<g>`; `code` and drafts need a current teammate. Public envelopes need a current teammate |
| F2 high | Any single admin could remove a leased member by claiming a far-future op time (the lease shortcut needed 1 approval) | Shortcut removed; lease ends need the normal quorum |
| F3 high | A self-signed card with unparseable KEM/ECDH keys was admitted, after which every rekey failed and the group could never rotate | `Card::verify` checks that the keys parse; `heal` skips a member it can't wrap to instead of aborting |
| F4 high | A member could `Rekey` with garbage wraps. The fold believed everyone held the new epoch, nobody could open it, and nothing triggered a repair | `heal` rekeys when the fold says we hold the current epoch but we can't unwrap it |
| F5 medium | Remove followed by re-add (no rekey in between) cleared the taint, so the device kept the current key | `stale` set: devices that left holding the current epoch taint it until the next rekey, even if re-added |
| F6 medium | `replay` is O(n²–n³) in a group's op count, and `absorb` re-verified out-of-order ops repeatedly | `absorb` topologically orders incoming ops (one check each). Replay cost is documented; it needs checkpoints past ~10⁴ ops |
| F7 medium | A group could fall to agents only (frozen forever); a leased sole owner could never be evicted | A group always keeps a non-agent (`Leave`/`Remove` refuse otherwise); owners can't be leased |
| F8 low | Ops signed by never-admitted cards are stored forever, though inert | Inherent to "store the same set everywhere". Needs transport quotas (per-author caps); not yet built |
| F9 low | Two founders of the same group name never converge, and nothing says so | Collisions are reported in sync output (`⚠ … has a different group named …`); genesis addressing is the real fix |

The reviewer confirmed these hold:
- the fold is deterministic (only BTree maps, a total tie-break, no wall clock);
- the void fixpoint terminates;
- approvals are recounted at the deciding op, and subjects and agents can't vote;
- tier rules can't be used to seize power;
- `Share` to a non-member is caught as taint;
- the op-count caches are sound.
