//! Three runnable prototypes of what working with tint feels like.
//! Every peer is a real repo directory with a real iroh endpoint (loopback, no relays),
//! and every step goes through the same code paths as the CLI.

use std::path::{Path, PathBuf};
use std::time::Duration;

use anyhow::{Context, Result};
use iroh::protocol::Router;
use iroh::{Endpoint, EndpointAddr};

use crate::group::Tier;
use crate::repo::Repo;
use crate::vault::Factor;
use crate::run::{self, RunOpts};
use crate::sync::{self, SyncHandler};
use crate::ui::{self, *};

struct Peer {
    name: String,
    root: PathBuf,
    ep: Endpoint,
    router: Option<Router>,
    addr: EndpointAddr,
}

impl Peer {
    async fn new(base: &Path, name: &str) -> Result<Peer> {
        let root = base.join(name);
        std::fs::create_dir_all(&root)?;
        // Demo repos live in a temp dir, so they use the `file` keystore rather than
        // leaving entries in your OS keyring. Real repos default to hardware + keyring.
        let repo = Repo::init(&root, name, Some(vec![Factor::File]))?;
        let ep = sync::endpoint(&repo.device, true).await?;
        let addr = sync::local_addr(&ep);
        let router = sync::serve(ep.clone(), SyncHandler::new(root.clone(), true));
        Ok(Peer { name: name.into(), root, ep, router: Some(router), addr })
    }

    async fn offline(&mut self) -> Result<()> {
        if let Some(r) = self.router.take() {
            r.shutdown().await?;
        }
        Ok(())
    }

    async fn online(&mut self) -> Result<()> {
        let repo = self.repo()?;
        self.ep = sync::endpoint(&repo.device, true).await?;
        self.addr = sync::local_addr(&self.ep);
        self.router = Some(sync::serve(self.ep.clone(), SyncHandler::new(self.root.clone(), true)));
        Ok(())
    }

    fn repo(&self) -> Result<Repo> {
        Repo::open(&self.root)
    }

    fn with<T>(&self, f: impl FnOnce(&mut Repo) -> Result<T>) -> Result<T> {
        let mut r = self.repo()?;
        let t = f(&mut r)?;
        r.save()?;
        Ok(t)
    }

    fn cmd(&self, c: &str) {
        ui::cmd(&self.name, c);
    }

    fn write(&self, path: &str, content: &str) -> Result<()> {
        let p = self.root.join(path);
        std::fs::create_dir_all(p.parent().unwrap())?;
        std::fs::write(p, content)?;
        Ok(())
    }

    async fn sync(&self, other: &Peer) -> Result<()> {
        self.cmd(&format!("tint sync {}…", &sync::ticket(&other.addr)[..16]));
        let mut r = self.repo()?;
        match sync::sync_with(&self.ep, &mut r, other.addr.clone()).await {
            Ok((_, rep)) => ui::absorbed(&other.name, &rep),
            Err(e) => bad(&format!("{e:#}")),
        }
        Ok(())
    }

    /// First contact: the pairing ceremony. Returns the code both screens show.
    async fn join(&self, other: &Peer) -> Result<String> {
        self.cmd(&format!("tint join {}…", &sync::ticket(&other.addr)[..16]));
        let mut r = self.repo()?;
        let (card, code) = sync::join(&self.ep, &r, other.addr.clone()).await.with_context(|| format!("join {}", other.name))?;
        println!("  pairing code {B}{code}{R} on {}'s screen, and on {}'s: they compare, it matches", self.name, other.name);
        r.store.trusted.insert(card.id);
        r.save()?;
        ok(&format!("{} verified {}", self.name, card.label()));
        Ok(code)
    }

    fn snapshot(&self, msg: &str) -> Result<()> {
        self.cmd(&format!("tint snapshot -m {msg:?}"));
        match self.with(|r| r.snapshot(msg)) {
            Ok(rep) => ui::snapshot(&rep),
            Err(e) => bad(&format!("{e:#}")),
        }
        Ok(())
    }

    fn publish(&self, to: Option<&str>) -> Result<()> {
        self.cmd(&format!("tint publish{}", to.map(|g| format!(" --to {g}")).unwrap_or_default()));
        match self.with(|r| r.publish(to)) {
            Ok((head, n, label)) => ok(&format!("{head}: {n} objects flipped to {label}, ids unchanged")),
            Err(e) => bad(&format!("{e:#}")),
        }
        Ok(())
    }

