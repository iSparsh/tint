mod crypto;
mod demo;
mod group;
mod mailbox;
mod model;
mod repo;
mod run;
mod store;
mod sync;
#[cfg(test)]
mod tests;
mod ui;
mod vault;

use std::path::PathBuf;

use anyhow::{Context, Result, anyhow, bail};
use clap::{Parser, Subcommand};

use crate::crypto::{Card, DeviceId};
use crate::group::Tier;
use crate::vault::Factor;
use crate::repo::Repo;
use crate::ui::*;

/// tint: a peer-to-peer, post-quantum-sealed store where confidentiality is a property of content.
#[derive(Parser)]
#[command(version, about)]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    /// Create a repo here with a fresh device identity.
    Init {
        name: String,
        /// Vault factors, all required to open this repo's keys: keyring, hardware, passphrase, env, file.
        /// Default: hardware + keyring where available.
        #[arg(long)]
        keystore: Option<String>,
    },
    /// Show this device's id, safety number and (with --card) its public card.
    Whoami {
        #[arg(long)]
        card: bool,
    },
    /// First contact with a teammate: run the pairing ceremony against their `tint serve` ticket.
    Join {
        ticket: String,
        /// The pairing code shown on the inviter's screen (skips the interactive prompt).
        #[arg(long)]
        code: Option<String>,
        #[arg(long)]
        local: bool,
    },
    /// Trust a teammate's pasted `tintcard…` after checking their 60-digit safety number
    /// (read to you over a channel you trust). The offline alternative to `tint join`.
    Trust {
        card: String,
        #[arg(long)]
        code: Option<String>,
    },
    /// Where this repo's vault key comes from, and what's available on this machine.
    Vault,
    /// Manage groups (each secret layer is sealed to the group of the same name).
    #[command(subcommand)]
    Group(GroupCmd),
    /// Record the working copy. Files are routed to layers by tint.policy; there is no staging.
    #[command(alias = "s")]
    Snapshot {
        #[arg(short, long, default_value = "snapshot")]
        message: String,
    },
    /// Layers, heads, readability, groups, exposures, join requests.
    #[command(alias = "st")]
    Status,
    /// History of a layer.
    Log {
        #[arg(default_value = "draft/code")]
        layer: String,
    },
    /// Declassify your draft code: to the world, or to a review group.
    Publish {
        #[arg(long)]
        to: Option<String>,
    },
    /// Write the latest published code into the working copy.
    Checkout {
        /// Also write secret layers to disk (prefer `tint run`).
        #[arg(long)]
        with_secrets: bool,
    },
    /// List env keys you can read (values masked unless --show).
    Env {
        #[arg(long)]
        show: bool,
    },
    /// Run a command with secrets injected into its environment, never on disk.
    Run {
        /// Run as an agent under this grant: only granted keys, forced scrubbing, audited.
        #[arg(long)]
        grant: Option<String>,
        /// Redact every known secret value from the output.
        #[arg(long)]
        scrub: bool,
        /// Only inject these layers.
        #[arg(long = "layer")]
        layers: Vec<String>,
        #[arg(long)]
        no_snapshot: bool,
        #[arg(trailing_var_arg = true, required = true)]
        cmd: Vec<String>,
    },
    /// Issue an agent a capability to use specific keys for a while.
    Grant {
        agent: String,
        #[arg(long, value_delimiter = ',')]
        keys: Vec<String>,
        #[arg(long, default_value = "15m")]
        ttl: String,
    },
    /// Every secret use on this device.
    Audit,
    /// Serve this repo to peers over iroh (autoshare). Prints a ticket.
    Serve {
        #[arg(long)]
        local: bool,
        /// Also print the join command as a QR code (scan it to move the ticket to another device).
        #[arg(long)]
        qr: bool,
    },
    /// Sync with a peer (ticket), or with every peer synced before, plus the git mailbox.
    Sync {
        ticket: Option<String>,
        #[arg(long)]
        local: bool,
        /// Skip the git mailbox (`refs/tint/data` on the repo's git remote).
        #[arg(long)]
        no_mailbox: bool,
    },
    /// Sync with the git mailbox only: sealed items under the hidden ref `refs/tint/data`
    /// on a git remote, the always-on peer every repo already has.
    Mailbox {
        /// Remote to use (default: $TINT_MAILBOX, else `origin`, else the first remote).
        remote: Option<String>,
    },
    /// Wire tint into this jj repo: `jj secrets …` alias + keep secret paths out of jj snapshots.
    JjSetup,
    /// Narrated, runnable scenarios: dev | agent | ship | all
    Demo {
        #[arg(default_value = "all")]
        which: String,
        #[arg(long)]
        dir: Option<PathBuf>,
    },
}

