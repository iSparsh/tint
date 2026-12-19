//! A git remote as tint's always-on "mailbox".
//!
//! Every replicated item (sealed envelopes, signed group ops, signed refs) is stored as a file in
//! a commit on the hidden ref `refs/tint/data` of a git remote. Peers push their items and pull
//! others'. Everything is already sealed (AES-256-GCM) and signed (ML-DSA-87), and `Repo::absorb`
//! already validates and filters whatever comes in, so the mailbox needs no crypto and no trust
//! logic of its own: it is a dumb, append-only bag of files with union merge semantics.
//!
//! Layout on the remote (commit tree of `refs/tint/data`):
//!   * `envs/<hex id>`   = postcard(Envelope)
//!   * `ops/<hex hash>`  = postcard(SignedOp)
//!   * `refs/<hex sha384(name ‖ 0x00 ‖ author)>` = postcard(SignedRef)
//!   * `README`          = a plain-text note
//!
//! What the host (and anyone who can read the repo) learns: ciphertext sizes, group names, member
//! cards (device names + public keys), the membership op DAG and timing. Not a single plaintext
//! byte. On a public repo that metadata is public too, so point tint at a private remote.

use std::collections::BTreeMap;
use std::io::Write;
use std::process::{Command, Stdio};

use anyhow::{Context, Result, bail};

use crate::crypto;
use crate::group::SignedOp;
use crate::model::Envelope;
use crate::repo::{AbsorbReport, Bundle, Inventory, Repo, SignedRef};

const DATA_REF: &str = "refs/tint/data";

const README: &str = "tint mailbox: sealed, signed items synced by tint; safe to ignore.\n";

/// The outcome of a full mailbox sync.
pub struct MailboxReport {
    pub pulled: AbsorbReport,
    /// Items new to the remote as a result of this sync.
    pub pushed: usize,
    pub remote: String,
}

/// fetch → absorb → heal keys → save → merge → push.
pub fn sync(repo: &mut Repo, remote: &str) -> Result<MailboxReport> {
    let pulled = pull(repo, remote)?;
    // Approvals or removals that arrived may leave keys to share or rotate; push the fix too.
    repo.heal_all()?;
    repo.save()?;
    let pushed = push(repo, remote)?;
    Ok(MailboxReport { pulled, pushed, remote: remote.to_string() })
}

/// Fetch the remote mailbox and fold whatever is there into the local repo.
pub fn pull(repo: &mut Repo, remote: &str) -> Result<AbsorbReport> {
    // Ops come back in path (hash) order; `absorb` admits them as their parents land.
    let bundle = fetch_bundle(repo, remote)?;
    Ok(repo.absorb(bundle))
}

/// Merge local items into the remote mailbox (union, never delete) and push. Returns the number of
/// items that were new to the remote.
pub fn push(repo: &mut Repo, remote: &str) -> Result<usize> {
    const MAX_ATTEMPTS: usize = 5;
    for attempt in 1..=MAX_ATTEMPTS {
        let commit = fetch_commit(repo, remote)?;
        let remote_tree = match &commit {
            Some(c) => read_tree(repo, c)?,
            None => BTreeMap::new(),
        };
        let bundle = repo.bundle_for(&Inventory::default());
        let (mut merged, pushed) = merge(&remote_tree, &bundle)?;
        merged.insert("README".to_string(), README.as_bytes().to_vec());
        if merged == remote_tree {
            return Ok(0);
        }
        write_tree(repo, remote, &merged, commit.as_deref(), item_count(&merged))?;

        let src = format!("refs/tint/local/{remote}");
        let out = base_git(repo)?
            .args(["push", remote, &format!("{src}:{DATA_REF}")])
            .output()
            .with_context(|| format!("git push {remote}"))?;
        if out.status.success() {
            return Ok(pushed);
        }
        let stderr = String::from_utf8_lossy(&out.stderr);
        let lower = stderr.to_lowercase();
        if lower.contains("non-fast-forward") || lower.contains("[rejected]") {
            if attempt == MAX_ATTEMPTS {
                bail!("git push {remote} rejected after {MAX_ATTEMPTS} attempts (someone else is pushing): {}", stderr.trim());
            }
            continue; // fetch again, re-merge, retry
        }
        bail!("git push {remote} failed: {}", stderr.trim());
    }
    unreachable!("loop always returns or bails")
}

