//! The local vault key: what has to be present before anything secret on this disk opens.
//!
//! Nothing secret is stored in the clear. The device's private keys, cached epoch keys,
//! grants, audit log and peer list sit in SQLite encrypted under one 256-bit *vault key*.
//! The vault key itself is never stored. It is derived from one or more **factors**, each
//! a 32-byte secret kept somewhere an offline copy of `.tint/` can't reach:
//!
//! | factor     | where the 32 bytes live                                                   |
//! |------------|---------------------------------------------------------------------------|
//! | `keyring`  | OS credential store: macOS Keychain, Windows Credential Manager (DPAPI),  |
//! |            | Linux Secret Service (gnome-keyring / KWallet)                            |
//! | `hardware` | sealed by a non-exportable key in the TPM 2.0 / Secure Enclave            |
//! |            | (build with `--features hardware`; uses GoDaddy's `hardware-enclave`)     |
//! | `passphrase` | PBKDF2-HMAC-SHA-384 (600k) of `TINT_PASSPHRASE`                         |
//! | `env`      | `TINT_VAULT_SECRET`, for ephemeral CI runners given one secret by the CI  |
//! | `file`     | `.tint/vault.key` (0600). Testing only: offers no protection at rest.     |
//!
//! vault key = HKDF-SHA-384(salt = "tint/vault/v1" ‖ vault id, ikm = factor₁ ‖ … ‖ factorₙ).
//! Every listed factor is required (AND). Combining `keyring` with `hardware` matters for
//! post-quantum safety: the hardware wrap is ECIES on P-256 (all a Secure Enclave can do),
//! which a future quantum attacker holding a disk image could undo. The keyring secret is
//! protected by symmetric OS keys, so the combination stays sealed.

use std::fs;
use std::path::Path;

use anyhow::{Context, Result, anyhow, bail};
use zeroize::Zeroizing;

use crate::crypto::{self, Key32};

pub const SERVICE: &str = "tint";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Factor {
    Keyring,
    Hardware,
    Passphrase,
    Env,
    File,
}

impl Factor {
    pub fn name(self) -> &'static str {
        match self {
            Factor::Keyring => "keyring",
            Factor::Hardware => "hardware",
            Factor::Passphrase => "passphrase",
            Factor::Env => "env",
            Factor::File => "file",
        }
    }
    pub fn parse(s: &str) -> Result<Self> {
        Ok(match s.trim() {
            "keyring" => Factor::Keyring,
            "hardware" | "tpm" | "secure-enclave" => Factor::Hardware,
            "passphrase" => Factor::Passphrase,
            "env" => Factor::Env,
            "file" => Factor::File,
            o => bail!("unknown keystore factor `{o}` (keyring, hardware, passphrase, env, file)"),
        })
    }
    pub fn parse_list(s: &str) -> Result<Vec<Self>> {
        let v: Vec<_> = s.split(',').filter(|x| !x.trim().is_empty()).map(Self::parse).collect::<Result<_>>()?;
        if v.is_empty() {
            bail!("no keystore factors given");
        }
        Ok(v)
    }
}

/// What's recorded (in the clear) about a vault: its id and which factors open it.
#[derive(Clone, Debug)]
pub struct VaultMeta {
    pub id: String,
    pub factors: Vec<Factor>,
    pub pass_salt: [u8; 32],
}

impl VaultMeta {
    pub fn describe(&self) -> String {
        self.factors.iter().map(|f| f.name()).collect::<Vec<_>>().join(" + ")
    }
}

/// The factors `tint init` uses when none are asked for: hardware + keyring where possible.
pub fn default_factors() -> Result<Vec<Factor>> {
    if let Ok(s) = std::env::var("TINT_KEYSTORE") {
        return Factor::parse_list(&s);
    }
    let mut v = vec![];
    if hardware_available() {
        v.push(Factor::Hardware);
    }
    if keyring_available() {
        v.push(Factor::Keyring);
    }
    if v.is_empty() {
        bail!(
            "no secure keystore found on this machine (no OS keyring, no TPM/Secure Enclave).\n\
             choose explicitly: `--keystore passphrase` (set TINT_PASSPHRASE), `--keystore env` (CI), \
             or `--keystore file` (testing only: no protection at rest)"
        );
    }
    Ok(v)
}

pub fn keyring_available() -> bool {
    keyring::Entry::store_status().is_ok()
}

#[cfg(feature = "hardware")]
pub fn hardware_available() -> bool {
    use hardware_enclave::{EnclaveConfig, create_encryptor};
    create_encryptor(&EnclaveConfig::new(SERVICE, "probe")).is_ok_and(|e| !matches!(e.backend_kind(), hardware_enclave::BackendKind::Keyring))
}

#[cfg(not(feature = "hardware"))]
pub fn hardware_available() -> bool {
    false
}

/// Create the factor secrets for a new vault and return the derived vault key.
pub fn create(dir: &Path, factors: &[Factor]) -> Result<(VaultMeta, Zeroizing<Key32>)> {
    let meta = VaultMeta { id: hex::encode(crypto::random_bytes::<16>()), factors: factors.to_vec(), pass_salt: crypto::random32() };
    let mut parts = vec![];
    for f in factors {
        let secret = match f {
            Factor::Keyring => {
                let s = Zeroizing::new(crypto::random32());
                entry(&meta)?.set_secret(s.as_slice()).map_err(|e| anyhow!("OS keyring: {e}"))?;
                s
            }
            Factor::Hardware => hardware_create(dir, &meta)?,
            Factor::Passphrase => passphrase(&meta)?,
            Factor::Env => env_secret().or_else(|_| {
                let s = Zeroizing::new(crypto::random32());
                eprintln!(
                    "  set this in your CI secrets as TINT_VAULT_SECRET (shown once):\n  {}",
                    crypto::encode_b32("tintvault", s.as_slice())
                );
                Ok::<_, anyhow::Error>(s)
            })?,
            Factor::File => {
                let s = Zeroizing::new(crypto::random32());
                write_private(&dir.join("vault.key"), s.as_slice())?;
                s
            }
        };
        parts.push((*f, secret));
    }
    let key = combine(&meta, &parts);
    Ok((meta, key))
}