    fn status(&self) -> Result<()> {
        self.cmd("tint status");
        ui::status(&self.repo()?)
    }

    fn approve(&self, group: &str, who: &Peer, code: &str, ttl: Option<u64>) -> Result<()> {
        self.add(group, who, code, ttl, Tier::Member)
    }

    fn add(&self, group: &str, who: &Peer, code: &str, ttl: Option<u64>, tier: Tier) -> Result<()> {
        let t = if tier == Tier::Member { String::new() } else { format!(" --tier {tier}") };
        let pending = self.repo()?.store.pending.values().any(|p| p.card.name == who.name);
        let c = if pending { format!(" --code {code}") } else { String::new() };
        self.cmd(&format!("tint group add {group} {}{c}{}{t}", who.name, ttl.map(|t| format!(" --ttl {t}s")).unwrap_or_default()));
        self.with(|r| {
            let card = crate::resolve_card(r, &who.name, Some(code))?;
            let ch = r.add_member(group, &card, tier, ttl.map(|t| crate::repo::now() + t))?;
            ui::change(group, &format!("added {} as {tier}", card.label()), &ch);
            Ok(())
        })
    }

    fn group_log(&self, group: &str) -> Result<()> {
        self.cmd(&format!("tint group log {group}"));
        let r = self.repo()?;
        let st = r.group(group).context("no such group")?;
        for (id, took) in &st.log {
            let s = &r.store.ops[group][id];
            let who = st.cards.get(&s.author).map(|c| c.name.clone()).unwrap_or_default();
            let fork = if s.op.parents.len() > 1 { format!(" {D}(merges {} heads){R}", s.op.parents.len()) } else { String::new() };
            println!("  {}{YEL}{}{R} {who:<6} {}{fork}", if *took { format!("{GRN}✓{R} ") } else { format!("{D}–{R} ") }, crate::crypto::short(id), s.op.kind.describe(&st));
        }
        Ok(())
    }

    fn run(&self, shown: &str, script: &str, grant: Option<&str>, scrub: bool, layers: Option<Vec<String>>) -> Result<()> {
        self.cmd(&format!("tint run{}{} -- {shown}", grant.map(|g| format!(" --grant {g}")).unwrap_or_default(), if scrub { " --scrub" } else { "" }));
        let cmd = vec!["sh".to_string(), "-c".to_string(), script.to_string()];
        match self.with(|r| run::run(r, &cmd, RunOpts { grant: grant.map(Into::into), scrub, layers, prefix: format!("  {D}│{R} ") })) {
            Ok(res) => note(&format!("injected [{}], {} value(s) scrubbed, exit {}", res.injected.join(", "), res.scrubbed, res.code)),
            Err(e) => bad(&format!("{e:#}")),
        }
        Ok(())
    }
}

pub async fn run(which: &str, dir: Option<PathBuf>) -> Result<()> {
    let base = dir.unwrap_or_else(|| std::env::temp_dir().join(format!("tint-demo-{}", std::process::id())));
    std::fs::create_dir_all(&base)?;
    let all = which == "all";
    if all || which == "dev" {
        dev(&base.join("dev")).await?;
    }
    if all || which == "agent" {
        agent(&base.join("agent")).await?;
    }
    if all || which == "ship" {
        ship(&base.join("ship")).await?;
    }
    if !all && !["dev", "agent", "ship"].contains(&which) {
        anyhow::bail!("unknown demo `{which}` (dev | agent | ship | all)");
    }
    println!("\n{B}Repos left at {}{R} — cd into any peer and poke at it with `tint status`, `tint log`, `tint env`.", base.display());
    Ok(())
}

// ─────────────────────────────────────────────────────────────────────────────