/// "origin" if configured, else the first `git remote` entry, else None.
pub fn default_remote(repo: &Repo) -> Option<String> {
    let out = base_git(repo).ok()?.arg("remote").output().ok()?;
    if !out.status.success() {
        return None;
    }
    let remotes: Vec<String> = String::from_utf8_lossy(&out.stdout)
        .lines()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .collect();
    if remotes.iter().any(|r| r == "origin") {
        Some("origin".to_string())
    } else {
        remotes.into_iter().next()
    }
}

// ---------- git plumbing ----------

/// A `git` command pointed at this repo's backing git store: `-C root` for a colocated repo
/// (`.git` is a dir or a jj shim file), or `--git-dir` for a non-colocated jj repo.
fn base_git(repo: &Repo) -> Result<Command> {
    let mut c = Command::new("git");
    if repo.root.join(".git").exists() {
        c.arg("-C").arg(&repo.root);
    } else if repo.root.join(".jj/repo/store/git").exists() {
        c.arg(format!("--git-dir={}", repo.root.join(".jj/repo/store/git").display()));
    } else {
        bail!("no git repository here: the git mailbox needs a git or jj repo with a remote");
    }
    Ok(c)
}

/// Fetch `refs/tint/data` from `remote` into `refs/tint/remote/<remote>`. Returns the fetched
/// commit, or `None` when the remote has no mailbox yet (an empty mailbox, not an error).
fn fetch_commit(repo: &Repo, remote: &str) -> Result<Option<String>> {
    let dst = format!("refs/tint/remote/{remote}");
    let refspec = format!("+{DATA_REF}:{dst}");
    let out = base_git(repo)?
        .args(["fetch", remote, &refspec])
        .output()
        .with_context(|| format!("git fetch {remote}"))?;
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        if stderr.to_lowercase().contains("couldn't find remote ref") {
            return Ok(None);
        }
        bail!("git fetch {remote} failed: {}", stderr.trim());
    }
    let rev = base_git(repo)?.args(["rev-parse", "--verify", &format!("{dst}^{{commit}}")]).output()?;
    if rev.status.success() {
        Ok(Some(String::from_utf8(rev.stdout)?.trim().to_string()))
    } else {
        Ok(None)
    }
}

