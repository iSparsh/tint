//! Autoshare over iroh, with admission control and a pairing ceremony.
//!
//! Ciphertext is safe to gossip, so availability comes from *any* teammate (or a blind
//! always-on box) being online, not from the one person who can read a secret. But a
//! peer only syncs with **teammates**: devices it has verified directly, or members of
//! groups vouched for by them. Everyone else gets exactly one thing: the pairing ceremony.
//!
//! Sync:   Hello{card, inv} -> Reply{card, bundle, inv} | Denied -> Final{bundle} -> Ack
//! Join:   JoinCommit{H(card‖nonce)} -> JoinHello{card, nonce} -> JoinReveal{card, nonce} -> JoinAck
//!         Both sides then show the same 8-digit pairing code iff neither card was swapped.
//!         The joiner commits before seeing the inviter's card, so a machine-in-the-middle
//!         can't search for colliding keys: it gets one blind guess (1 in 10^8).
//!
//! Every card is checked against the QUIC peer: `card.endpoint` must equal the iroh
//! endpoint id that TLS authenticated, so a card can't be replayed from another machine.
//!
//! Transport: QUIC over iroh (TLS 1.3, iroh offers X25519MLKEM768 first). That is
//! defense in depth only: confidentiality comes from the envelope layer (ML-KEM-1024,
//! AES-256-GCM), which is the same whether a byte arrives over iroh, a USB stick or email.

use std::net::{IpAddr, Ipv4Addr, Ipv6Addr, SocketAddr};
use std::path::PathBuf;
use std::sync::Arc;

use anyhow::{Context, Result, bail};
use iroh::endpoint::{Connection, RecvStream, SendStream, presets};
use iroh::protocol::{AcceptError, ProtocolHandler, Router};
use iroh::{Endpoint, EndpointAddr, RelayMode, TransportAddr};
use serde::{Deserialize, Serialize};
use tokio::sync::Mutex;

use crate::crypto::{self, Card, Device, Id};
use crate::repo::{AbsorbReport, Bundle, Inventory, Repo};

pub const ALPN: &[u8] = b"tint/sync/1";
const MAX_FRAME: usize = 256 << 20;
/// Before admission, a stranger may send at most this much.
const MAX_STRANGER_FRAME: usize = 64 << 10;

#[derive(Serialize, Deserialize)]
enum Msg {
    Hello { card: Card, inv: Inventory },
    Reply { card: Card, bundle: Bundle, inv: Inventory },
    Denied { reason: String },
    Final { bundle: Bundle },
    Ack { absorbed: usize },
    JoinCommit { commit: Id },
    JoinHello { card: Card, nonce: [u8; 32] },
    JoinReveal { card: Card, nonce: [u8; 32] },
    JoinAck,
}

async fn send(s: &mut SendStream, m: &Msg) -> Result<()> {
    let b = postcard::to_stdvec(m)?;
    s.write_all(&(b.len() as u32).to_be_bytes()).await?;
    s.write_all(&b).await?;
    Ok(())
}

async fn recv(r: &mut RecvStream) -> Result<Msg> {
    recv_max(r, MAX_FRAME).await
}

async fn recv_max(r: &mut RecvStream, max: usize) -> Result<Msg> {
    let mut len = [0u8; 4];
    r.read_exact(&mut len).await?;
    let n = u32::from_be_bytes(len) as usize;
    if n > max {
        bail!("frame too large");
    }
    let mut b = vec![0u8; n];
    r.read_exact(&mut b).await?;
    Ok(postcard::from_bytes(&b)?)
}

/// `local`: loopback only, no relays, no DNS (demos and same-machine play).
pub async fn endpoint(dev: &Device, local: bool) -> Result<Endpoint> {
    let b = if local {
        Endpoint::builder(presets::Minimal).relay_mode(RelayMode::Disabled)
    } else {
        Endpoint::builder(presets::N0)
    };
    Ok(b.secret_key(dev.secret.clone()).alpns(vec![ALPN.to_vec()]).bind().await?)
}