#[derive(Subcommand)]
enum GroupCmd {
    Create {
        name: String,
        /// Approvals needed for membership changes (default: 2 for `prod`, 1 otherwise).
        #[arg(long)]
        quorum: Option<u8>,
    },
    /// Add a device: a pending join request (id prefix or name) or a `tintcard…` string.
    Add {
        group: String,
        who: String,
        /// owner | admin | member | agent
        #[arg(long, default_value = "member")]
        tier: String,
        /// Shorthand for --tier admin.
        #[arg(long)]
        admin: bool,
        /// Lease: membership ends (and the group rotates) after this long, e.g. 1h.
        #[arg(long)]
        ttl: Option<String>,
        /// The pairing code both screens showed (join request), or the 60-digit safety
        /// number of a pasted `tintcard…`, read to you over a channel you trust.
        #[arg(long)]
        code: Option<String>,
    },
    Remove { group: String, who: String },
    /// Approve another admin's pending proposal (id prefix from `tint group ls`).
    Approve { group: String, proposal: String },
    /// Change a member's tier (owner | admin | member | agent).
    Tier { group: String, who: String, tier: String },
    /// Change how many approvals membership changes need.
    Quorum { group: String, n: u8 },
    /// Leave a group yourself.
    Leave { group: String },
    /// The group's op history in its deterministic order.
    Log { group: String },
    Ls,
}

pub fn parse_duration(s: &str) -> Result<u64> {
    let (num, unit) = s.split_at(s.find(|c: char| !c.is_ascii_digit()).unwrap_or(s.len()));
    let n: u64 = num.parse().with_context(|| format!("bad duration `{s}`"))?;
    Ok(n * match unit {
        "" | "s" => 1,
        "m" => 60,
        "h" => 3600,
        "d" => 86400,
        _ => bail!("bad duration unit in `{s}` (use s/m/h/d)"),
    })
}

pub fn card_string(c: &Card) -> String {
    crypto::encode_b32("tintcard", &postcard::to_stdvec(c).unwrap())
}

fn digits(s: &str) -> String {
    s.chars().filter(|c| c.is_ascii_digit()).collect()
}

/// Find the card to add and check the human verification that goes with it.
pub fn resolve_card(repo: &Repo, who: &str, code: Option<&str>) -> Result<Card> {
    if who.starts_with("tintcard") {
        let card: Card = postcard::from_bytes(&crypto::decode_b32("tintcard", who)?)?;
        if !card.verify() {
            bail!("that card's signature doesn't verify; it was altered");
        }
        let fp = crypto::fingerprint(&card);
        match code {
            Some(c) if digits(c) == digits(&fp) => return Ok(card),
            Some(_) => bail!("safety number mismatch: this is NOT the card {} has. Don't add it.", card.name),
            None => bail!(
                "a pasted card must be verified. Ask {} to read you their safety number (`tint whoami`) and pass it:\n  --code \"{fp}\"",
                card.name
            ),
        }
    }
    let mut hits = repo.store.pending.values().filter(|p| hex::encode(p.card.id).starts_with(who) || p.card.name == who);
    let Some(p) = hits.next() else {
        // Not a join request: maybe a teammate we already verified (e.g. adding them to a second group).
        let anchors = repo.anchors();
        let mut known: Vec<Card> = repo
            .groups()
            .into_iter()
            .flat_map(|g| g.members.into_values().map(|m| m.card))
            .filter(|c| anchors.contains(&c.id) && (hex::encode(c.id).starts_with(who) || c.name == who))
            .collect();
        known.sort_by_key(|c| c.id);
        known.dedup_by_key(|c| c.id);
        return match known.len() {
            0 => bail!("no pending join request or known teammate matches `{who}` (new people run `tint join <your ticket>`)"),
            1 => Ok(known.remove(0)),
            _ => bail!("`{who}` is ambiguous; use an id prefix"),
        };
    };
    if hits.next().is_some() {
        bail!("`{who}` is ambiguous");
    }
    let expected = p.code.as_deref().context("join request has no pairing code")?;
    match code {
        Some(c) if digits(c) == digits(expected) => Ok(p.card.clone()),
        Some(_) => bail!("pairing code mismatch: someone may be impersonating {}. Ask them to `tint join` again.", p.card.name),
        None => bail!("confirm the pairing code {} sees on their screen: --code <NNNN-NNNN>", p.card.name),
    }
}

