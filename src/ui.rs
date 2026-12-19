//! Terminal output shared by the CLI and the demos.

use crate::crypto::short;
use crate::group::{GroupState, Tier};
use crate::model::CODE;
use crate::repo::{AbsorbReport, Repo, SnapshotReport};

pub const B: &str = "\x1b[1m";
pub const D: &str = "\x1b[2m";
pub const R: &str = "\x1b[0m";
pub const RED: &str = "\x1b[31m";
pub const GRN: &str = "\x1b[32m";
pub const YEL: &str = "\x1b[33m";
pub const BLU: &str = "\x1b[34m";
pub const MAG: &str = "\x1b[35m";
pub const CYN: &str = "\x1b[36m";

pub fn mask(v: &str) -> String {
    let head: String = v.chars().take(4).collect();
    format!("{head}{}", "•".repeat(v.chars().count().saturating_sub(4).min(12)))
}

pub fn snapshot(rep: &SnapshotReport) {
    for r in &rep.rotated {
        println!("  {YEL}↻ {r}{R}");
    }
    for l in &rep.layers {
        let color = if l.layer == CODE { BLU } else { MAG };
        let state = match l.commit {
            Some(c) => format!("{GRN}commit {c}{R}"),
            None => format!("{D}unchanged{R}"),
        };
        println!("  {color}{:<6}{R} {state}  {D}sealed to {}{R}", l.layer, l.label);
        for f in &l.files {
            println!("         {D}{f}{R}");
        }
    }
}

pub fn absorbed(who: &str, r: &AbsorbReport) {
    println!(
        "  ⇄ {who}: +{} envelopes ({} readable by me, {} opaque), +{} group ops, +{} refs{}",
        r.envs,
        r.readable,
        r.envs - r.readable,
        r.ops,
        r.refs,
        if r.rejected > 0 { format!(", {RED}{} rejected{R}", r.rejected) } else { String::new() }
    );
    for g in &r.collisions {
        println!("  {RED}⚠ {who} has a different group named `{g}` (created separately before you synced). Neither side will merge it: agree on one and recreate the other under a new name.{R}");
    }
}

pub fn status(repo: &Repo) -> anyhow::Result<()> {
    println!("{B}{}{R} {D}device {}{R}", repo.device.name, short(repo.me()));
    let mut layers: Vec<String> = vec!["code".into(), "draft/code".into()];
    layers.extend(repo.secret_layers()?);
    for name in layers {
        let mut heads = repo.heads(&name);
        if name == "draft/code" {
            heads.retain(|r| r.author == repo.me()); // others' drafts are theirs
        }
        if heads.is_empty() {
            continue;
        }
        let readable = if name == "draft/code" { Some(heads[0].head).filter(|h| repo.commit(h).is_some()) } else { repo.readable_head(&name) };
        let latest = heads[0];
        let who = repo.author_name(&latest.author);
        let state = match readable {
            Some(h) if h == latest.head => format!("{GRN}readable{R}"),
            Some(_) => format!("{YEL}latest sealed, older head readable{R}"),
            None => format!("{RED}sealed — you hold ciphertext you can't open{R}"),
        };
        let label = repo.store.envelopes.get(&latest.head).map(|e| e.label()).unwrap_or_else(|| "missing".into());
        println!("  {:<11} {} by {who:<6} {state}  {D}{label}{R}", name, latest.head);
        if name != "code" && name != "draft/code" && readable.is_some() {
            let exposed: std::collections::BTreeMap<_, _> = repo.exposed_live(&name).into_iter().collect();
            for (k, (v, _)) in repo.env(Some(std::slice::from_ref(&name)))? {
                match exposed.get(&k) {
                    Some(who) => println!("      {k:<20} {D}{}{R}  {RED}⚠ seen by removed member {} — rotate{R}", mask(&v), who.join(", ")),
                    None => println!("      {k:<20} {D}{}{R}", mask(&v)),
                }
            }
        }
    }
    for g in repo.groups() {
        let members: Vec<String> = g
            .members
            .values()
            .map(|m| {
                let mut s = m.card.name.clone();
                if m.tier != Tier::Member {
                    s.push_str(&format!(" {D}{}{R}", m.tier));
                }
                if let Some(e) = m.expires {
                    s.push_str(&format!(" (lease {}s)", e.saturating_sub(crate::repo::now())));
                }
                s
            })
            .collect();
        let policy = g.policy.map(|p| format!(" {D}· {p}{R}")).unwrap_or_default();
        println!("  {CYN}group {:<6}{R} epoch {} · {}{policy}{}", g.name, g.epoch_no(), members.join(", "), if g.removed.is_empty() { String::new() } else { format!(" {D}· removed: {}{R}", g.removed.values().map(|(c, _)| c.name.clone()).collect::<Vec<_>>().join(", ")) });
        group_pending(&g);
        if g.heads.len() > 1 {
            println!("    {D}{} concurrent heads (merged on the next change){R}", g.heads.len());
        }
    }
    for p in repo.store.pending.values() {
        println!(
            "  {YEL}join request{R} from {} · code {} — if their screen matches: `tint group add <group> {} --code {}`",
            p.card.label(),
            p.code.as_deref().unwrap_or("?"),
            p.card.name,
            p.code.as_deref().unwrap_or("<code>")
        );
    }
    Ok(())
}