/// Loopback addresses for an endpoint (useful even when relays are on).
pub fn local_addr(ep: &Endpoint) -> EndpointAddr {
    let addrs = ep.bound_sockets().into_iter().map(|s| {
        let ip = match s.ip() {
            IpAddr::V4(v) if v.is_unspecified() => IpAddr::V4(Ipv4Addr::LOCALHOST),
            IpAddr::V6(v) if v.is_unspecified() => IpAddr::V6(Ipv6Addr::LOCALHOST),
            ip => ip,
        };
        TransportAddr::Ip(SocketAddr::new(ip, s.port()))
    });
    EndpointAddr::from_parts(ep.id(), addrs)
}

pub fn ticket(addr: &EndpointAddr) -> String {
    crypto::encode_b32("tint", &postcard::to_stdvec(addr).unwrap())
}

pub fn parse_ticket(s: &str) -> Result<EndpointAddr> {
    postcard::from_bytes(&crypto::decode_b32("tint", s)?).context("invalid ticket")
}

/// Serves a repo directory. Each connection loads the store fresh and saves it back,
/// so `tint serve` can run alongside other `tint` commands on the same repo.
#[derive(Clone, Debug)]
pub struct SyncHandler {
    pub root: PathBuf,
    lock: Arc<Mutex<()>>,
    pub quiet: bool,
}

impl SyncHandler {
    pub fn new(root: PathBuf, quiet: bool) -> Self {
        SyncHandler { root, lock: Arc::new(Mutex::new(())), quiet }
    }

    async fn handle(&self, conn: Connection) -> Result<()> {
        let (mut s, mut r) = conn.accept_bi().await?;
        let remote = *conn.remote_id().as_bytes();
        // Hello + inventory from a large teammate can exceed the stranger limit, so allow it
        // only for the hello frame; everything before admission is bounded.
        let first = recv_max(&mut r, MAX_FRAME).await?;
        let _g = self.lock.lock().await;
        let mut repo = Repo::open(&self.root)?;
        match first {
            Msg::Hello { card, inv } => {
                if !card.verify() || card.endpoint != remote {
                    bail!("hello card does not match the connecting endpoint");
                }
                if !repo.is_teammate(&card.id) {
                    let reason = if repo.card_of(&card.id).is_some() {
                        format!("{} is not a member of any group here any more; nothing new is shared with it", card.label())
                    } else if repo.store.pending.contains_key(&card.id) {
                        format!("{} has a pending join request with {}; waiting for an admin to approve it", card.label(), repo.device.name)
                    } else {
                        format!("{} doesn't know {} yet: run `tint join <ticket>` and have an admin approve the pairing code", repo.device.name, card.label())
                    };
                    send(&mut s, &Msg::Denied { reason }).await?;
                    s.finish()?;
                    conn.closed().await;
                    return Ok(());
                }
                send(&mut s, &Msg::Reply { card: repo.device.card(), bundle: repo.bundle_for(&inv), inv: repo.inventory() }).await?;
                let Msg::Final { bundle } = recv(&mut r).await? else { bail!("expected final") };
                let rep = repo.absorb(bundle);
                // Approvals or removals that just arrived may leave keys to hand out or rotate.
                repo.heal_all()?;
                repo.save()?;
                send(&mut s, &Msg::Ack { absorbed: rep.envs + rep.ops + rep.refs }).await?;
                s.finish()?;
                if !self.quiet {
                    eprintln!(
                        "  synced with {}: +{} envelopes, +{} ops, +{} refs{}",
                        card.label(),
                        rep.envs,
                        rep.ops,
                        rep.refs,
                        if rep.rejected > 0 { format!(", {} rejected", rep.rejected) } else { String::new() }
                    );
                }
            }
            Msg::JoinCommit { commit } => {
                let nonce = crypto::random32();
                let me = repo.device.card();
                send(&mut s, &Msg::JoinHello { card: me.clone(), nonce }).await?;
                let Msg::JoinReveal { card, nonce: theirs } = recv_max(&mut r, MAX_STRANGER_FRAME).await? else { bail!("expected reveal") };
                if crypto::pairing_commit(&card, &theirs) != commit {
                    bail!("join: reveal doesn't match commitment");
                }
                if !card.verify() || card.endpoint != remote {
                    bail!("join: card does not match the connecting endpoint");
                }
                let code = crypto::pairing_code(&me, &nonce, &card, &theirs);
                repo.add_pending(card.clone(), code.clone());
                repo.save()?;
                send(&mut s, &Msg::JoinAck).await?;
                s.finish()?;
                if !self.quiet {
                    eprintln!("  join request from {}  pairing code {code}", card.label());
                    eprintln!("    if their screen shows the same code: tint group add <group> {} --code {code}", card.name);
                }
            }
            _ => bail!("unexpected first message"),
        }
        conn.closed().await;
        Ok(())
    }
}

