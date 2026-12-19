//! `tint run`: use secrets without seeing them.
//!
//! Secrets are injected into the child's environment and never written to disk. Output is
//! scrubbed by exact match: tint knows every value you can read, so it can redact them
//! precisely instead of guessing with regexes. With `--grant`, the caller is an agent:
//! only the granted keys are injected, scrubbing is forced, expiry is checked, and every
//! use lands in the audit log.

use std::collections::BTreeMap;
use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

use anyhow::{Context, Result, bail};

use crate::repo::{Grant, Repo, now};

pub struct RunOpts {
    pub grant: Option<String>,
    pub scrub: bool,
    pub layers: Option<Vec<String>>,
    /// Prepended to every output line (used by the demos to indent).
    pub prefix: String,
}

pub struct RunResult {
    pub code: i32,
    pub scrubbed: usize,
    pub injected: Vec<String>,
}

pub fn create_grant(repo: &mut Repo, agent: &str, keys: Vec<String>, ttl: u64) -> Grant {
    let id = format!("g-{}", &hex::encode(crate::crypto::random32())[..6]);
    let g = Grant { id: id.clone(), agent: agent.into(), keys, created: now(), expires: now() + ttl };
    repo.store.grants.insert(id, g.clone());
    g
}

struct Scrubber(Vec<(String, String)>);

impl Scrubber {
    fn new(secrets: Vec<(String, String, String)>) -> Self {
        let mut pairs = vec![];
        for (k, v, _) in secrets {
            pairs.push((v.clone(), format!("‹{k}›")));
            pairs.push((data_encoding::BASE64.encode(v.as_bytes()), format!("‹{k}:base64›")));
        }
        pairs.sort_by_key(|(v, _)| std::cmp::Reverse(v.len()));
        Scrubber(pairs)
    }
    fn apply(&self, line: &str) -> (String, usize) {
        let mut out = line.to_string();
        let mut n = 0;
        for (v, tag) in &self.0 {
            let c = out.matches(v.as_str()).count();
            if c > 0 {
                n += c;
                out = out.replace(v.as_str(), tag);
            }
        }
        (out, n)
    }
}

pub fn run(repo: &mut Repo, cmd: &[String], opts: RunOpts) -> Result<RunResult> {
    if cmd.is_empty() {
        bail!("nothing to run: `tint run -- <command> [args]`");
    }
    let mut env: BTreeMap<String, (String, String)> = repo.env(opts.layers.as_deref())?;
    let mut scrub = opts.scrub;
    let mut who = repo.device.name.clone();
    let cmdline = cmd.join(" ");
    if let Some(gid) = &opts.grant {
        let g = repo.store.grants.get(gid).cloned().with_context(|| format!("no grant `{gid}`"))?;
        who = format!("agent:{}", g.agent);
        if now() >= g.expires {
            repo.audit(&who, &cmdline, vec![], &format!("denied: grant {gid} expired"));
            repo.save()?;
            bail!("grant {gid} for `{}` expired; ask a human for a new one", g.agent);
        }
        env.retain(|k, _| g.keys.contains(k));
        scrub = true;
    }
    let injected: Vec<String> = env.keys().cloned().collect();
    let scrubber = Scrubber::new(if scrub { repo.known_secrets()? } else { vec![] });

    let mut child = Command::new(&cmd[0])
        .args(&cmd[1..])
        .current_dir(&repo.root)
        .envs(env.iter().map(|(k, (v, _))| (k, v)))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .with_context(|| format!("failed to start `{}`", cmd[0]))?;

    let pump = |r: Box<dyn std::io::Read + Send>, to_err: bool, prefix: String, sc: &Scrubber| -> usize {
        let mut n = 0;
        for line in BufReader::new(r).lines().map_while(|l| l.ok()) {
            let (line, c) = sc.apply(&line);
            n += c;
            if to_err {
                let _ = writeln!(std::io::stderr(), "{prefix}{line}");
            } else {
                let _ = writeln!(std::io::stdout(), "{prefix}{line}");
            }
        }
        n
    };
    let out = child.stdout.take().unwrap();
    let err = child.stderr.take().unwrap();
    let scrubbed = std::thread::scope(|s| {
        let a = s.spawn(|| pump(Box::new(out), false, opts.prefix.clone(), &scrubber));
        let b = s.spawn(|| pump(Box::new(err), true, opts.prefix.clone(), &scrubber));
        a.join().unwrap() + b.join().unwrap()
    });
    let code = child.wait()?.code().unwrap_or(-1);
    repo.audit(&who, &cmdline, injected.clone(), &format!("exit {code}, {scrubbed} value(s) scrubbed"));
    repo.save()?;
    Ok(RunResult { code, scrubbed, injected })
}
