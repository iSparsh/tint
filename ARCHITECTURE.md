# tint architecture

> **Research prototype.** This document describes what the code does today, including the parts
> that are deliberately simple. It is not an audit, and tint is not meant for production
> secrets. See [Limits](#14-limits-and-open-problems).

tint keeps a repository's secrets *inside the repository's history* as encrypted layers, and
moves them between teammates peer to peer, with no secrets server. This document explains how:
the data model, the cryptography, how membership is decided without a server, how bytes move,
and where each piece lives in the code.

For the user-facing tour, see [README.md](README.md). For the design discussion and the review
log, see [docs/design.md](docs/design.md).

## Contents

1. [The big picture](#1-the-big-picture)
2. [Module map](#2-module-map)
3. [Cryptography](#3-cryptography)
4. [Identity: devices and cards](#4-identity-devices-and-cards)
5. [Objects, envelopes and ids](#5-objects-envelopes-and-ids)
6. [Layers, policy and refs](#6-layers-policy-and-refs)
7. [Groups: the membership DAG](#7-groups-the-membership-dag)
8. [Epochs, keys and self-healing](#8-epochs-keys-and-self-healing)
9. [Trust, pairing and admission](#9-trust-pairing-and-admission)
10. [Moving bytes: iroh sync and the git mailbox](#10-moving-bytes-iroh-sync-and-the-git-mailbox)
11. [Local storage and the vault](#11-local-storage-and-the-vault)
12. [Agents, `tint run` and the leak guard](#12-agents-tint-run-and-the-leak-guard)
13. [Command data flows](#13-command-data-flows)
14. [Limits and open problems](#14-limits-and-open-problems)
15. [Threat model](#15-threat-model)
16. [Testing strategy](#16-testing-strategy)

---

## 1. The big picture

Every repository has two kinds of files. Code is meant to be read by everyone on the team.
Secrets (`.env`, `deploy/prod.env`) should only be read by the right people. Most tools keep
these in separate systems: git for code, and a vault service for secrets. tint keeps them in
one history and lets **encryption decide who can read what**.

```
 working copy                 tint history (content-addressed, signed)
 ───────────────              ─────────────────────────────────────────
 src/**        ──▶ code  ──▶  commit ─▶ tree ─▶ blobs      sealed to me, later public
 .env          ──▶ dev   ──▶  commit ─▶ tree ─▶ blobs      sealed to group "dev"  @ epoch e₇
 deploy/prod.env ─▶ prod ──▶  commit ─▶ tree ─▶ blobs      sealed to group "prod" @ epoch e₃
```

Four ideas carry the whole design:

1. **Layers.** `tint.policy` routes each path to a *layer*. Each layer is its own commit chain,
   and every object in it is sealed under that layer's group key.
2. **Everyone may hold everything.** Peers replicate envelopes freely. Holding an envelope is
   not the same as being able to open it. The visual rule used in the film and diagrams: color
   means you can open it, frosted gray means you hold it but can't.
3. **Membership is a signed DAG of operations.** Every device replays the same ops in the same
   deterministic order and gets the same answer to "who is in `prod`, and which key is
   current?" No server breaks ties.
4. **Keys heal themselves.** Whenever a device notices that someone outside a group holds the
   current key, or a member lacks it, it issues a fresh epoch or re-shares the key. It does
   this before it pushes anything.

The transports are interchangeable because everything they carry is self-authenticating:

- **iroh** gives direct, NAT-traversing QUIC between two online devices.
- **git mailbox** is a hidden ref, `refs/tint/data`, on the git remote you already have. It acts
  as an always-on, untrusted drop box.

---

## 2. Module map

| File | Lines | Responsibility |
|---|---:|---|
| `src/crypto.rs` | ~390 | CNSA 2.0 primitives via AWS-LC. Device keys, cards, hybrid key wrap, AEAD, pairing codes, safety numbers. |
| `src/model.rs` | ~190 | `Object` (blob/tree/commit), `Envelope`, `Seal`, `KeyRef`, `tint.policy` parsing, dotenv parsing. |
| `src/group.rs` | ~610 | Membership op DAG: types, deterministic fold, tiers, quorum, voiding, epochs, `admit`. |
| `src/repo.rs` | ~1100 | The repo façade: snapshot, publish, checkout, group commands, healing, ref gating, inventory, bundle, absorb. |
| `src/store.rs` | ~250 | SQLite persistence (schema v2). Private rows are encrypted under the vault key. |
| `src/vault.rs` | ~250 | Vault-key factors: keyring, hardware, passphrase, env, file. |
| `src/sync.rs` | ~250 | iroh endpoint, tickets, the sync and join protocols. |
| `src/mailbox.rs` | ~430 | Git-remote mailbox: union-merge `refs/tint/data` via the git CLI. |
| `src/run.rs` | ~120 | `tint run`: env injection, exact-match scrubbing, agent grants, audit. |
| `src/main.rs` | ~565 | clap CLI and the glue between commands. |
| `src/ui.rs` | ~200 | Terminal rendering (status, change summaries, absorb reports). |
| `src/demo.rs` | ~390 | Narrated runnable scenarios: `tint demo dev|agent|ship|all`. |
| `src/tests.rs` | ~690 | 30 tests: unit, scenario, randomized convergence, adversarial regressions. |

Dependencies that matter: `aws-lc-rs` (all cryptography), `iroh` (transport), `rusqlite`
(store), `keyring` (OS credential stores), `postcard` (canonical binary encoding), `globset`
(policy). The optional `hardware` feature adds GoDaddy's `hardware-enclave` for TPM 2.0 and
Secure Enclave. The optional `fips` feature builds AWS-LC in its FIPS-validated mode.

---

## 3. Cryptography

All tint-level cryptography follows the **CNSA 2.0** suite and goes through AWS-LC:

| Purpose | Algorithm | Where |
|---|---|---|
| Key encapsulation | **ML-KEM-1024**, hybridized with **ECDH P-384** | `crypto::wrap_key` / `unwrap_key` |
| Signatures | **ML-DSA-87** | cards, envelopes, ops, refs |
| Symmetric encryption | **AES-256-GCM** | `crypto::aead_seal` |
| Hash / KDF / MAC | **SHA-384**, HKDF-SHA-384, HMAC-SHA-384 | everywhere |
| Passphrase | PBKDF2-HMAC-SHA-384, 600k iterations | `vault.rs` |

**Hybrid key wrap.** To give a 32-byte key to a card, tint encapsulates to the recipient's
ML-KEM-1024 key, does an ephemeral P-384 ECDH with the recipient's ECDH key, and combines both
shared secrets following SP 800-56C:

```
ikm        = Z_mlkem ‖ Z_ecdh
transcript = SHA-384(kem_ct ‖ eph_pub ‖ recipient.kem_pk ‖ recipient.ecdh_pk)
KEK        = HKDF-SHA-384(salt = "tint/wrap/v1/" ‖ context, ikm, info = transcript)
wrap       = kem_ct ‖ eph_pub ‖ AES-256-GCM(KEK, key)
```

An attacker has to break **both** ML-KEM and P-384 to unwrap. `context` binds the wrap to its
purpose (for example `group::wrap_context(group, epoch)`), so a wrap can't be replayed as a key
for a different group or epoch.

**AEAD.** Each seal draws a fresh 32-byte salt and a 12-byte nonce, and derives a per-message
key `HKDF(salt, key, "tint/aead/v1")`. The body is `salt ‖ nonce ‖ ciphertext‖tag`. Because the
key changes per message, GCM nonce-reuse limits never come into play.

**Domain separation.** Every hash, KDF and signature input begins with a versioned label
(`tint/object/v1`, `tint op v2`, `tint envelope v1`, `tint/device/v1`, …). Signed structures
are serialized with postcard, which is canonical for these types.

**What is not CNSA.** iroh's QUIC transport uses Ed25519 and X25519 (TLS 1.3). tint never
relies on it for confidentiality or authenticity. Every item that crosses the wire is already
ML-DSA-signed, and every secret is already ML-KEM-wrapped or AES-sealed. The transport only
hides traffic metadata from passive observers, and that hiding is classical.

---

## 4. Identity: devices and cards

A **device** is one checkout on one machine (`tint init`). It owns:

- an ML-DSA-87 signing key;
- an ML-KEM-1024 decapsulation key;
- a P-384 ECDH key;
- an iroh secret key (the device's network address);
- a random `self_key`, used for layers that have no group yet.

All of these live in the encrypted `private` table (§11).

A **card** is the public half: name, ML-DSA public key, ML-KEM public key, ECDH public key, iroh
endpoint id, and a self-signature.

```
DeviceId = SHA-384("tint/device/v1" ‖ sig_pk)
```

`Card::verify` checks all of the following:

- the id matches the signing key;
- the self-signature is valid;
- the KEM key parses;
- the ECDH key is a 97-byte uncompressed point that completes a trial agreement.

Cards with garbage keys are rejected at the door, not later when someone tries to wrap to them.

**Safety numbers.** `fingerprint(card)` hashes `Card::signed_bytes()`, the deterministic
content, not the randomized ML-DSA signature. As a result, the number stays the same across
processes and machines. Two people compare this 60-digit number out of band to confirm they have each other's
real card. The same rule applies to pairing codes (§9).

---

## 5. Objects, envelopes and ids

tint has a small git-like object model (`model.rs`):

```rust
enum Object {
    Blob   { salt: [u8;16], data: Vec<u8> },
    Tree   { salt: [u8;16], entries: BTreeMap<String, ObjectId> },
    Commit(Commit { salt, layer, parents, tree, author, author_name, message, time, jj_change }),
}
ObjectId = SHA-384("tint/object/v1" ‖ postcard(object))
```

**Keyed salts.** If ids were plain content hashes, anyone holding a sealed envelope could check
a guess ("is the prod password `hunter2`?") by hashing candidates and comparing ids. To prevent
this, each object carries a 16-byte salt:

```
salt = HMAC-SHA-384(derive(layer_key, "tint salt v1"), kind ‖ content)[..16]
```

Key holders get deterministic ids, so unchanged files dedupe across snapshots. Everyone else
sees ids they cannot test guesses against.

An **envelope** is what is actually stored and moved:

```rust
struct Envelope { id: ObjectId, seal: Seal, body: Vec<u8>, author: DeviceId, sig: Vec<u8> }
enum Seal { Public, Sealed { keys: Vec<KeyRef> } }
enum KeyRef { Group { name, epoch: Id }, SelfKey(DeviceId) }
```

- The signature covers `("tint envelope v1", id, seal, SHA-384(body), author)`.
- A sealed body is `aead_seal(combine_keys(keys), aad = "tint/seal/v1" ‖ id ‖ keys, encode(obj))`.
- `Sealed { keys: [a, b] }` means **all** of the listed keys are required, so the readers are the
  intersection of the groups.
- The AAD binds the ciphertext to its id and to its key list, so neither can be swapped.

**Declassification without rewriting history.** `tint publish` re-seals your draft commit, its
tree and its blobs as `Seal::Public` (or under `review/<group>`). The **id stays the same**,
because ids hash the plaintext object, not the envelope. Teammates who already reference that
commit simply gain the ability to read it. When peers merge envelopes, a public envelope
replaces a sealed one with the same id.

**Who may write an envelope** (`Repo::may_write`). A received envelope is kept only if:

- the author's card is known and the signature verifies; **and**
- if it is public, the author is a current teammate (or me); **or**
- if it is sealed, the author held every key it is sealed under:
  - `SelfKey` only by its owner;
  - `Group` epochs only by devices recorded as holding them, which includes removed devices
    for the epochs they held *before* removal. Their old writes stay valid, and they cannot
    write under any new epoch.

---

## 6. Layers, policy and refs

**Policy.** `tint.policy` is a committed text file of `glob -> layer` rules. The first match
wins, and unmatched paths fall into `code`:

```
**/.env*         -> dev
deploy/prod.env  -> prod
```

A layer other than `code` is sealed to the group with the same name. If that group doesn't
exist yet, the layer is sealed to the author's `SelfKey`, so the secret is safe and readable
only by its author until a group exists.

**Refs** are movable, signed pointers. Each one is keyed by `(name, author)` and carries a
monotonically increasing `seq`:

| Ref | Meaning | Who may move it (`may_move_ref`) |
|---|---|---|
| `draft/code` | your unpublished code, sealed to your `SelfKey` | current teammates |
| `code` | published code | current teammates |
| `review/<g>` | code shared with group `<g>` for review | members of `<g>` |
| `<layer>` (`dev`, `prod`, …) | head of a secret layer | members of that group |

The gate is applied twice:

- when a ref arrives, so it is stored or dropped;
- again whenever `heads()` reads refs, because membership can change after a ref was stored. A
  ref from someone later removed stops counting from that point on.

When several heads exist, `pick_head` chooses one that isn't an ancestor of another (newest
first). Truly divergent heads would be a jj-style conflict, and tint does not try to merge them.

---

## 7. Groups: the membership DAG

This is the core of tint (`group.rs`). With no server, two admins can act at the same time on
different machines. Everyone still has to agree on who is in `prod`.

### Ops

```rust
struct Op { group: String, parents: Vec<OpId>, time: u64, kind: OpKind }
enum OpKind {
    Create   { founder: Card, policy: Policy, epoch: Id, wrap: Wrap },
    Add      { member: Card, tier: Tier, expires: Option<u64> },
    Remove   { member: DeviceId, reason: String },
    SetTier  { member: DeviceId, tier: Tier },
    SetPolicy{ policy: Policy },
    Approve  { proposal: OpId },
    Leave,
    Rekey    { epoch: Id, shares: Vec<(DeviceId, Wrap)> },
    Share    { shares: Vec<(DeviceId, Wrap)> },
}
SignedOp = (op, author, ML-DSA-87 signature over ("tint op v2", op))
OpId     = SHA-384("tint/op/v2" ‖ …)
```

`parents` are the group's heads as the author saw them, so the ops form a DAG with the
`Create` op as its root.

### Deterministic fold

`replay(&ops)` computes a `GroupState` the same way on every device:

1. **Order.** A Kahn topological sort over `parents`. When several ops are ready at once, ties
   break by higher author clearance first, then seniority (`since`: who was admitted earlier),
   then op hash. Every device holding the same
   op set produces the same sequence.
2. **Authorize in place.** Each op is checked against the state *at its position*: was its
   author a member, with a high enough tier, at that point? An unauthorized op stays in the set,
   because removing it would change everyone's hashes, but it has no effect.
3. **Void fixpoint (remove-wins).** When a removal takes effect, every op by the removed device
   that the remover hadn't seen is *voided*. These are ops ordered before the removal that are
   not its ancestors. Voiding can cascade, so the fold repeats until nothing changes. "Alice
   removes Mallory" beats "Mallory, at the same moment, adds her friend." Two admins of the same
   tier who remove each other resolve by order: the senior admin's removal lands, and the
   other's is void.

Ops can arrive in any order and from any transport, and still converge. The randomized
convergence test checks exactly that (§16).

### Tiers and policy

```
Owner  >  Admin  >  Member  >  Agent
```

`Policy { add, remove, tier, policy }` holds the **number of approvals** each kind of change
needs. `Policy::quorum(n)` sets all four to `n`. `tint group create prod` defaults to quorum 2,
and every other group defaults to 1. Override it with `--quorum`, or later with
`tint group quorum <g> <n>`.

The clearance required to approve comes from the change itself (`GroupState::rule`):

| Change | Approver needs at least | Subject excluded |
|---|---|---|
| `Add{tier}` | `min(tier, Admin)`: adding an owner needs an owner, anything else an admin | n/a |
| `Remove{member}` | the member's tier, capped at Admin | yes |
| `SetTier{member, tier}` | the higher of old and new tier, capped at Admin | yes |
| `SetPolicy` | Owner | n/a |

Constraints enforced by the fold:

- Acting on a member needs clearance at or above theirs. Agents never approve anything.
- Owners can't be given an expiry (lease).
- A group always keeps at least one non-agent member (`leaves_a_steward`). `tint group leave`
  refuses if leaving would break that.

### Quorum

Every membership change is a **proposal** (`pending`). Other eligible members send
`Approve{proposal}`. When the approvals from eligible members reach the threshold, the change
takes effect at the position of the deciding approval (`finalize(.., deciding, ..)`). With
quorum 1 that happens immediately.

```
ceiling            = min(max(required clearance, top populated non-agent tier), Member)
eligible approvers = non-subject members whose tier is at or above `ceiling`
threshold          = min(policy approvals, |eligible approvers|)
```

Capping the threshold at the number of eligible approvers means a tier that shrinks can't
deadlock the group. Agents sit below `Member`, so they are never eligible.

### Trickle-down

Eligibility is counted from the **highest tier still populated**. If every owner leaves, the
admins hold owner powers (by quorum). If every admin leaves, the members do. Agents never do.
A group never becomes orphaned because its top tier walked away
(`authority_trickles_down_when_the_top_tier_leaves` tests this).

In the ship demo, offboarding Bob means two removals, one from `dev` and one from `prod`. Each
goes through that group's own quorum.

### Leases (agents)

`--ttl` gives a member an expiry. At the next snapshot, `rotate_expired` proposes removing
expired members under the normal quorum (so in a quorum-1 group it applies at once). It skips
members I have already proposed. Removal is never a silent side effect of a timestamp, because
clocks don't agree across peers.

---

## 8. Epochs, keys and self-healing

Each group's encryption key is an **epoch**: a random 32-byte key with a random id. Random ids
avoid counters, because two concurrent rekeys would collide on "epoch 8" and random ids can't.

- `Create` starts epoch zero, wrapped to the founder.
- `Rekey{epoch, shares}` starts a new epoch, wrapped to each current member.
- `Share{shares}` wraps an existing epoch to members who lack it.

The fold tracks `held`, which records exactly which devices were given which epochs, and from
that derives two lists:

| Function | Meaning |
|---|---|
| `tainted()` | Non-members who hold the current epoch, plus `stale` (removed devices that held it when removed). |
| `missing()` | Current members who don't hold the current epoch. |

**Healing** (`Repo::heal`, run by `heal_all` after every absorb and before every push):

- If `tainted()` is non-empty, or the current key can't be opened, issue a **Rekey** to a fresh
  epoch for current members only.
- Otherwise, if `missing()` is non-empty, issue a **Share** of the current epoch to them.
- Members whose wrap fails (an invalid card) are skipped, not fatal.

`seal_for_layer` refuses to seal under a tainted epoch, so a secret is never written under a key
that a removed person still holds. Two concurrent rekeys simply produce two epochs. The one later
in the deterministic order is current, and both stay readable to whoever holds them. Healing then shares that epoch to anyone who
only received the other. The randomized test asserts this property: after convergence, **every
member can open the current epoch and no outsider can.**

**What rotation does and doesn't protect.** A removed device keeps whatever it already
decrypted. That includes old epochs and the history sealed under them. Rotation protects
**future** secrets. The UI says so (`ui::change` lists what is exposed). The practical
consequence is that you should rotate the actual credentials (database passwords, API tokens)
after removing someone who could read them.

---

## 9. Trust, pairing and admission

tint never trusts a key because a network said so. A card becomes trusted in one of two ways.

**Live pairing ceremony** (`tint serve` prints a ticket, then the joiner runs `tint join <ticket>`; over iroh, commit-reveal):

```
joiner → admin : JoinCommit { SHA-384("tint/pair-commit/v1" ‖ card ‖ nonce_j) }
admin  → joiner: JoinHello  { admin card, nonce_a }
joiner → admin : JoinReveal { card, nonce_j }       // admin checks it against the commit
both display   : pairing code = H("tint/pair/v1" ‖ card_x ‖ n_x ‖ card_y ‖ n_y) → 8 digits, "1234-5678"
```

The joiner commits before seeing the admin's nonce. A man-in-the-middle therefore can't grind a
substitute card until the codes match: they get one guess per ceremony. The people compare
codes by voice or in person. The admin approves, and then adds the card to groups.
Pre-admission frames are capped at 64 KiB.

**Async trust** (`tint trust <card> --code <safety number>`): the joiner sends their card
through any channel. The admin checks the safety number out of band, then trusts and adds them.
Nothing has to be online at the same time. The git mailbox carries the rest.

**Admission of ops** (`group::admit`) classifies each incoming op:

| Result | Meaning |
|---|---|
| `Yes` | Signature verifies, parents present, author known. Store it. |
| `Later` | Parents not here yet. Retry as more ops land (absorb loops until no progress). |
| `No` | Bad signature, unknown author, or wrong group. Drop it. |
| `Collision` | A *different* `Create` for a group name we already have. Reported to the user, never merged. |

Absorb sorts incoming ops topologically first, so each signature is verified once.

---

## 10. Moving bytes: iroh sync and the git mailbox

Both transports exchange the same three kinds of items: **envelopes**, **ops** and **refs**.
Both use the same `inventory → bundle → absorb → heal` cycle.

```rust
Inventory { envs: Vec<(ObjectId, is_public)>, ops: Vec<OpId>, refs: Vec<((name, author), seq)> }
```

`bundle_for(theirs)` returns everything I have that they lack, plus:

- public versions of envelopes they only have sealed;
- refs with a higher `seq`.

### iroh (direct, `tint sync <ticket>` / `tint serve`)

ALPN `tint/sync/1`, length-prefixed postcard frames, one bidirectional stream:

```
client → server : Hello { card, inv }
server          : verifies the card matches the QUIC endpoint id; refuses non-teammates with a reason
server → client : Reply { card, bundle, inv }
client → server : Final { bundle }
server → client : Ack { absorbed }
```

Tickets are `tint`-prefixed base32 of the endpoint address. `tint serve` reloads the store for
each connection, under a lock, so it can run alongside other `tint` commands in the same repo.

### Git mailbox (default in `tint sync`, or `tint mailbox`)

Most teams already share an always-on peer: the git remote. tint stores its items under a
hidden ref that normal clones don't fetch:

```
refs/tint/data  (a commit whose tree is)
├── README                      what this ref is
├── envs/<hex object id>        envelope (postcard)
├── ops/<hex op hash>           signed op
└── refs/<hex sha384(name‖0‖author)>   signed ref
```

`mailbox::sync` runs these steps:

1. `git fetch <remote> +refs/tint/data:refs/tint/remote/<remote>`.
2. Read it with `ls-tree` plus one `cat-file --batch`.
3. Absorb what passes admission, then run `heal_all`, then save.
4. Build the **union**: remote items plus mine. A public envelope beats a sealed one with the
   same id. A higher-`seq` ref wins. **Nothing is ever deleted**, including items this device
   rejects, so a confused peer can't censor others' data.
5. Write one commit with a single `git fast-import`, parented on the fetched tip.
6. `git push` **without force**. If someone else pushed first, go back to step 1 (up to 5
   attempts).

Remote choice: `$TINT_MAILBOX` (`off` disables it), else `origin`, else the first remote. jj
repos work too, both colocated and with `--git-dir=.jj/repo/store/git`.

The remote is **untrusted**. It can withhold or replay, but it can't forge (everything is
signed) and it can't read (everything secret is sealed). It *does* see metadata: object counts
and sizes, op structure, ref names and author ids, timing. See the privacy note in the README.

---

## 11. Local storage and the vault

Everything lives in `.tint/` (which has its own `.gitignore` of `*`): `tint.db` (SQLite) plus
vault metadata.

```sql
meta      (k PRIMARY KEY, v)                  -- schema version 2, vault id
envelopes (id PK, public, author, body)       -- already sealed or public
ops       (hash PK, grp, author, body)        -- signed
refs      (name, author, seq, body, PK(name, author))
pending   (id PK, body)                       -- join requests
trusted   (id PK)
private   (kind, k, ct, PK(kind, k))          -- AES-256-GCM under the vault key
```

`private` holds the device's private keys, unwrapped epoch keys, agent grants, the audit log and
the peer list. Nothing in it is stored in plaintext.

**The vault key** is never stored. It is derived from every configured **factor** (all of them
are required):

```
vault key = HKDF-SHA-384(salt = "tint/vault/v1/" ‖ vault id, ikm = factor₁ ‖ … ‖ factorₙ)
```

| Factor | Where the 32 bytes live |
|---|---|
| `keyring` | OS credential store (macOS Keychain, Windows Credential Manager, Linux Secret Service) |
| `hardware` | sealed by a non-exportable TPM 2.0 / Secure Enclave key (`--features hardware`) |
| `passphrase` | PBKDF2-HMAC-SHA-384 (600k) of `TINT_PASSPHRASE` |
| `env` | `TINT_VAULT_SECRET`, for ephemeral CI runners |
| `file` | `.tint/vault.key`, testing only |

`keyring+hardware` is the recommended pairing. The Secure Enclave can only do P-256 ECIES,
which a future quantum attacker could undo from a disk image. Adding a symmetric keyring
secret keeps the combination post-quantum.

A tint 0.1 store (pre-CNSA) is detected and refused with instructions. There is no migration.

---

## 12. Agents, `tint run` and the leak guard

**`tint run -- <cmd>`** decrypts the layers you can read and injects `KEY=value` pairs into the
child's environment. Secrets never touch disk. Output is **scrubbed by exact match**: tint knows
every value you can read, so it replaces each one (and its base64 form) with `‹KEY›` / `‹KEY:base64›` without guessing via regexes.

**Agents** are devices in the `Agent` tier. They have their own cards and can be added to groups
with a lease (`--ttl`). They never vote. A **grant** (`tint grant <agent> --keys A,B --ttl 15m`) narrows
what an agent's `tint run --grant <id>` sees, and enforces the following:

- only the granted keys are injected;
- scrubbing is forced;
- expiry is checked;
- every use is appended to the audit log.

**The leak guard.** Before `snapshot` writes the `code` layer, and before `publish`
declassifies anything, `leak_check` searches every file for every known secret value. If a
value appears (someone pasted `DATABASE_URL` into `config.ts`), the command refuses and names
the file, the key and the layer. This check is exact and cheap for the same reason scrubbing is.

**jj integration.** `tint jj-setup` sets the following:

- `aliases.secrets` so that `jj secrets …` runs tint;
- `snapshot.auto-track` to exclude secret globs, so jj itself never snapshots `.env` in
  plaintext.

`snapshot` records the current jj change id in each commit (`jj_change`), so tint history lines
up with jj history.

---

## 13. Command data flows

**`tint snapshot -m msg`**

1. `rotate_expired` (leases), then group the working files by policy layer.
2. Run the leak check on `code`.
3. For each layer:
   - choose its keys (`seal_for_layer`; refuse if tainted);
   - skip it if its tree is unchanged;
   - otherwise seal blobs, then the tree, then the commit, with keyed salts;
   - move `draft/code` or `<layer>`.

**`tint publish [--to group]`**

1. Run the leak check on your draft.
2. Walk the commit, its trees, blobs and parents, and re-seal each as public (or under the
   group). Ids don't change.
3. Move `code` or `review/<g>`.

**`tint checkout [--with-secrets]`** writes the readable `code` head to disk. With the flag, it
also writes each readable secret layer's head. Without it, secrets stay off disk (use
`tint run`).

**`tint group add prod bob --tier admin`**

1. Resolve Bob's card (a pending request or a known teammate).
2. Push `Add` with the current heads as parents.
3. If the quorum is greater than 1, it becomes a proposal and waits for `tint group approve`.
4. Once applied, the next heal issues a `Share` that wraps the current epoch to Bob.

**`tint group remove prod bob`**

1. Push `Remove` (a proposal if the quorum is greater than 1). Offboarding from several groups
   means one removal per group.
2. Once applied, Bob's epoch is tainted. The next heal issues a `Rekey` to the remaining members.
3. The UI lists what Bob could already read.

**`tint sync`**: run the mailbox cycle. Then, if a ticket is given, the iroh exchange. Each one
does absorb → `heal_all` → save → push.

---

## 14. Limits and open problems

These are documented honestly in the README and `docs/design.md`.

- **Op flooding (review F8).** A current member can create unbounded ops, and nothing stops
  them except removal. There are no rate limits and no compaction.
- **Rotation is forward-only.** Removed members keep what they already decrypted (§8).
- **No content merge.** Divergent layer heads are chosen, not merged.
- **Mailbox metadata.** The git remote sees sizes, counts, timing, ref names and author ids.
- **Clock-free, not clock-blind.** Lease expiry reads the local clock to *propose* removals.
  Correctness never depends on clocks agreeing.
- **Transport is classical.** iroh's QUIC is not post-quantum. Payloads are (§3).
- **Small scale.** Inventories are full lists, and every device replays every op. That is fine
  for a team, but not for an organization of thousands.
- **No external audit.** The crypto composition follows standards, but nobody independent has
  reviewed it.

---

## 15. Threat model

| Adversary | Can | Can't |
|---|---|---|
| Git host / mailbox | Withhold, delay, replay items; see metadata | Read secrets; forge ops, refs or envelopes; delete others' items without that being noticed in a later fetch |
| Network attacker | Observe that peers talk (classical QUIC) | Inject anything: every item is ML-DSA-signed |
| Removed member | Read what they already decrypted | Read anything sealed after the rekey; move refs; publish; write under new epochs |
| Malicious member | Read their groups' secrets; flood ops (F8); propose changes | Exceed their tier; skip quorum; add people without approval; vote as an agent |
| Agent | Use granted keys via `tint run` until expiry | See ungranted keys; see raw values in scrubbed output; approve anything |
| MITM at join time | One guess per pairing ceremony | Substitute a card without the people noticing mismatched codes |
| Stolen disk image | Ciphertext of `.tint/` | Open it without the vault factors (keyring / hardware / passphrase) |
| Future quantum computer | Break X25519/Ed25519 in iroh's transport | Break ML-KEM-1024 + ML-DSA-87 payloads |

The adversarial DeepSeek review (F1–F9) and its fixes are tabulated in
[docs/design.md §8](docs/design.md).

---

## 16. Testing strategy

`cargo test` runs 30 tests (`src/tests.rs`, plus mailbox tests in `src/mailbox.rs`):

- **Unit tests.** Key wrap round-trips and context binding, AEAD, card validation (garbage keys
  are rejected), safety-number stability across processes, policy routing.
- **Scenario tests.** Layers seal to the right groups. Publish flips seals without changing ids.
  The leak guard blocks snapshot and publish. Agent grants inject and scrub only granted keys.
- **DAG tests.**
  - Quorum 2 needs two distinct approvers.
  - Agents can't vote.
  - The subject is excluded from approving their own change.
  - Tiers cap grants.
  - Trickle-down removal.
  - Remove-wins voiding with genuinely concurrent ops.
  - A steward is always kept.
- **Randomized convergence.** 16 seeds × 120 steps of random adds, removes, approvals and
  partial syncs between devices, alternating quorum 1 and 2. After a full sync, every device
  must compute the same state, **every member must unwrap the current epoch, and no non-member
  can**.
- **Adversarial regressions.** One test per review finding:
  - rogue refs from non-members;
  - public envelopes from removed members;
  - lease shortcut abuse;
  - re-add after removal;
  - forged `Create` collisions;
  - malformed cards;
  - a mailbox that preserves rogue items without honoring them.
- **End to end.** `tint demo all` exercises the whole CLI. `docs/media/src/mailbox_session.sh`
  runs real binaries through async onboarding, reading, removal and rotation over a bare git
  remote.