/// The mailbox remote: explicit, else $TINT_MAILBOX (`off` disables it), else the repo's default remote.
fn mailbox_remote(repo: &Repo, explicit: Option<String>) -> Option<String> {
    match explicit.or_else(|| std::env::var("TINT_MAILBOX").ok()) {
        Some(r) if r == "off" => None,
        Some(r) => Some(r),
        None => mailbox::default_remote(repo),
    }
}

fn mailbox_line(r: &mailbox::MailboxReport) {
    ui::absorbed(&format!("mailbox {}", r.remote), &r.pulled);
    if r.pulled.rejected > 0 && r.pulled.ops + r.pulled.envs == 0 {
        note("the mailbox holds items from devices you haven't verified; first contact: `tint join <ticket>` or `tint trust <tintcard> --code <safety number>`");
    }
    if r.pushed > 0 {
        note(&format!("pushed {} sealed item(s) to {}:refs/tint/data", r.pushed, r.remote));
    }
}

fn resolve_member(repo: &Repo, group: &str, who: &str) -> Result<DeviceId> {
    let st = repo.group(group).with_context(|| format!("no group `{group}`"))?;
    st.members
        .values()
        .find(|m| hex::encode(m.card.id).starts_with(who) || m.card.name == who)
        .map(|m| m.card.id)
        .ok_or_else(|| anyhow!("`{who}` is not a member of `{group}`"))
}

#[tokio::main]
async fn main() {
    if let Err(e) = real_main().await {
        bad(&format!("{e:#}"));
        std::process::exit(1);
    }
}