/// Re-derive the vault key from its factors. Fails if any one of them is missing.
pub fn open(dir: &Path, meta: &VaultMeta) -> Result<Zeroizing<Key32>> {
    let mut parts = vec![];
    for f in &meta.factors {
        let secret = match f {
            Factor::Keyring => {
                let v = entry(meta)?
                    .get_secret()
                    .map_err(|e| anyhow!("vault factor `keyring` unavailable ({e}); is your OS keyring unlocked?"))?;
                Zeroizing::new(v.as_slice().try_into().map_err(|_| anyhow!("keyring entry has the wrong length"))?)
            }
            Factor::Hardware => hardware_open(dir, meta)?,
            Factor::Passphrase => passphrase(meta)?,
            Factor::Env => env_secret()?,
            Factor::File => {
                let v = fs::read(dir.join("vault.key")).context("vault factor `file` missing (.tint/vault.key)")?;
                Zeroizing::new(v.as_slice().try_into().map_err(|_| anyhow!("vault.key has the wrong length"))?)
            }
        };
        parts.push((*f, secret));
    }
    Ok(combine(meta, &parts))
}

fn combine(meta: &VaultMeta, parts: &[(Factor, Zeroizing<Key32>)]) -> Zeroizing<Key32> {
    let mut ikm = Zeroizing::new(vec![]);
    for (f, s) in parts {
        ikm.extend_from_slice(f.name().as_bytes());
        ikm.extend_from_slice(s.as_slice());
    }
    Zeroizing::new(crypto::hkdf384(format!("tint/vault/v1/{}", meta.id).as_bytes(), &ikm, &[b"vault key"]))
}

fn entry(meta: &VaultMeta) -> Result<keyring::Entry> {
    keyring::Entry::new(SERVICE, &format!("vault-{}", meta.id)).map_err(|e| anyhow!("OS keyring unavailable: {e}"))
}

fn env_secret() -> Result<Zeroizing<Key32>> {
    let s = std::env::var("TINT_VAULT_SECRET").context("vault factor `env` needs TINT_VAULT_SECRET")?;
    let v = Zeroizing::new(crypto::decode_b32("tintvault", &s)?);
    Ok(Zeroizing::new(v.as_slice().try_into().map_err(|_| anyhow!("TINT_VAULT_SECRET has the wrong length"))?))
}

fn passphrase(meta: &VaultMeta) -> Result<Zeroizing<Key32>> {
    let p = Zeroizing::new(std::env::var("TINT_PASSPHRASE").context("vault factor `passphrase` needs TINT_PASSPHRASE")?);
    let mut out = Zeroizing::new([0u8; 32]);
    aws_lc_rs::pbkdf2::derive(aws_lc_rs::pbkdf2::PBKDF2_HMAC_SHA384, std::num::NonZeroU32::new(600_000).unwrap(), &meta.pass_salt, p.as_bytes(), out.as_mut_slice());
    Ok(out)
}

pub fn write_private(path: &Path, data: &[u8]) -> Result<()> {
    fs::write(path, data)?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(path, fs::Permissions::from_mode(0o600))?;
    }
    Ok(())
}

#[cfg(feature = "hardware")]
fn hardware_create(dir: &Path, meta: &VaultMeta) -> Result<Zeroizing<Key32>> {
    use hardware_enclave::{AccessPolicy, EnclaveConfig, create_encryptor};
    let label = format!("vault-{}", meta.id);
    let enc = create_encryptor(&EnclaveConfig::new(SERVICE, &label)).map_err(|e| anyhow!("hardware keystore: {e}"))?;
    enc.generate_key(&label, AccessPolicy::None).map_err(|e| anyhow!("hardware keygen: {e}"))?;
    let s = Zeroizing::new(crypto::random32());
    let blob = enc.encrypt(&label, s.as_slice()).map_err(|e| anyhow!("hardware seal: {e}"))?;
    write_private(&dir.join("hardware.blob"), &blob)?;
    Ok(s)
}

#[cfg(feature = "hardware")]
fn hardware_open(dir: &Path, meta: &VaultMeta) -> Result<Zeroizing<Key32>> {
    use hardware_enclave::{EnclaveConfig, create_encryptor};
    let label = format!("vault-{}", meta.id);
    let enc = create_encryptor(&EnclaveConfig::new(SERVICE, &label)).map_err(|e| anyhow!("hardware keystore: {e}"))?;
    let blob = fs::read(dir.join("hardware.blob")).context("vault factor `hardware` missing (.tint/hardware.blob)")?;
    let pt = enc.decrypt(&label, &blob).map_err(|e| anyhow!("hardware unseal failed: {e}"))?;
    Ok(Zeroizing::new(pt.as_slice().try_into().map_err(|_| anyhow!("hardware blob has the wrong length"))?))
}

#[cfg(not(feature = "hardware"))]
fn hardware_create(_: &Path, _: &VaultMeta) -> Result<Zeroizing<Key32>> {
    bail!("this tint was built without hardware keystore support (rebuild with `--features hardware`)")
}

#[cfg(not(feature = "hardware"))]
fn hardware_open(dir: &Path, meta: &VaultMeta) -> Result<Zeroizing<Key32>> {
    hardware_create(dir, meta)
}
