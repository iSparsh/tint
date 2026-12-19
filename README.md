<img src="assets/icon.svg" width="64" height="64" alt="">

# tint

**A playground for one idea: confidentiality should be a property of content, not of places.**

Today a secret's safety depends on *where* it is: which vault, which repo, which branch, which
Slack DM. tint makes it depend on *what* it is. Every file in the working copy is routed by a
policy to a **layer**. Each layer is sealed to the people allowed to read it. Every peer
syncs every envelope to every teammate over iroh, because ciphertext is safe to pass around.
There is no vault, no server, no push. "Publishing" just flips who can read an object (its
ACL), and the object's id doesn't change.

```
working copy ──snapshot──▶  code  layer → draft, sealed to your device → `publish` → public
               (tint.policy) dev   layer → sealed to group:dev   (ML-KEM-1024 + P-384, CNSA 2.0)
                             prod  layer → sealed to group:prod
                                    │
                         autoshare over iroh (every teammate, every envelope)
```

It came out of [Theo's "Why can't we commit .env files?"](https://www.youtube.com/shorts/vgdpLKxS8dY)
and a reply about per-revision ACLs on top of jj with p2p autosharing.

## Try it: three runnable prototypes

```sh
cargo run -- demo dev     # 1. clone → get approved → just run. no .env on disk, ever
cargo run -- demo agent   # 2. AI agents use secrets without seeing them
cargo run -- demo ship    # 3. CI is just another peer; offboarding tells you what to rotate
cargo run -- demo         # all three
```

Every peer in a demo is a real repo directory with a real iroh endpoint (loopback, relays off),
and every step goes through the same code as the CLI. The repos are left on disk afterwards so you
can `cd` into them and look around.

### 1 · The dev loop (`demo dev`)
- Alice runs `tint snapshot`. tint.policy sends `.env` to layer `dev` (sealed to the group) and
  everything else to `code` (a draft only her device can read). There's no `add` and no staging.
- Bob's first `tint sync` is refused: strangers get nothing. He runs `tint join <ticket>`, a pairing
  ceremony after which both screens show the same 8-digit code. Alice runs
  `tint group add dev bob --code 1954-0847`; a mismatched code (a swapped key) is refused. Bob syncs
  and runs `tint run -- pnpm dev`: the secrets go into the process environment and never touch disk.
- Bob pastes a live key into `src/config.ts`. Snapshot refuses with *"contains the value of
  STRIPE_KEY"*. This is an exact match: tint knows every value Bob can read, so it doesn't need
  regex heuristics.

### 2 · AI agents (`demo agent`)
- **Local agent** (e.g. Claude Code on your laptop): `tint grant claude --keys DATABASE_URL --ttl 15m`.
  The agent runs commands with `tint run --grant …`. Only the granted keys are injected, and output
  is scrubbed so the model's context sees `‹DATABASE_URL›`, never the value (base64 forms too).
  Files are the other way out (`env > debug.log`), and the leak guard catches those at snapshot.
  Agent work stays a draft until a human runs `publish`, so review means declassification.
  Every use goes to `tint audit`.
- **Remote agent** (a cloud sandbox): it gets its own device, is added to a narrow group (`agents`)
  holding test-only keys, on a **lease**. When the lease expires, the next admin write removes it
  and starts a new epoch. You can't take a key back, so leases end by rotation.

### 3 · Shipping (`demo ship`)
- `prod` needs **two approvals** for membership changes. Bob co-admins it. Alice proposes adding the
  CI runner; nothing is wrapped to CI until Bob syncs and runs `tint group approve prod <id>`.
  `tint group log prod` shows the signed op DAG in the order every peer folds it.
- Alice closes her laptop, and CI pulls everything **from Bob**. Availability comes from any teammate.
- CI deploys with `tint run --scrub --layer prod -- sh deploy.sh`, and the logs show `‹STRIPE_KEY›`.
- Bob leaves: `tint group remove dev bob` (and `prod`, where he can't vote on his own removal, so
  Alice's approval is 1 of 1) starts a new epoch and prints **what Bob could read that is still live**. `tint status` keeps flagging those values (`⚠ seen by removed member bob — rotate`)
  until they change. Replication to Bob also stops: neither Alice nor CI will sync with him again.

## Use it by hand

```sh
cargo install --path .              # puts `tint` on PATH
cd my-project && tint init alice    # device keys, sealed under your OS keyring (+ TPM with --features hardware)
tint group create dev
tint snapshot                       # alias: tint s
tint publish                        # declassify your draft code
tint serve --qr                     # prints a ticket (relays on: works across NATs)

# on a teammate's machine
tint init bob && tint join <ticket> # pairing ceremony: compare the 8-digit code
# alice: tint status → tint group add dev bob --code NNNN-NNNN
tint sync && tint checkout && tint run -- npm run dev
```

**No one online? The git remote is the mailbox.** `tint sync` also pushes and pulls every sealed,
signed item to a hidden ref, `refs/tint/data`, on the repo's git remote (`origin` by default;
`TINT_MAILBOX=<remote>` to pick another, `TINT_MAILBOX=off` or `--no-mailbox` to skip;
`tint mailbox` syncs with it alone). Laptops still talk directly over iroh when they can. The git
host only ever stores ciphertext, and every item is validated on the way in, exactly as from a peer.
Onboarding can be fully asynchronous too:

```sh
bob$   tint whoami --card               # sends the card any way; reads the safety number over a call
alice$ tint group add dev <tintcard> --code "<bob's 60-digit safety number>" && tint sync
bob$   tint trust <alice's tintcard> --code "<alice's safety number>" && tint sync
```

Groups: `group create <g> [--quorum N]` (prod defaults to 2), `group add <g> <who> [--tier owner|admin|member|agent] [--ttl 1h]`,
`group remove`, `group approve <g> <proposal>`, `group tier`, `group quorum`, `group leave`, `group log <g>`, `group ls`.

Other commands: `status`, `log [layer]`, `env [--show]`, `grant`, `audit`,
`vault` (where the vault key comes from), `whoami [--card]` (safety number; a pasted card is added
with `--code "<their 60-digit safety number>"`).

### Where keys live

Nothing secret is stored in the clear. `.tint/tint.db` (SQLite) holds replicated rows (already
sealed and signed) and private rows (device keys, grants, audit, peers) encrypted under a **vault
key**. The vault key is never stored: it's derived from every configured factor (`--keystore`):

| factor | where its 32 bytes live |
|---|---|
| `keyring` (default) | macOS Keychain · Windows Credential Manager · Linux Secret Service |
| `hardware` | sealed by a non-exportable TPM 2.0 / Secure Enclave key (`--features hardware`) |
| `passphrase` | PBKDF2-HMAC-SHA-384 of `TINT_PASSPHRASE` |
| `env` | `TINT_VAULT_SECRET`, for CI runners |
| `file` | `.tint/vault.key`, tests and demos only |

### With jj

```sh
tint jj-setup
jj secrets status            # = tint status
jj secrets run -- cargo test
```

`jj-setup` adds a `jj secrets` alias (`jj util exec`). It also sets `snapshot.auto-track` so jj
**never snapshots `.tint/` or any path tint.policy marks as secret**. Without that, jj's automatic
working-copy snapshot would commit your `.env` (and your device key) the first time you run any jj
command. That really happened while building this. tint commits also record the jj change id
they were taken alongside (`tint log dev` → `jj:qxlypmkl…`).

## How it works

| Piece | Choice | Why |
|---|---|---|
| Identity | Per device: ML-DSA-87 signing key (id = SHA-384 of it), ML-KEM-1024 + P-384 keys, and an ed25519 iroh endpoint, all bound in one signed **card** | Peers check that the card's endpoint is the one QUIC authenticated |
| Crypto | **CNSA 2.0** via AWS-LC: ML-KEM-1024 (+ P-384 hedge) → HKDF-SHA-384 → AES-256-GCM wraps epoch keys; objects are AES-256-GCM under a per-object derived key; ML-DSA-87 signs ops, refs and envelopes | Ciphertext is autoshared everywhere, so it has to survive harvest-now-decrypt-later. `--features fips` links the FIPS 140-3 module |
| Transport | iroh QUIC (offers X25519MLKEM768). Defense in depth only | Dial by public key, NAT traversal, relay fallback |
| Object ids | `SHA-384(plaintext)`, where the plaintext includes an HMAC-SHA-384 **keyed salt** | Readers check integrity after decrypting. Outsiders can't brute-force short secrets from the id. The id stays the same when published |
| Groups | A signed op **DAG** per group, folded in a deterministic order (topological; concurrent ops by tier, seniority, hash). Tiers owner > admin > member > agent; per-group **quorum**; authority **trickles down** when a tier empties; **remove wins** over a removed device's unseen ops | Concurrent admins fork instead of conflicting, and every peer with the same ops computes the same members. Keys are a derived obligation: if anyone outside the group holds the current epoch, the next member to write rekeys; members lacking keys get them shared |
| Labels | An envelope is sealed under a set of keys, and all of them are needed | Intersection of readers. A draft = your self key; a layer = its group's current epoch |
| Trust | Self + devices verified by pairing code / safety number, then (to a fixpoint) members of groups one of them signed for | A group no trusted device ever signed for is a forgery and is dropped |
| Sync | Teammates only. Exchange inventories, send what the other side lacks; every envelope must be signed by a device allowed to write it | Strangers get the pairing ceremony and nothing else |

Code: [crypto.rs](src/crypto.rs) · [vault.rs](src/vault.rs) · [store.rs](src/store.rs) · [model.rs](src/model.rs) ·
[group.rs](src/group.rs) · [repo.rs](src/repo.rs) · [sync.rs](src/sync.rs) · [run.rs](src/run.rs) · [demo.rs](src/demo.rs) ·
[tests.rs](src/tests.rs) (`cargo test`: strangers, tampering, non-member writes, forged ops and refs, removal,
leak guard, publish, hybrid-wrap binding, sealed private rows, pairing codes, concurrent forks, mutual removal,
remove-wins voiding, prod quorum, trickle-down, and a randomized test where replicas make concurrent changes
over random partial syncs and must converge to identical state with clean keys).
Design notes (storage, crypto, trust, membership DAG, quorum, relays): [docs/design.md](docs/design.md).

## Honest limits (it's a playground)

- **Revocation can't be retroactive.** A removed member keeps whatever they already decrypted.
  tint's answer is to tell you exactly what to rotate, not to pretend.
- **Grants are enforced by the agent's own machine.** An agent running as your OS user can ask the
  OS keyring for the vault factor just as `tint` does. A real broker would be a separate process or
  user, or a remote device with a narrow group (prototype 2b).
- **The iroh transport is not CNSA** (ed25519 / X25519MLKEM768). Confidentiality and integrity come
  from the envelope layer, which is.
- **Group names are first-come.** A verified member could create a group named `prod` before you do,
  and two founders creating the same name before syncing keep separate groups. Fix: name groups by
  genesis hash, with names bound by a repo-level root group.
- **No timelocked devolution yet.** Authority trickles down only when a tier is actually empty; taking
  over from owners who are present but unresponsive needs trusted time (op timestamps are
  author-claimed, which is also why ending a lease needs the normal quorum).
- **Teammates are trusted with `code`.** Any current teammate can publish to `code` (as anyone with
  push access can push to git). Secret layers only move by members of their group.
- **Metadata is visible to anyone holding envelopes:** sizes, labels (group + epoch), ref names, timing.
  With the git mailbox that means anyone who can read the repo, plus member cards (device names and
  public keys) and the membership DAG. **Use a private remote**; on a public repo, set `TINT_MAILBOX=off`
  or point it at a private one. Git's own access control also decides who can *pull*: a removed
  member with repo access still fetches new ciphertext (which they can't open).
- **No multi-device people yet** (a person = one device). There's no conflict UI for divergent layer
  heads (it picks a descendant, else the newest). Sync sends whole inventories rather than doing
  range-based set reconciliation.
- **Scrubbing is exact-match** on raw values and base64. Other encodings or partial leaks get past
  it. The file leak guard needs values of 8 characters or more.

## Where this could go

- **A real jj backend.** Today the `code` layer is tint's own little VCS. jj's storage is pluggable,
  so the `code` layer could *be* jj commits, with `publish` as jj's push.
- Proper group key agreement (MLS / OpenMLS) for forward secrecy and many devices per person.
- `tint broker`: a long-running local daemon that agents talk to over a socket, so they never share
  a filesystem with the keys.
- A `tint serve --blind` mode for an always-on box that holds ciphertext for teams without a git
  remote.