impl ProtocolHandler for SyncHandler {
    async fn accept(&self, conn: Connection) -> Result<(), AcceptError> {
        self.handle(conn).await.map_err(|e| AcceptError::from(std::io::Error::other(e.to_string())))
    }
}

pub fn serve(ep: Endpoint, handler: SyncHandler) -> Router {
    Router::builder(ep).accept(ALPN, handler).spawn()
}

/// Dial a teammate and exchange everything each side lacks.
pub async fn sync_with(ep: &Endpoint, repo: &mut Repo, addr: EndpointAddr) -> Result<(Card, AbsorbReport)> {
    let expected = *addr.id.as_bytes();
    let conn = ep.connect(addr, ALPN).await?;
    let (mut s, mut r) = conn.open_bi().await?;
    send(&mut s, &Msg::Hello { card: repo.device.card(), inv: repo.inventory() }).await?;
    let (card, bundle, inv) = match recv(&mut r).await? {
        Msg::Reply { card, bundle, inv } => (card, bundle, inv),
        Msg::Denied { reason } => bail!("{reason}"),
        _ => bail!("expected reply"),
    };
    if !card.verify() || card.endpoint != expected {
        bail!("peer's card does not match the endpoint we dialed");
    }
    // We accept data from a peer we verified (pairing) or a member of a group we trust.
    if !repo.anchors().contains(&card.id) {
        conn.close(1u32.into(), b"unknown");
        bail!("{} isn't a verified teammate; first contact goes through `tint join <ticket>`", card.label());
    }
    let rep = repo.absorb(bundle);
    // Fix key obligations now, so the ops that fix them ride back in this same exchange.
    repo.heal_all()?;
    send(&mut s, &Msg::Final { bundle: repo.bundle_for(&inv) }).await?;
    s.finish()?;
    let Msg::Ack { .. } = recv(&mut r).await? else { bail!("expected ack") };
    conn.close(0u32.into(), b"done");
    repo.save()?;
    Ok((card, rep))
}

/// The joiner's half of the pairing ceremony. Returns the inviter's card and the code
/// both screens should now show. Nothing is trusted until the caller confirms the code.
pub async fn join(ep: &Endpoint, repo: &Repo, addr: EndpointAddr) -> Result<(Card, String)> {
    let expected = *addr.id.as_bytes();
    let conn = ep.connect(addr, ALPN).await?;
    let (mut s, mut r) = conn.open_bi().await?;
    let me = repo.device.card();
    let nonce = crypto::random32();
    send(&mut s, &Msg::JoinCommit { commit: crypto::pairing_commit(&me, &nonce) }).await?;
    let Msg::JoinHello { card, nonce: theirs } = recv(&mut r).await? else { bail!("expected join hello") };
    if !card.verify() || card.endpoint != expected {
        bail!("inviter's card does not match the endpoint we dialed");
    }
    send(&mut s, &Msg::JoinReveal { card: me.clone(), nonce }).await?;
    let Msg::JoinAck = recv(&mut r).await? else { bail!("expected join ack") };
    s.finish()?;
    conn.close(0u32.into(), b"done");
    Ok((card.clone(), crypto::pairing_code(&me, &nonce, &card, &theirs)))
}