async fn dev(base: &Path) -> Result<()> {
    println!("\n{B}{MAG}━━ Prototype 1 · the dev loop: clone, get approved, just run{R}");
    note("no vault, no .env in Slack DMs, no .env on disk. secrets are a layer of the repo.");

    step("1.1", "alice starts a project");
    let alice = Peer::new(base, "alice").await?;
    alice.write("src/app.ts", "const stripe = new Stripe(process.env.STRIPE_KEY!)\nconst db = connect(process.env.DATABASE_URL!)\n")?;
    alice.write(".env", "STRIPE_KEY=sk_live_51HxQ2aliceRealKey\nDATABASE_URL=postgres://app:correct-horse@db.internal/app\n")?;
    alice.cmd("tint group create dev");
    alice.with(|r| r.create_group("dev", None))?;
    ok("group `dev`, epoch 1 key wrapped to alice (ML-KEM-1024 + P-384, CNSA 2.0)");
    alice.snapshot("initial")?;
    note("no `add`, no staging. tint.policy routed .env → layer dev; everything else → code.");
    note("code starts as a *draft*: sealed so only alice's device can read it, but it still syncs.");
    alice.publish(None)?;

    step("1.2", "bob clones on a new laptop and tries to sync before anyone knows him");
    let bob = Peer::new(base, "bob").await?;
    bob.sync(&alice).await?;
    note("strangers get nothing, not even ciphertext. first contact is a pairing ceremony:");
    let code = bob.join(&alice).await?;

    step("1.3", "alice sees the join request with the same code, and approves");
    alice.status()?;
    note("if the codes differed (a key swapped in the middle), approval is refused:");
    alice.cmd("tint group add dev bob --code 0000-0000");
    if let Err(e) = alice.with(|r| crate::resolve_card(r, "bob", Some("0000-0000")).map(|_| ())) {
        bad(&format!("{e:#}"));
    }
    alice.approve("dev", &bob, &code, None)?;

    step("1.4", "bob syncs again and runs the app");
    bob.sync(&alice).await?;
    bob.cmd("tint checkout");
    let files = bob.with(|r| r.checkout(false))?;
    ok(&format!("wrote {}", files.join(", ")));
    ok(&format!(".env on bob's disk? {}", if bob.root.join(".env").exists() { "yes" } else { "no, and it never needs to be" }));
    bob.run("pnpm dev", "echo \"booting with STRIPE_KEY=$(printf %s \"$STRIPE_KEY\" | cut -c1-8)… and $(echo \"$DATABASE_URL\" | cut -d@ -f2)\"", None, false, None)?;

    step("1.5", "bob pastes a key into code by accident");
    bob.write("src/config.ts", "export const STRIPE = 'sk_live_51HxQ2aliceRealKey'\n")?;
    bob.snapshot("wire up stripe")?;
    note("exact-match leak guard: tint knows every value bob can read, so no regex guessing.");
    bob.write("src/config.ts", "export const STRIPE = process.env.STRIPE_KEY!\n")?;
    bob.snapshot("wire up stripe")?;
    bob.publish(None)?;

    step("1.6", "alice picks up bob's change");
    alice.sync(&bob).await?;
    alice.cmd("tint log code");
    let r = alice.repo()?;
    let mut next = r.readable_head("code");
    while let Some(id) = next {
        let c = r.commit(&id).unwrap();
        println!("  {YEL}{id}{R} {} {D}by {}{R}", c.message, c.author_name);
        next = c.parents.first().copied();
    }
    Ok(())
}

// ─────────────────────────────────────────────────────────────────────────────