pub fn step(n: &str, title: &str) {
    println!("\n{B}{CYN}── {n} {title}{R}");
}

pub fn cmd(who: &str, c: &str) {
    println!("{D}{who}${R} {B}{c}{R}");
}

pub fn note(s: &str) {
    println!("  {D}» {s}{R}");
}

pub fn ok(s: &str) {
    println!("  {GRN}✓{R} {s}");
}

pub fn bad(s: &str) {
    for (i, l) in s.lines().enumerate() {
        if i == 0 {
            println!("  {RED}✗ {l}{R}");
        } else {
            println!("    {RED}{l}{R}");
        }
    }
}

/// Ask a yes/no question on the terminal. Non-interactive stdin answers "no".
pub fn confirm(q: &str) -> anyhow::Result<bool> {
    use std::io::{BufRead, IsTerminal, Write};
    if !std::io::stdin().is_terminal() {
        return Ok(false);
    }
    print!("  {q} [y/N] ");
    std::io::stdout().flush()?;
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line)?;
    Ok(matches!(line.trim(), "y" | "Y" | "yes"))
}

/// Render text as a terminal QR code (two rows per character).
pub fn qr(text: &str) -> anyhow::Result<String> {
    let code = qrcode::QrCode::new(text.as_bytes()).map_err(|e| anyhow::anyhow!("qr: {e:?}"))?;
    Ok(code.render::<qrcode::render::unicode::Dense1x2>().quiet_zone(true).build())
}

/// Proposals in a group still waiting for approvals.
pub fn group_pending(g: &GroupState) {
    for p in g.pending.values() {
        let (have, need) = g.approvals(p);
        let by = g.cards.get(&p.author).map(|c| c.name.clone()).unwrap_or_default();
        println!(
            "    {YEL}proposal {}{R} {} {D}by {by} · {have}/{need} approvals · `tint group approve {} {}`{R}",
            short(p.id),
            p.kind.describe(g),
            g.name,
            short(p.id)
        );
    }
}

pub fn change(group: &str, what: &str, ch: &crate::repo::Change) {
    if ch.applied {
        ok(&format!("`{group}`: {what}"));
        if let Some(k) = &ch.keys {
            println!("  {YEL}↻ {k} (ML-KEM-1024 + P-384){R}");
        }
        if !ch.exposed.is_empty() {
            println!("  {RED}a removed member could read these live values, rotate them at the provider:{R} {}", ch.exposed.join(", "));
        }
    } else {
        println!(
            "  {YEL}…{R} `{group}`: proposed {what} · {}/{} approvals, no keys move until it passes · another admin runs `tint group approve {group} {}`",
            ch.have,
            ch.need,
            short(ch.proposal)
        );
    }
}