async fn real_main() -> Result<()> {
    let cli = Cli::parse();
    match cli.cmd {
        Cmd::Init { name, keystore } => {
            let factors = keystore.map(|k| Factor::parse_list(&k)).transpose()?;
            let repo = Repo::init(&std::env::current_dir()?, &name, factors)?;
            ok(&format!("initialized tint repo as {} ({})", name, crypto::short(repo.me())));
            note(&format!("device keys: ML-DSA-87 + ML-KEM-1024 + P-384, sealed in .tint/tint.db under a vault key from: {}", repo.vault.describe()));
            if repo.vault.factors.contains(&Factor::File) {
                bad("keystore `file` keeps the vault key next to the data: fine for tests, no protection at rest");
            }
            note("wrote tint.policy (edit it to route paths to layers)");
            note("next: `tint group create dev`, then `tint snapshot`");
        }
        Cmd::Whoami { card } => {
            let repo = Repo::discover()?;
            println!("{} {}", repo.device.name, hex::encode(repo.me()));
            println!("safety number: {}", crypto::fingerprint(&repo.device.card()));
            if card {
                println!("{}", card_string(&repo.device.card()));
            }
        }
        Cmd::Join { ticket, code, local } => {
            let mut repo = Repo::discover()?;
            let addr = sync::parse_ticket(&ticket)?;
            let ep = sync::endpoint(&repo.device, local).await?;
            let (card, pair) = sync::join(&ep, &repo, addr.clone()).await?;
            ep.close().await;
            println!("\n  pairing code  {B}{pair}{R}   (inviter: {})\n", card.label());
            let confirmed = match code {
                Some(c) => digits(&c) == digits(&pair),
                None => ui::confirm(&format!("does {}'s screen show {pair}?", card.name))?,
            };
            if !confirmed {
                bail!("pairing code mismatch: not trusting {}. Someone may be in the middle; try again on another network.", card.label());
            }
            repo.store.trusted.insert(card.id);
            repo.store.peers.insert(*addr.id.as_bytes(), store::Peer { name: card.name.clone(), ticket, device: Some(card.id) });
            repo.save()?;
            ok(&format!("{} verified. Once they approve you (`tint group add <group> {} --code {pair}`), run `tint sync`.", card.label(), repo.device.name));
        }
        Cmd::Trust { card, code } => {
            let mut repo = Repo::discover()?;
            if !card.starts_with("tintcard") {
                bail!("expected a `tintcard…` string (their `tint whoami --card`)");
            }
            let c = resolve_card(&repo, &card, code.as_deref())?;
            repo.store.trusted.insert(c.id);
            repo.save()?;
            ok(&format!("{} verified by safety number; their groups and ops are now accepted here", c.label()));
        }
        Cmd::Vault => {
            let repo = Repo::discover()?;
            println!("vault {}  factors: {}", repo.vault.id, repo.vault.describe());
            println!("  OS keyring available: {}", vault::keyring_available());
            println!("  TPM / Secure Enclave available: {}", vault::hardware_available());
            println!("  suite: ML-KEM-1024+P-384 / ML-DSA-87 / AES-256-GCM / SHA-384 (CNSA 2.0){}", if cfg!(feature = "fips") { " · FIPS module" } else { "" });
        }
        Cmd::Group(g) => {
            let mut repo = Repo::discover()?;
            match g {
                GroupCmd::Create { name, quorum } => {
                    let p = repo.create_group(&name, quorum)?;
                    ok(&format!("group `{name}` created ({p}), epoch 1 key wrapped to you (ML-KEM-1024 + P-384); you are its owner"));
                }
                GroupCmd::Add { group, who, tier, admin, ttl, code } => {
                    let card = resolve_card(&repo, &who, code.as_deref())?;
                    let tier = if admin { Tier::Admin } else { Tier::parse(&tier)? };
                    let expires = ttl.map(|t| parse_duration(&t)).transpose()?.map(|s| repo::now() + s);
                    let ch = repo.add_member(&group, &card, tier, expires)?;
                    ui::change(&group, &format!("added {} as {tier}", card.label()), &ch);
                }
                GroupCmd::Remove { group, who } => {
                    let id = resolve_member(&repo, &group, &who)?;
                    let ch = repo.remove_member(&group, &id, "removed by admin")?;
                    ui::change(&group, &format!("removed {who}; nothing sealed from now on is readable to them"), &ch);
                }
                GroupCmd::Approve { group, proposal } => {
                    let ch = repo.approve(&group, &proposal)?;
                    ui::change(&group, "approved; the change took effect", &ch);
                }
                GroupCmd::Tier { group, who, tier } => {
                    let id = resolve_member(&repo, &group, &who)?;
                    let ch = repo.set_tier(&group, &id, Tier::parse(&tier)?)?;
                    ui::change(&group, &format!("{who} is now {tier}"), &ch);
                }
                GroupCmd::Quorum { group, n } => {
                    let ch = repo.set_policy(&group, group::Policy::quorum(n))?;
                    ui::change(&group, &format!("membership changes now need {n} approval(s)"), &ch);
                }
                GroupCmd::Leave { group } => {
                    repo.leave(&group)?;
                    ok(&format!("left `{group}`; the next member to write starts a new epoch"));
                }
                GroupCmd::Log { group } => {
                    let st = repo.group(&group).with_context(|| format!("no group `{group}`"))?;
                    let ops = &repo.store.ops[&group];
                    for (id, took) in &st.log {
                        let s = &ops[id];
                        let who = st.cards.get(&s.author).map(|c| c.name.clone()).unwrap_or_else(|| crypto::short(s.author));
                        let mark = if st.voided.contains(id) { format!("{RED}void{R}") } else if *took { format!("{GRN}✓{R}") } else { format!("{D}–{R}") };
                        let fork = if s.op.parents.len() > 1 { format!(" {D}(merges {}){R}", s.op.parents.len()) } else { String::new() };
                        println!("{mark} {YEL}{}{R} {:<8} {}{fork}", crypto::short(id), who, s.op.kind.describe(&st));
                    }
                    ui::group_pending(&st);
                }
                GroupCmd::Ls => {
                    for st in repo.groups() {
                        println!("{} (epoch {}, {})", st.name, st.epoch_no(), st.policy.map(|p| p.to_string()).unwrap_or_default());
                        for m in st.members.values() {
                            println!("  {} {}{}", m.card.label(), m.tier, m.expires.map(|e| format!(" lease→{e}")).unwrap_or_default());
                        }
                        ui::group_pending(&st);
                    }
                }
            }
            repo.save()?;
        }
        Cmd::Snapshot { message } => {
            let mut repo = Repo::discover()?;
            let rep = repo.snapshot(&message)?;
            repo.save()?;
            ui::snapshot(&rep);
        }
        Cmd::Status => ui::status(&Repo::discover()?)?,
        Cmd::Log { layer } => {
            let repo = Repo::discover()?;
            let mut next = repo.readable_head(&layer).or(repo.heads(&layer).first().map(|r| r.head));
            while let Some(id) = next {
                let Some(c) = repo.commit(&id) else {
                    println!("{id} {D}(sealed){R}");
                    break;
                };
                let label = repo.store.envelopes[&id].label();
                println!("{YEL}{id}{R} {} {D}{} · {}{}{R}", c.message, c.author_name, label, c.jj_change.map(|j| format!(" · jj:{j}")).unwrap_or_default());
                next = c.parents.first().copied();
            }
        }
        Cmd::Publish { to } => {
            let mut repo = Repo::discover()?;
            let (head, n, label) = repo.publish(to.as_deref())?;
            repo.save()?;
            ok(&format!("published {head}: {n} objects flipped to {label} (same ids)"));
        }
        Cmd::Checkout { with_secrets } => {
            let mut repo = Repo::discover()?;
            let files = repo.checkout(with_secrets)?;
            ok(&format!("wrote {} files", files.len()));
        }
        Cmd::Env { show } => {
            let repo = Repo::discover()?;
            for (k, (v, l)) in repo.env(None)? {
                println!("{k:<24} {}  {D}{l}{R}", if show { v } else { mask(&v) });
            }
        }
        Cmd::Run { grant, scrub, layers, no_snapshot, cmd } => {
            let mut repo = Repo::discover()?;
            if !no_snapshot {
                repo.snapshot("auto: before run")?; // like jj: every command snapshots first
            }
            let res = run::run(&mut repo, &cmd, run::RunOpts { grant, scrub, layers: (!layers.is_empty()).then_some(layers), prefix: String::new() })?;
            std::process::exit(res.code);
        }
        Cmd::Grant { agent, keys, ttl } => {
            let mut repo = Repo::discover()?;
            let g = run::create_grant(&mut repo, &agent, keys, parse_duration(&ttl)?);
            repo.save()?;
            println!("{}", g.id);
            note(&format!("{agent} may use {} until {}s from now: `tint run --grant {} -- <cmd>`", g.keys.join(","), g.expires - g.created, g.id));
        }
        Cmd::Audit => {
            let repo = Repo::discover()?;
            for a in &repo.store.audit {
                println!("{} {:<14} {:<40} [{}] {}", a.time, a.who, a.cmd, a.keys.join(","), a.outcome);
            }
        }
        Cmd::Serve { local, qr } => {
            let repo = Repo::discover()?;
            let ep = sync::endpoint(&repo.device, local).await?;
            if !local {
                ep.online().await;
            }
            let mut addr = ep.addr();
            addr.addrs.extend(sync::local_addr(&ep).addrs);
            let router = sync::serve(ep, sync::SyncHandler::new(repo.root.clone(), false));
            ok(&format!("serving {} over iroh as {}", repo.root.display(), crypto::short(repo.me())));
            let t = sync::ticket(&addr);
            println!("\n  teammates:  tint sync {t}\n  newcomers:  tint join {t}\n");
            if qr {
                println!("{}", ui::qr(&format!("tint join {t}"))?);
            }
            note("teammates sync; strangers only get the pairing ceremony, which you approve with the code");
            tokio::signal::ctrl_c().await?;
            router.shutdown().await?;
        }
        Cmd::Sync { ticket, local, no_mailbox } => {
            let mut repo = Repo::discover()?;
            let ep = sync::endpoint(&repo.device, local).await?;
            let targets = match ticket {
                Some(t) => {
                    let addr = sync::parse_ticket(&t)?;
                    let name = repo.store.peers.get(addr.id.as_bytes()).map(|p| p.name.clone()).unwrap_or_else(|| crypto::short(addr.id.as_bytes()));
                    let dev = repo.store.peers.get(addr.id.as_bytes()).and_then(|p| p.device);
                    repo.store.peers.insert(*addr.id.as_bytes(), store::Peer { name, ticket: t, device: dev });
                    vec![addr]
                }
                None => repo.store.peers.values().map(|p| sync::parse_ticket(&p.ticket)).collect::<Result<_>>()?,
            };
            let mailbox = if no_mailbox { None } else { mailbox_remote(&repo, None) };
            if targets.is_empty() && mailbox.is_none() {
                bail!("no known peers and no git remote for a mailbox: `tint sync <ticket>`");
            }
            for addr in targets {
                let endpoint = *addr.id.as_bytes();
                let who = repo.device_for_endpoint(&endpoint).map(|c| c.name).or_else(|| repo.store.peers.get(&endpoint).map(|p| p.name.clone())).unwrap_or_else(|| crypto::short(endpoint));
                match sync::sync_with(&ep, &mut repo, addr).await {
                    Ok((card, r)) => {
                        if let Some(p) = repo.store.peers.get_mut(&endpoint) {
                            p.name = card.name.clone();
                            p.device = Some(card.id);
                        }
                        ui::absorbed(&card.name, &r)
                    }
                    Err(e) => bad(&format!("{who}: {e:#}")),
                }
            }
            repo.save()?;
            ep.close().await;
            if let Some(remote) = mailbox {
                match mailbox::sync(&mut repo, &remote) {
                    Ok(r) => mailbox_line(&r),
                    Err(e) => bad(&format!("mailbox {remote}: {e:#}")),
                }
            }
        }
        Cmd::Mailbox { remote } => {
            let mut repo = Repo::discover()?;
            let remote = mailbox_remote(&repo, remote).context("no git remote for a mailbox: pass one, set TINT_MAILBOX, or configure `origin`")?;
            mailbox_line(&mailbox::sync(&mut repo, &remote)?);
        }
        Cmd::JjSetup => {
            let repo = Repo::discover()?;
            let globs = repo.policy()?.secret_globs();
            let fileset = ["all()".to_string(), "~glob:\".tint/**\"".to_string()]
                .into_iter()
                .chain(globs.iter().map(|g| format!("~glob:\"{g}\"")))
                .collect::<Vec<_>>()
                .join(" & ");
            let on_path = std::env::var_os("PATH").is_some_and(|p| std::env::split_paths(&p).any(|d| d.join("tint").is_file()));
            let exe = if on_path { "tint".to_string() } else { std::env::current_exe()?.display().to_string() };
            let sets: [(&str, String); 2] = [("aliases.secrets", format!(r#"["util", "exec", "--", "{exe}"]"#)), ("snapshot.auto-track", format!("'{fileset}'"))];
            for (k, v) in sets {
                let st = std::process::Command::new("jj").args(["config", "set", "--repo", k, &v]).current_dir(&repo.root).status()?;
                if !st.success() {
                    bail!("`jj config set --repo {k}` failed (is this a jj repo?)");
                }
                ok(&format!("jj {k} = {v}"));
            }
            note("now: `jj secrets status`, `jj secrets run -- <cmd>`; jj will never snapshot secret paths");
        }
        Cmd::Demo { which, dir } => demo::run(&which, dir).await?,
    }
    Ok(())
}