async fn agent(base: &Path) -> Result<()> {
    println!("\n{B}{MAG}━━ Prototype 2 · AI agents: use secrets, never see them{R}");
    note("agents get *capabilities*, not values. output is scrubbed by exact match, files are leak-guarded,");
    note("their work stays a draft until a human declassifies it, and access ends by expiry + rotation.");

    let alice = Peer::new(base, "alice").await?;
    alice.write("tint.policy", "agents/.env*  -> agents   # test-only keys a sandboxed agent may hold\n**/.env*      -> dev\n")?;
    alice.write(".env", "OPENAI_API_KEY=sk-proj-aliceOpenAI77\nSTRIPE_TEST_KEY=sk_test_51HxQ2testOnly\nDATABASE_URL=postgres://app:correct-horse@db.internal/app\n")?;
    alice.write("src/app.ts", "export const handler = () => fetch(process.env.DATABASE_URL!)\n")?;
    alice.with(|r| r.create_group("dev", None))?;
    alice.snapshot("setup")?;

    step("2.1", "local agent (e.g. Claude Code on alice's laptop) gets a scoped, expiring grant");
    alice.cmd("tint grant claude --keys DATABASE_URL,STRIPE_TEST_KEY --ttl 4s");
    let g = alice.with(|r| Ok(run::create_grant(r, "claude", vec!["DATABASE_URL".into(), "STRIPE_TEST_KEY".into()], 4)))?;
    ok(&format!("grant {} (OPENAI_API_KEY deliberately not included)", g.id));

    step("2.2", "the agent runs the test suite through its grant");
    alice.run("pnpm test", "echo \"connecting to $DATABASE_URL\"; echo \"openai: ${OPENAI_API_KEY:-<not in env>}\"; echo 'tests: 14 passed'", Some(&g.id), false, None)?;

    step("2.3", "a prompt-injected agent tries to exfiltrate through output");
    alice.run("sh -c 'env | grep KEY; printf %s $STRIPE_TEST_KEY | base64'", "env | grep -E 'KEY|DATABASE' | sort; printf %s \"$STRIPE_TEST_KEY\" | base64", Some(&g.id), false, None)?;
    note("what reaches the model's context is ‹NAME›, never the value (encodings too).");

    step("2.4", "…or through a file, which skips output scrubbing");
    alice.run("sh -c 'env > debug.log'", "env > debug.log", Some(&g.id), false, None)?;
    alice.snapshot("agent: add retry logic")?;
    note("auto-snapshot catches it: the leak guard reads files too.");
    std::fs::remove_file(alice.root.join("debug.log"))?;
    alice.write("src/retry.ts", "export const retry = (f: () => Promise<unknown>, n = 3) => f().catch(e => n ? retry(f, n - 1) : Promise.reject(e))\n")?;
    alice.snapshot("agent: add retry logic")?;
    alice.status()?;
    note("draft/code is sealed to alice's self key. nothing leaves until a human runs `tint publish`.");

    step("2.5", "remote agent in a cloud sandbox: its own device, test keys only, on a lease");
    alice.cmd("tint group create agents");
    alice.with(|r| r.create_group("agents", None))?;
    alice.write("agents/.env", "STRIPE_TEST_KEY=sk_test_51HxQ2testOnly\n")?;
    alice.snapshot("agent keys")?;
    let sandbox = Peer::new(base, "sandbox").await?;
    let code = sandbox.join(&alice).await?;
    alice.approve("agents", &sandbox, &code, Some(4))?;
    sandbox.sync(&alice).await?;
    sandbox.run("pnpm test:e2e", "echo \"stripe test key present: ${STRIPE_TEST_KEY:+yes}\"; echo \"prod db present: ${DATABASE_URL:+yes}${DATABASE_URL:-no}\"", None, true, None)?;
    note("the sandbox received dev's ciphertext too (autoshare to teammates) but holds no dev key.");

    step("2.6", "time passes: the grant and the lease both expire");
    note("sleeping 5s…");
    tokio::time::sleep(Duration::from_secs(5)).await;
    alice.run("pnpm test", "echo should not run", Some(&g.id), false, None)?;
    alice.write("agents/.env", "STRIPE_TEST_KEY=sk_test_51HxQ2rotated\n")?;
    alice.snapshot("rotate agent test key")?;
    note("the next write by an admin removes the expired member and starts a new epoch: leases end by rotation.");
    sandbox.sync(&alice).await?;
    sandbox.status()?;
    alice.cmd("tint audit");
    for a in &alice.repo()?.store.audit {
        println!("  {D}{:<14}{R} {:<44} [{}] {}", a.who, a.cmd.chars().take(44).collect::<String>(), a.keys.join(","), a.outcome);
    }
    Ok(())
}

// ─────────────────────────────────────────────────────────────────────────────