/// Read every blob in a commit tree as a path → bytes map, using one `ls-tree` and one
/// `cat-file --batch` process.
fn read_tree(repo: &Repo, commit: &str) -> Result<BTreeMap<String, Vec<u8>>> {
    let ls = base_git(repo)?
        .args(["ls-tree", "-rz", commit])
        .output()
        .context("git ls-tree")?;
    if !ls.status.success() {
        bail!("git ls-tree failed: {}", String::from_utf8_lossy(&ls.stderr).trim());
    }
    let mut entries: Vec<(String, String)> = Vec::new(); // (oid, path)
    for chunk in ls.stdout.split(|b| *b == 0) {
        if chunk.is_empty() {
            continue;
        }
        let s = String::from_utf8_lossy(chunk);
        let Some((meta, path)) = s.split_once('\t') else { continue };
        if let Some(oid) = meta.split_whitespace().nth(2) {
            entries.push((oid.to_string(), path.to_string()));
        }
    }

    let mut child = base_git(repo)?
        .args(["cat-file", "--batch"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("spawn git cat-file --batch")?;
    {
        let stdin = child.stdin.as_mut().expect("piped stdin");
        for (oid, _) in &entries {
            writeln!(stdin, "{oid}")?;
        }
    }
    let output = child.wait_with_output()?;
    if !output.status.success() {
        bail!("git cat-file --batch failed: {}", String::from_utf8_lossy(&output.stderr).trim());
    }

    let mut map = BTreeMap::new();
    let mut rest: &[u8] = &output.stdout;
    for (_, path) in &entries {
        let nl = rest.iter().position(|&b| b == b'\n').with_context(|| format!("truncated cat-file header for {path}"))?;
        let header = std::str::from_utf8(&rest[..nl]).with_context(|| format!("bad cat-file header for {path}"))?;
        let size: usize = header.rsplit(' ').next().unwrap_or("0").parse().with_context(|| format!("bad cat-file size for {path}"))?;
        rest = &rest[nl + 1..];
        if rest.len() < size + 1 {
            bail!("truncated cat-file body for {path}");
        }
        map.insert(path.clone(), rest[..size].to_vec());
        rest = &rest[size + 1..];
    }
    Ok(map)
}

/// Decode a mailbox tree into the `Bundle` shape `Repo::absorb` understands.
fn fetch_bundle(repo: &Repo, remote: &str) -> Result<Bundle> {
    let commit = fetch_commit(repo, remote)?;
    let tree = match &commit {
        Some(c) => read_tree(repo, c)?,
        None => BTreeMap::new(),
    };
    let mut bundle = Bundle::default();
    for (path, bytes) in &tree {
        if path.starts_with("envs/") {
            if let Ok(env) = postcard::from_bytes::<Envelope>(bytes) {
                bundle.envs.push(env);
            }
        } else if path.starts_with("ops/") {
            if let Ok(op) = postcard::from_bytes::<SignedOp>(bytes) {
                bundle.ops.push(op);
            }
        } else if path.starts_with("refs/")
            && let Ok(r) = postcard::from_bytes::<SignedRef>(bytes) {
                bundle.refs.push(r);
            }
        // `README` and anything else are ignored.
    }
    Ok(bundle)
}

/// Union-merge local items into the remote tree by path. Returns the merged tree and the number of
/// items that were added to (or changed on) the remote.
fn merge(remote: &BTreeMap<String, Vec<u8>>, bundle: &Bundle) -> Result<(BTreeMap<String, Vec<u8>>, usize)> {
    let mut out = remote.clone();
    let mut pushed = 0usize;

    for e in &bundle.envs {
        let path = format!("envs/{}", hex::encode(e.id));
        let bytes = postcard::to_stdvec(e)?;
        match out.get(&path) {
            None => {
                out.insert(path, bytes);
                pushed += 1;
            }
            Some(old) => {
                // Publish flips a sealed envelope to public under the same id: prefer the public one.
                let old_public = postcard::from_bytes::<Envelope>(old).map(|x| x.is_public()).unwrap_or(false);
                if e.is_public() && !old_public {
                    out.insert(path, bytes);
                    pushed += 1;
                }
            }
        }
    }

    for op in &bundle.ops {
        let path = format!("ops/{}", hex::encode(op.hash()));
        // Identical by construction (the path is the op hash), so only ever add, never replace.
        if let std::collections::btree_map::Entry::Vacant(e) = out.entry(path) {
            e.insert(postcard::to_stdvec(op)?);
            pushed += 1;
        }
    }

    for r in &bundle.refs {
        let h = crypto::sha384(&[r.name.as_bytes(), &[0], r.author.as_ref()]);
        let path = format!("refs/{}", hex::encode(h));
        let bytes = postcard::to_stdvec(r)?;
        match out.get(&path) {
            None => {
                out.insert(path, bytes);
                pushed += 1;
            }
            Some(old) => {
                let keep = postcard::from_bytes::<SignedRef>(old).map(|x| r.seq > x.seq).unwrap_or(false);
                if keep {
                    out.insert(path, bytes);
                    pushed += 1;
                }
            }
        }
    }

    Ok((out, pushed))
}

/// Write `tree` as a new commit on `refs/tint/local/<remote>` via a single `git fast-import`.
fn write_tree(repo: &Repo, remote: &str, tree: &BTreeMap<String, Vec<u8>>, parent: Option<&str>, n_items: usize) -> Result<()> {
    let ref_name = format!("refs/tint/local/{remote}");
    let msg = format!("tint mailbox: {n_items} items");
    let now = crate::repo::now();

    let mut input: Vec<u8> = Vec::new();
    input.extend_from_slice(format!("commit {ref_name}\n").as_bytes());
    input.extend_from_slice(format!("author tint <tint@localhost> {now} +0000\n").as_bytes());
    input.extend_from_slice(format!("committer tint <tint@localhost> {now} +0000\n").as_bytes());
    input.extend_from_slice(format!("data {}\n{}\n", msg.len(), msg).as_bytes());
    if let Some(p) = parent {
        input.extend_from_slice(format!("from {p}\n").as_bytes());
    }
    input.extend_from_slice(b"deleteall\n");
    for (path, data) in tree {
        input.extend_from_slice(format!("M 100644 inline {path}\n").as_bytes());
        input.extend_from_slice(format!("data {}\n", data.len()).as_bytes());
        input.extend_from_slice(data);
        input.push(b'\n');
    }

    let mut child = base_git(repo)?
        .args(["fast-import", "--quiet"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("spawn git fast-import")?;
    child.stdin.take().expect("piped stdin").write_all(&input)?;
    let out = child.wait_with_output()?;
    if !out.status.success() {
        bail!("git fast-import failed: {}", String::from_utf8_lossy(&out.stderr).trim());
    }
    Ok(())
}

fn item_count(tree: &BTreeMap<String, Vec<u8>>) -> usize {
    tree.keys().filter(|p| p.starts_with("envs/") || p.starts_with("ops/") || p.starts_with("refs/")).count()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;
    use crate::repo::Repo;
    use crate::vault::Factor;

    fn tmp(name: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!(
            "tint-mailbox-{}-{name}-{}",
            std::process::id(),
            crate::crypto::short(crate::crypto::random32())
        ));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    fn init(name: &str) -> Repo {
        Repo::init(&tmp(name), name, Some(vec![Factor::File])).unwrap()
    }

    fn git_init(repo: &Repo, bare: &Path) {
        let g = |args: &[&str]| {
            let out = Command::new("git").arg("-C").arg(&repo.root).args(args).output().unwrap();
            assert!(out.status.success(), "git {args:?} failed: {}", String::from_utf8_lossy(&out.stderr));
        };
        g(&["init", "-q"]);
        g(&["config", "user.name", "tint-test"]);
        g(&["config", "user.email", "tint@test.local"]);
        let out = Command::new("git").arg("-C").arg(&repo.root).args(["remote", "add", "origin"]).arg(bare).output().unwrap();
        assert!(out.status.success(), "git remote add failed: {}", String::from_utf8_lossy(&out.stderr));
    }

    fn remote_paths(bare: &Path) -> Vec<String> {
        let out = Command::new("git")
            .arg(format!("--git-dir={}", bare.display()))
            .args(["ls-tree", "-r", "--name-only", DATA_REF])
            .output()
            .unwrap();
        assert!(out.status.success(), "ls-tree on bare failed: {}", String::from_utf8_lossy(&out.stderr));
        String::from_utf8_lossy(&out.stdout).lines().map(str::to_string).collect()
    }

    #[test]
    fn syncs_and_preserves_untrusted_items() {
        let dir = tmp("bare");
        let bare = dir.join("remote.git");
        let st = Command::new("git").args(["init", "--bare", "-q"]).arg(&bare).status().unwrap();
        assert!(st.success());

        let mut a = init("alice");
        let mut b = init("bob");
        git_init(&a, &bare);
        git_init(&b, &bare);

        std::fs::write(a.root.join(".env"), "TOKEN=super-secret-value-1\n").unwrap();
        a.create_group("dev", None).unwrap();
        a.snapshot("one").unwrap();
        // Mutual trust (both completed the pairing ceremony), then add B to the group.
        a.store.trusted.insert(b.me());
        b.store.trusted.insert(a.me());
        let card = b.device.card();
        a.add_member("dev", &card, crate::group::Tier::Member, None).unwrap();
        a.snapshot("add bob").unwrap();

        // A syncs first: pushes its items into the empty mailbox.
        let r = sync(&mut a, "origin").unwrap();
        assert!(r.pushed > 0, "first sync should push A's items");

        // B syncs: pulls A's items and can read the secret.
        sync(&mut b, "origin").unwrap();
        assert_eq!(b.env(None).unwrap()["TOKEN"].0, "super-secret-value-1");

        // A second A sync has nothing new to push.
        let r2 = sync(&mut a, "origin").unwrap();
        assert_eq!(r2.pushed, 0);

        // An untrusted third repo pushes its own group into the same mailbox.
        let mut c = init("carol");
        git_init(&c, &bare);
        c.create_group("rogue", None).unwrap();
        let rogue: Vec<String> = c.store.ops["rogue"].keys().map(|h| format!("ops/{}", hex::encode(h))).collect();
        let rc = sync(&mut c, "origin").unwrap();
        assert!(rc.pushed > 0, "C should push its own group op");

        // A syncs again: it rejects C's op locally, but the mailbox still holds it.
        let r3 = sync(&mut a, "origin").unwrap();
        assert_eq!(r3.pushed, 0);
        assert!(r3.pulled.rejected > 0, "A must reject C's untrusted group");

        let paths = remote_paths(&bare);
        assert!(rogue.iter().all(|p| paths.contains(p)), "C's ops must remain on the remote even though A rejected them");
        assert!(a.store.ops.get("rogue").is_none());
    }
}
