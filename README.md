<p align="center">
  <a href="docs/media/tint_explainer.mp4"><img src="docs/media/art/hero.jpg" alt="Alice and Bob, in clay, passing sealed boxes between their laptops. Click to watch the film." width="100%"></a>
</p>

<p align="center">
  <b>▶ <a href="docs/media/tint_explainer.mp4">Watch the film</a></b> (7 min: the idea, then one team's week with it) · <a href="https://github.com/iSparsh/tint/raw/main/docs/media/tint_explainer.mp4">download mp4</a> · <a href="ARCHITECTURE.md">architecture</a> · <a href="docs/design.md">design notes</a>
</p>

# tint

> [!WARNING]
> **tint is a research prototype. Don't use it for production secrets.** The cryptography uses
> vetted primitives (AWS-LC), but the protocol, the membership logic and the code built on them have
> not been audited. Treat this repository as a working answer to a question you can run, read
> and take apart. **Forks are encouraged:** take the implementation and add the features your team
> needs.

**tint makes secrets a layer of your repository instead of a place you keep them.** Every file is
routed by one small policy file into a layer: `code`, `dev`, `prod`, and so on. Each layer is
sealed so only its group can open it. The sealed layers then travel with the repo, peer to peer
over [iroh](https://iroh.computer) and through the git remote you already have, even to machines
that can't open them. A locked box is safe to hand to anyone. Joining a team means you get approved,
not handed a `.env` file. Leaving a team rotates the keys and tells you exactly which values to change.
AI agents get to *use* secrets without ever seeing them. Encryption follows the NSA's post-quantum
**CNSA 2.0** suite, because ciphertext that is copied everywhere has to outlive quantum computers.

## Contents

- [Why tint](#why-tint)
- [Requirements](#requirements)
- [Getting started](#getting-started)
- [How it works](#how-it-works)
  - [Layers and the policy file](#layers-and-the-policy-file)
  - [Sealing: who can open what](#sealing-who-can-open-what)
  - [Sharing: iroh and the git mailbox](#sharing-iroh-and-the-git-mailbox)
  - [Trust: pairing codes and safety numbers](#trust-pairing-codes-and-safety-numbers)
  - [Groups: a history every peer agrees on](#groups-a-history-every-peer-agrees-on)
  - [Leaving: rotation and the honest part](#leaving-rotation-and-the-honest-part)
  - [Keys on your disk](#keys-on-your-disk)
  - [AI agents](#ai-agents)
- [Doing things with tint](#doing-things-with-tint)
- [Options and configuration](#options-and-configuration)
- [Runnable demos](#runnable-demos)
- [Limits](#limits)
- [Contributing and forking](#contributing-and-forking)
- [Credits](#credits)

## Why tint

<img src="docs/media/art/why.jpg" alt="Bob, in clay, overwhelmed by a pile of sticky notes, chat bubbles and a padlocked vault" width="360" align="right">

**Bob joins a team on Monday.** He clones the repo and the app won't start: it needs a `.env`.
Someone pastes one into a Slack DM. It's from last month, so the payments key is stale.
Someone else sends the right one, and now that key sits in two chat logs forever. On Wednesday, Bob
gives an AI coding agent access to his terminal. It runs `env` while debugging, and the database
password goes into a model's context window. In March, Bob leaves. Nobody is quite sure which keys
he saw, so either nothing gets rotated or everything does.

None of this is anyone's fault. Secrets live in *places* (chat, password managers, vault servers,
CI settings), and a secret is only as safe as the place it currently sits. tint tries a different
idea: **make safety a property of the secret itself**, so it can travel anywhere.

As stories:

- **As a new teammate**, I want to clone, get approved once and run the app, **so that** nobody
  has to send me secrets and none land on my disk.
- **As a team lead**, I want adding someone to production to take two approvals, **so that** one
  compromised or careless admin can't hand out prod.
- **As the person offboarding a teammate**, I want to know exactly which live values they could
  read, **so that** I rotate those values and only those.
- **As a developer using AI agents**, I want my agent to run tests against the real database
  without the password ever reaching the model, **so that** a prompt injection can't leak it.
- **As a CI runner**, I want to pull production secrets from whichever teammate (or the git remote)
  is reachable, **so that** a deploy doesn't depend on one person's laptop being open.
- **As anyone**, I want ciphertext I share today to stay sealed against a quantum computer later,
  **so that** "record now, decrypt later" doesn't work.

## Requirements

| | |
|---|---|
| **Rust** | Recent stable with edition 2024 (developed on 1.100; `rustup update`). A C compiler for AWS-LC and SQLite (both bundled) |
| **OS** | Linux, macOS or Windows. Tested on Linux; macOS and Windows paths are written but not yet validated |
| **A key store** | One of: the OS keyring (Secret Service on Linux, Keychain, Credential Manager), a TPM 2.0 / Secure Enclave (`--features hardware`), a passphrase, or an env var for CI |
| **git** | For the git-remote mailbox (optional, recommended) |
| **jj** | Optional: `tint jj-setup` adds `jj secrets …` |
| **FIPS build** | Optional `--features fips`: needs `cmake` and Go at build time |

## Getting started

```sh
git clone https://github.com/iSparsh/tint && cd tint
cargo install --path .           # puts `tint` on your PATH
tint demo all                    # three narrated scenarios on loopback; nothing leaves your machine
```

Then in a project of your own:

```sh
cd my-project
tint init alice                  # device keys, sealed under your OS keyring (+ TPM with --features hardware)
tint group create dev            # you're the owner; epoch-1 key wrapped to you
tint snapshot                    # .env → layer dev (sealed), everything else → code (your private draft)
tint run -- npm run dev          # secrets go into the process environment, never onto disk
```

Invite a teammate, **live**:

```sh
alice$ tint serve --qr                       # prints a ticket (and a QR code)
bob$   tint init bob && tint join <ticket>   # both screens show the same 8-digit code
alice$ tint group add dev bob --code 1234-5678
bob$   tint sync && tint run -- npm run dev
```

…or **asynchronously**, through the git remote, with nobody online at the same time:

```sh
bob$   tint whoami --card                    # send the card any way; read the safety number aloud on a call
alice$ tint group add dev <bob's tintcard> --code "<bob's 60-digit safety number>" && tint sync
bob$   tint trust <alice's tintcard> --code "<alice's safety number>" && tint sync
```

<details>
<summary><b>See it: pairing a new teammate</b> (real output, animated)</summary>

<img src="docs/media/join.gif" alt="Bob is denied on first sync, joins with a pairing code, a wrong code is refused, the right one is approved" width="100%">

</details>

<details>
<summary><b>See it: onboarding through the git remote</b> (real output, animated)</summary>

<img src="docs/media/mailbox_session.gif" alt="Alice adds Bob by card and safety number, syncs to the git remote; Bob trusts Alice, syncs, and reads the secret" width="100%">

</details>

## How it works

The short version: **color means you can open it; frosted gray means you hold it but can't.**
For the full picture, see [ARCHITECTURE.md](ARCHITECTURE.md).

### Layers and the policy file

`tint.policy` routes every path to a layer. The first matching rule wins, and unmatched paths are `code`:

```text
**/.env*           -> dev
deploy/prod.env    -> prod
```

`code` starts as your **draft**, sealed to your device alone, until you `tint publish` it. Every
other layer is sealed to the **group** of the same name. There's no staging area: like jj,
`tint snapshot` records everything, and the policy decides confidentiality, not your memory.

<details>
<summary><b>Animated: files routed into layers, seen by three people</b></summary>

<img src="docs/media/layers.gif" alt="Four files slide through tint.policy into code, dev and prod boxes; the boxes turn frosted depending on who is looking" width="100%">

</details>

### Sealing: who can open what

Each group has an **epoch key**, a random AES-256 key. It is wrapped to every member with
**ML-KEM-1024 + ECDH P-384** (a hybrid combined with HKDF-SHA-384). Objects are sealed with
**AES-256-GCM** under per-object derived keys. Every envelope, group change and ref is signed
with **ML-DSA-87**. Object ids are SHA-384 of the plaintext with a keyed salt, so readers verify
integrity and outsiders can't guess short secrets from the id. Publishing keeps ids, so
declassifying code is a re-seal, not a rewrite.

### Sharing: iroh and the git mailbox

Ciphertext is safe to gossip, so **every teammate replicates every layer**, including the ones they
can't open. That's where availability comes from. Two channels:

- **iroh:** laptops dial each other by public key over QUIC, with NAT traversal and relay fallback.
  `tint serve` + `tint sync <ticket>`.
- **the git mailbox:** `tint sync` also pushes and pulls every sealed item to a hidden ref,
  `refs/tint/data`, on your git remote. It's an always-on peer every repo already has. The merge is
  a union that never deletes, and everything pulled is validated just like data from a peer.

<details>
<summary><b>Animated: direct sync, then the git remote covering for whoever is offline</b></summary>

<img src="docs/media/mailbox.gif" alt="Alice and Bob sync directly; Bob goes offline and Alice pushes to the git remote; Alice goes offline and Bob pulls, opening only what's his" width="100%">

</details>

### Trust: pairing codes and safety numbers

A ticket is only an address. Strangers who dial you get one thing: the **pairing ceremony**.
1. The joiner commits to a hash of their key before seeing yours, then reveals it.
2. Both screens show the same 8-digit code, but only if nobody swapped a key in between.

The commitment means a machine-in-the-middle gets one blind guess in 10⁸. Cards pasted out of
band are checked with a 60-digit **safety number** instead, as in Signal. After that:
- only **teammates** (members of groups you trust) can sync with you;
- every stored item must be signed by someone allowed to write it;
- a group nobody you trust has signed for is treated as a forgery and dropped.

### Groups: a history every peer agrees on

Group membership is a **signed DAG** of changes. Each change names the changes its author had
already seen. When two admins act while offline, the history forks instead of conflicting. Every
peer then sorts the same set of changes the same way (parents first, then clearance, seniority and
hash) and checks each one against the rules at its place in that order. That way everyone computes
the same members.

- **Tiers:** owner > admin > member > agent. You can only act on people at or below your level,
  and agents never vote.
- **Quorum:** each group has an approval count (`prod` defaults to 2). A change waits as a proposal
  until enough admins `tint group approve` it, and no keys move before that.
- **Trickle-down:** if every owner leaves, the admins inherit owner powers, still by quorum.
- **Remove wins:** anything a removed device did that the remover hadn't seen is voided.

<details>
<summary><b>Animated: a fork, the deterministic order, and a two-person approval</b></summary>

<img src="docs/media/dag.gif" alt="Alice and Bob add people concurrently; the DAG forks and merges; numbers show the fold order; a prod proposal waits for Bob's approval before a key goes to CI" width="100%">

</details>

<details>
<summary><b>Screenshot: <code>tint group log prod</code> after a two-person approval</b></summary>

<img src="docs/media/quorum.png" alt="Alice proposes adding CI to prod, 1 of 2 approvals; Bob approves; the group log lists each signed op" width="100%">

</details>

### Leaving: rotation and the honest part

Removing someone starts a new epoch wrapped only to those who remain, and from then on new
content is sealed to it. But **no system can make someone forget a secret they already saw**. So
tint doesn't pretend. It lists exactly which *live* values the removed person could read, and
`tint status` keeps flagging them until they change.

<details>
<summary><b>Animated and screenshot: offboarding</b></summary>

<img src="docs/media/rotation.gif" alt="Bob is removed; a new epoch key goes to Alice and Carol; new secrets are frosted to Bob; tint lists what to rotate" width="100%">

<img src="docs/media/offboard.png" alt="tint group remove output with the rotation list" width="100%">

<img src="docs/media/art/offboard.jpg" alt="Clay Bob waves goodbye with a box while a padlock changes color" width="420">

</details>

### Keys on your disk

Nothing secret is stored in the clear. `.tint/tint.db` (SQLite) holds the replicated items, which
are already sealed. Your private rows (device keys, grants, audit log) are encrypted under a
**vault key** that is never stored: it's derived from every factor you configure.

| factor | where its secret lives |
|---|---|
| `keyring` | macOS Keychain · Windows Credential Manager · Linux Secret Service |
| `hardware` | a non-exportable TPM 2.0 / Secure Enclave key (`--features hardware`) |
| `passphrase` | PBKDF2-HMAC-SHA-384 of `TINT_PASSPHRASE` |
| `env` | `TINT_VAULT_SECRET`, for CI runners |
| `file` | `.tint/vault.key`, tests and demos only |

The default is `hardware + keyring` when both exist. A Secure Enclave only speaks P-256, which a
future quantum computer could break, so pairing it with the keyring's symmetric protection keeps
the vault post-quantum.

### AI agents

<img src="docs/media/art/agent.jpg" alt="A clay robot types at a terminal; a key on screen becomes a tag" width="320" align="right">

An agent gets a **grant**, not a secret: these keys, until then (`tint grant claude --keys
DATABASE_URL --ttl 15m`). `tint run --grant …` injects only the granted keys and **scrubs every
known secret value from the output by exact match**, including base64. The agent sees
`‹DATABASE_URL›`, never the value. Files are guarded too: a snapshot refuses to put a known secret
value into `code`. A remote agent can instead be its own device in a narrow group on a lease. When
the lease ends, the next admin write proposes removing it (applied at once in a quorum-1 group),
and the group rotates.

<details>
<summary><b>See it: a prompt-injected agent tries to exfiltrate</b> (real output, animated)</summary>

<img src="docs/media/agent.gif" alt="An agent runs tests through a grant; then tries env | grep and base64; every value comes out as a placeholder" width="100%">

</details>

<details>
<summary><b>Screenshot: the leak guard refusing a pasted key</b></summary>

<img src="docs/media/leak.png" alt="tint snapshot refuses because a secret value would land in the code layer" width="100%">

</details>

<br clear="right">

## Doing things with tint

| I want to… | do this |
|---|---|
| start using tint in a repo | `tint init <name>`, `tint group create dev`, `tint snapshot` |
| run my app with secrets | `tint run -- <cmd>` (add `--scrub` to redact values from output) |
| see what's going on | `tint status`: layers, readability, groups, proposals, join requests, values to rotate |
| invite someone (live) | `tint serve --qr` → they `tint join <ticket>` → `tint group add dev <name> --code <code>` |
| invite someone (async) | exchange `tint whoami --card`, verify safety numbers, `tint group add` / `tint trust`, `tint sync` |
| add someone to a second group | `tint group add prod bob --tier admin` (known teammates need no new code) |
| require two approvals | `tint group create prod` (defaults to 2) or `tint group quorum <g> 2`; others run `tint group approve <g> <id>` |
| offboard someone | `tint group remove <g> <name>`, rotate what it lists, `tint snapshot`, `tint sync` |
| let an agent use a key | `tint grant <agent> --keys A,B --ttl 15m` → `tint run --grant <id> -- <cmd>` |
| set up CI | `tint init ci --keystore env` (prints `TINT_VAULT_SECRET` once), have it join, then `tint sync && tint run --scrub --layer prod -- ./deploy.sh` |
| share code | `tint publish` (to everyone) or `tint publish --to reviewers` |
| use it from jj | `tint jj-setup`, then `jj secrets status`, `jj secrets run -- cargo test` |

<details>
<summary><b>Screenshot: <code>tint status</code></b></summary>

<img src="docs/media/status.png" alt="tint status showing layers, masked values, a group with its quorum, and a pending join request with its code" width="100%">

</details>

## Options and configuration

<details>
<summary><b>Every command</b></summary>

| command | what it does | options |
|---|---|---|
| `init <name>` | create a repo here with a fresh device identity | `--keystore keyring,hardware,passphrase,env,file` |
| `whoami` | device id and safety number | `--card` prints your shareable card |
| `join <ticket>` | pairing ceremony with someone's `tint serve` | `--code <NNNN-NNNN>`, `--local` |
| `trust <tintcard>` | trust a pasted card after checking its safety number | `--code "<60 digits>"` |
| `vault` | where the vault key comes from; what's available here | |
| `group create <g>` | new group, you're its owner | `--quorum N` |
| `group add <g> <who>` | add a join request, a known teammate or a pasted card | `--tier owner\|admin\|member\|agent`, `--admin`, `--ttl 1h`, `--code` |
| `group remove <g> <who>` | remove; rotates and lists exposed values | |
| `group approve <g> <id>` | approve a pending proposal | |
| `group tier <g> <who> <tier>` | change someone's tier | |
| `group quorum <g> <n>` | change the approval count | |
| `group leave <g>` | leave yourself | |
| `group log <g>` / `group ls` | history in fold order / members and proposals | |
| `snapshot` (`s`) | record the working copy into layers | `-m <message>` |
| `status` (`st`) | layers, groups, proposals, exposures | |
| `log [layer]` | history of a layer | |
| `publish` | declassify your draft code | `--to <group>` |
| `checkout` | write published code to disk | `--with-secrets` |
| `env` | keys you can read | `--show` |
| `run -- <cmd>` | run with secrets in the environment | `--grant <id>`, `--scrub`, `--layer <l>`, `--no-snapshot` |
| `grant <agent>` | capability for an agent | `--keys A,B`, `--ttl 15m` |
| `audit` | every secret use on this device | |
| `serve` | serve this repo over iroh | `--local`, `--qr` |
| `sync [ticket]` | sync with peers and the git mailbox | `--local`, `--no-mailbox` |
| `mailbox [remote]` | sync with the git mailbox only | |
| `jj-setup` | `jj secrets` alias, keep secrets out of jj snapshots | |
| `demo dev\|agent\|ship\|all` | narrated runnable scenarios | `--dir <path>` |

</details>

<details>
<summary><b>Environment variables and build features</b></summary>

| variable | effect |
|---|---|
| `TINT_KEYSTORE` | default factors for `tint init`, e.g. `keyring` or `passphrase,keyring` |
| `TINT_PASSPHRASE` | the `passphrase` factor |
| `TINT_VAULT_SECRET` | the `env` factor (CI) |
| `TINT_MAILBOX` | git remote for the mailbox; `off` disables it (default: `origin`, else the first remote) |
| `TINT_ROOT` | repo root (also honors `JJ_WORKSPACE_ROOT`) |

| cargo feature | effect |
|---|---|
| `hardware` | TPM 2.0 / Secure Enclave vault factor |
| `hardware-linux-tpm` | talk to the Linux TPM directly (needs tpm2-tss and `/dev/tpmrm0` access) |
| `fips` | link the FIPS 140-3 validated AWS-LC module |

</details>

<details>
<summary><b>Choosing a mailbox remote (read this for public repos)</b></summary>

Whoever can read the git remote sees the mailbox's metadata: item sizes, group names, member
cards (device names and public keys), the membership history and timing. They never see a
secret value. On a **public** repo that metadata is public. Point `TINT_MAILBOX` at a private
remote, or set `TINT_MAILBOX=off` and sync over iroh only. Git's access control, not tint, decides
who can pull, so a removed member with repo access still fetches new ciphertext (which they can't open).

</details>

## Runnable demos

`tint demo all` runs three narrated scenarios. Every peer is a real repo with a real iroh endpoint
on loopback.

1. **The dev loop:**
   - Bob is denied, pairs with a code, and is approved.
   - A wrong code is refused.
   - He runs the app with secrets never written to disk.
   - The leak guard catches a pasted key.
2. **AI agents:**
   - Grants, output scrubbing (including base64), and the file leak guard.
   - A remote sandbox agent on a lease that ends by rotation.
3. **Shipping:**
   - `prod` needs two approvals.
   - CI pulls from Bob while Alice is offline and deploys with scrubbed logs.
   - Bob leaves: rotation lists, and nobody syncs with him again.

## Limits

This is a prototype. The [design notes](docs/design.md) and [ARCHITECTURE.md](ARCHITECTURE.md)
cover these in depth:
- **Unaudited.** An [adversarial review](docs/design.md#8-adversarial-review-2026-12-19) found and fixed real bugs; there will be more.
- **Revocation isn't retroactive.** tint tells you what to rotate; it can't make anyone forget.
- **Grants are enforced on the agent's own machine.** An agent running as your OS user can reach
  the keyring as `tint` does. A separate broker process is future work.
- **The iroh transport isn't CNSA** (ed25519, X25519MLKEM768). Confidentiality comes from the envelope layer, which is.
- **Group names are first-come**; collisions are reported, not resolved.
- **No multi-device people**, no conflict UI for divergent layer heads, no range-based set reconciliation.
- **Platform validation:** tested on Linux with the Secret Service keyring. TPM, Secure Enclave,
  macOS Keychain and Windows are written but untested.

## Contributing and forking

**Fork it.** tint is meant to be a starting point. Good directions:
- a real jj backend for the `code` layer;
- an MLS-based group key agreement for forward secrecy;
- a `tint broker` daemon so agents never share a filesystem with keys;
- multi-device identities;
- per-OS validation.

`cargo test` runs 30 tests, including a randomized convergence test and regression tests for every
review finding. `tint demo all` should stay green. Issues and pull requests are welcome, but
expect research-project pace.

## Credits

- Built on [iroh](https://iroh.computer), [AWS-LC](https://github.com/aws/aws-lc-rs),
  [SQLite](https://sqlite.org) and the idea behind [jj](https://github.com/jj-vcs/jj).
- Inspired by [Theo's "Why can't we commit .env files?"](https://www.youtube.com/shorts/vgdpLKxS8dY),
  and by the design ideas in [FactorSeal](https://github.com/cachix/factorseal) and
  [Bitwarden's device login](https://bitwarden.com/help/log-in-with-device/).
- The film and illustrations are AI-generated claymation; see [video/README.md](video/README.md)
  for every tool and cost.