async fn ship(base: &Path) -> Result<()> {
    println!("\n{B}{MAG}━━ Prototype 3 · shipping: CI is just another peer, and offboarding tells you what to rotate{R}");

    step("3.1", "alice sets up dev + prod; bob is in dev and co-admins prod; prod needs two approvals");
    let mut alice = Peer::new(base, "alice").await?;
    let bob = Peer::new(base, "bob").await?;
    let ci = Peer::new(base, "ci").await?;
    alice.write("src/app.ts", "export default () => serve(process.env.DATABASE_URL!)\n")?;
    alice.write("deploy.sh", "echo \"deploying $(cat VERSION) → db $DATABASE_URL\"\necho \"payments with $STRIPE_KEY\"\necho done\n")?;
    alice.write("VERSION", "v1.4.0\n")?;
    alice.write(".env", "STRIPE_KEY=sk_test_51HxQ2devKey\nDATABASE_URL=postgres://dev:devpass123@localhost/app\n")?;
    alice.write("deploy/prod.env", "STRIPE_KEY=sk_live_51HxQ2PRODkey\nDATABASE_URL=postgres://prod:Pr0d-pa55word@prod.db/app\n")?;
    alice.cmd("tint group create dev && tint group create prod");
    alice.with(|r| {
        r.create_group("dev", None)?;
        r.create_group("prod", None)
    })?;
    ok("`dev` (quorum 1) and `prod` (quorum 2: membership changes need two admins)");
    let bob_code = bob.join(&alice).await?;
    let ci_code = ci.join(&alice).await?;
    alice.approve("dev", &bob, &bob_code, None)?;
    alice.add("prod", &bob, &bob_code, None, Tier::Admin)?;
    note("alice was prod's only admin, so the quorum counted 1 of 1: a policy never deadlocks a small team.");

    step("3.2", "adding the CI runner to prod takes two people");
    alice.add("prod", &ci, &ci_code, None, Tier::Agent)?;
    note("CI is not in prod yet: no key has been wrapped to it. bob reviews and approves from his laptop:");
    bob.sync(&alice).await?;
    let pid = bob.with(|r| r.group("prod").and_then(|g| g.pending.keys().next().copied()).context("no proposal"))?;
    bob.cmd(&format!("tint group approve prod {}", crate::crypto::short(pid)));
    bob.with(|r| {
        let ch = r.approve("prod", &crate::crypto::short(pid))?;
        ui::change("prod", "approved (2/2): CI is in", &ch);
        Ok(())
    })?;
    alice.sync(&bob).await?;
    alice.group_log("prod")?;
    note("each op names the heads its author saw; every peer folds the same DAG in the same order.");
    ci.sync(&alice).await?;
    note("CI now knows the team (alice's signed group logs vouch for bob), so it will sync with him too.");
    alice.snapshot("v1.4.0")?;
    alice.publish(None)?;
    bob.sync(&alice).await?;

    step("3.3", "alice closes her laptop. CI pulls everything from bob");
    alice.offline().await?;
    note("alice's endpoint is down. any teammate can relay: CI pulls from bob.");
    ci.sync(&bob).await?;
    ci.status()?;

    step("3.4", "CI deploys with prod secrets; logs are scrubbed");
    ci.cmd("tint checkout");
    ci.with(|r| r.checkout(false))?;
    ci.run("sh deploy.sh", "sh deploy.sh", None, true, Some(vec!["prod".into()]))?;

    step("3.5", "bob leaves the team");
    alice.online().await?;
    for g in ["dev", "prod"] {
        alice.cmd(&format!("tint group remove {g} bob"));
        alice.with(|r| {
            let id = r.group(g).unwrap().members.values().find(|m| m.card.name == "bob").unwrap().card.id;
            let ch = r.remove_member(g, &id, "offboarded")?;
            ui::change(g, "removed bob", &ch);
            Ok(())
        })?;
    }
    note("prod still says quorum 2, but bob can't vote on his own removal and alice is the only other admin: 1 of 1.");
    note("no system can make bob forget. tint's job is to tell you exactly what he knew.");

    step("3.6", "alice rotates one key; status tracks what's still exposed");
    alice.write(".env", "STRIPE_KEY=sk_test_51HxQ2rotatedAfterBob\nDATABASE_URL=postgres://dev:devpass123@localhost/app\n")?;
    alice.snapshot("rotate stripe after offboarding")?;
    alice.status()?;

    step("3.7", "bob tries to sync: replication to him ends with his membership");
    bob.sync(&alice).await?;
    ci.sync(&alice).await?;
    bob.sync(&ci).await?;
    note("he keeps what he already had (hence the rotation list), and gets nothing new from anyone.");
    Ok(())
}
