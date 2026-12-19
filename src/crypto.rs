//! Keys, post-quantum key wrapping and symmetric sealing. CNSA 2.0 suite, via AWS-LC.
//!
//! | purpose              | algorithm                                                   |
//! |----------------------|-------------------------------------------------------------|
//! | key establishment    | ML-KEM-1024 (FIPS 203), combined with ECDH P-384            |
//! | combiner / KDF       | HKDF-SHA-384 (SP 800-56C rev2, ML-KEM secret first)         |
//! | signatures           | ML-DSA-87 (FIPS 204), pure mode                             |
//! | symmetric            | AES-256-GCM (SP 800-38D), a fresh derived key per message   |
//! | hashing / ids / MACs | SHA-384, HMAC-SHA-384                                        |
//!
//! ML-KEM-1024 alone meets CNSA 2.0. The P-384 share is CNSA 1.0 and is kept as a
//! hedge: an attacker has to break *both* to recover a wrapped key. Build with
//! `--features fips` to link the FIPS 140-3 validated AWS-LC module.
//!
//! A device holds four keypairs: ML-DSA-87 (identity: its id is SHA-384 of this
//! public key), ML-KEM-1024 + P-384 (receive wrapped group keys), and an ed25519
//! key that is only its iroh *transport* address. The card binds all of them under
//! one ML-DSA signature, so "who is this QUIC peer" resolves to a PQ identity.

use std::fmt;

use anyhow::{Context, Result, anyhow, bail};
use aws_lc_rs::aead::{AES_256_GCM, Aad, LessSafeKey, Nonce, UnboundKey};
use aws_lc_rs::agreement::{self, ECDH_P384, PrivateKey, UnparsedPublicKey};
use aws_lc_rs::encoding::AsBigEndian;
use aws_lc_rs::kem::{Ciphertext, DecapsulationKey, EncapsulationKey, ML_KEM_1024};
use aws_lc_rs::signature::{KeyPair, ML_DSA_87, ML_DSA_87_SIGNING, PqdsaKeyPair, UnparsedPublicKey as SigPublicKey};
use aws_lc_rs::{digest, hkdf, hmac, rand::SecureRandom, rand::SystemRandom};
use serde::{Deserialize, Serialize};
use serde_big_array::BigArray;
use zeroize::{Zeroize, Zeroizing};

/// A SHA-384 digest: device ids, object ids, op hashes.
#[derive(Serialize, Deserialize, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Id(#[serde(with = "BigArray")] pub [u8; 48]);

pub type DeviceId = Id;
/// An AES-256 key.
pub type Key32 = [u8; 32];

impl Id {
    pub const ZERO: Id = Id([0; 48]);
}
impl Default for Id {
    fn default() -> Self {
        Id::ZERO
    }
}
impl AsRef<[u8]> for Id {
    fn as_ref(&self) -> &[u8] {
        &self.0
    }
}
impl fmt::Display for Id {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", &hex::encode(self.0)[..10])
    }
}
impl fmt::Debug for Id {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Display::fmt(self, f)
    }
}

pub fn short(id: impl AsRef<[u8]>) -> String {
    hex::encode(&id.as_ref()[..5])
}

pub fn random_bytes<const N: usize>() -> [u8; N] {
    let mut k = [0u8; N];
    SystemRandom::new().fill(&mut k).expect("system RNG");
    k
}

pub fn random32() -> Key32 {
    random_bytes()
}

// ---------- hashing & derivation ----------

pub fn sha384(parts: &[&[u8]]) -> Id {
    let mut ctx = digest::Context::new(&digest::SHA384);
    for p in parts {
        ctx.update(&(p.len() as u64).to_be_bytes());
        ctx.update(p);
    }
    Id(ctx.finish().as_ref().try_into().unwrap())
}

pub fn hmac384(key: &[u8], parts: &[&[u8]]) -> [u8; 48] {
    let k = hmac::Key::new(hmac::HMAC_SHA384, key);
    let mut ctx = hmac::Context::with_key(&k);
    for p in parts {
        ctx.update(&(p.len() as u64).to_be_bytes());
        ctx.update(p);
    }
    ctx.sign().as_ref().try_into().unwrap()
}

struct Len(usize);
impl hkdf::KeyType for Len {
    fn len(&self) -> usize {
        self.0
    }
}

/// HKDF-SHA-384 extract-then-expand to a 32-byte key.
pub fn hkdf384(salt: &[u8], ikm: &[u8], info: &[&[u8]]) -> Key32 {
    let prk = hkdf::Salt::new(hkdf::HKDF_SHA384, salt).extract(ikm);
    let mut out = [0u8; 32];
    prk.expand(info, Len(32)).expect("hkdf length").fill(&mut out).expect("hkdf fill");
    out
}

/// Derive a labelled subkey (domain separation for one root key).
pub fn derive(key: &[u8], label: &str) -> Key32 {
    hkdf384(b"tint/derive/v1", key, &[label.as_bytes()])
}

// ---------- device ----------

/// Everything secret about a device. Lives on disk only encrypted under the vault key.
#[derive(Serialize, Deserialize, Clone)]
pub struct DeviceSecrets {
    pub name: String,
    pub dsa_seed: Key32,
    pub kem_dk: Vec<u8>,
    /// AWS-LC can't re-derive the encapsulation key from raw dk bytes, so keep it.
    pub kem_ek: Vec<u8>,
    pub ecdh: Vec<u8>,
    pub iroh: Key32,
    pub self_key: Key32,
}

impl Drop for DeviceSecrets {
    fn drop(&mut self) {
        self.dsa_seed.zeroize();
        self.kem_dk.zeroize();
        self.ecdh.zeroize();
        self.iroh.zeroize();
        self.self_key.zeroize();
    }
}

/// A device: one laptop, one CI runner, one agent sandbox.
pub struct Device {
    pub name: String,
    sk: DeviceSecrets,
    dsa: PqdsaKeyPair,
    kem: DecapsulationKey,
    ecdh: PrivateKey,
    pub secret: iroh::SecretKey,
    card: Card,
}

impl Device {
    pub fn generate(name: &str) -> Result<Self> {
        let kem = DecapsulationKey::generate(&ML_KEM_1024).map_err(|_| anyhow!("ML-KEM keygen failed"))?;
        let ecdh = PrivateKey::generate(&ECDH_P384).map_err(|_| anyhow!("P-384 keygen failed"))?;
        let ecdh_bytes = AsBigEndian::<aws_lc_rs::encoding::EcPrivateKeyBin>::as_be_bytes(&ecdh).map_err(|_| anyhow!("P-384 export"))?;
        let sk = DeviceSecrets {
            name: name.to_string(),
            dsa_seed: random32(),
            kem_dk: kem.key_bytes().map_err(|_| anyhow!("ML-KEM export"))?.as_ref().to_vec(),
            kem_ek: kem.encapsulation_key().and_then(|e| e.key_bytes().map(|b| b.as_ref().to_vec())).map_err(|_| anyhow!("ML-KEM pk"))?,
            ecdh: ecdh_bytes.as_ref().to_vec(),
            iroh: random32(),
            self_key: random32(),
        };
        Self::from_secrets(sk)
    }

    pub fn from_secrets(sk: DeviceSecrets) -> Result<Self> {
        let dsa = PqdsaKeyPair::from_seed(&ML_DSA_87_SIGNING, &sk.dsa_seed).map_err(|_| anyhow!("bad ML-DSA seed"))?;
        let kem = DecapsulationKey::new(&ML_KEM_1024, &sk.kem_dk).map_err(|_| anyhow!("bad ML-KEM key"))?;
        let ecdh = PrivateKey::from_private_key(&ECDH_P384, &sk.ecdh).map_err(|_| anyhow!("bad P-384 key"))?;
        let secret = iroh::SecretKey::from_bytes(&sk.iroh);
        let sig_pk = dsa.public_key().as_ref().to_vec();
        let mut card = Card {
            name: sk.name.clone(),
            id: sha384(&[b"tint/device/v1", &sig_pk]),
            sig_pk,
            kem_pk: sk.kem_ek.clone(),
            ecdh_pk: ecdh.compute_public_key().map_err(|_| anyhow!("P-384 pk"))?.as_ref().to_vec(),
            endpoint: *secret.public().as_bytes(),
            sig: vec![],
        };
        card.sig = sign_with(&dsa, &card.signed_bytes());
        Ok(Device { name: sk.name.clone(), sk, dsa, kem, ecdh, secret, card })
    }

    pub fn secrets(&self) -> &DeviceSecrets {
        &self.sk
    }

    pub fn id(&self) -> DeviceId {
        self.card.id
    }

    pub fn card(&self) -> Card {
        self.card.clone()
    }

    pub fn sign(&self, msg: &[u8]) -> Vec<u8> {
        sign_with(&self.dsa, msg)
    }

    /// Key for objects sealed to this device alone (drafts).
    pub fn self_key(&self) -> Key32 {
        self.sk.self_key
    }
}

fn sign_with(kp: &PqdsaKeyPair, msg: &[u8]) -> Vec<u8> {
    let mut sig = vec![0u8; ML_DSA_87_SIGNING.signature_len()];
    let n = kp.sign(msg, &mut sig).expect("ML-DSA sign");
    sig.truncate(n);
    sig
}

/// The public half of a device: what you hand to a teammate so they can add you.
#[derive(Serialize, Deserialize, Clone, Debug, PartialEq, Eq)]
pub struct Card {
    pub name: String,
    /// SHA-384 of `sig_pk`.
    pub id: DeviceId,
    /// ML-DSA-87 public key (2592 bytes).
    pub sig_pk: Vec<u8>,
    /// ML-KEM-1024 encapsulation key (1568 bytes).
    pub kem_pk: Vec<u8>,
    /// P-384 public key, uncompressed SEC1 (97 bytes).
    pub ecdh_pk: Vec<u8>,
    /// The iroh endpoint (ed25519) this device dials and answers from.
    pub endpoint: [u8; 32],
    /// ML-DSA signature over everything above.
    pub sig: Vec<u8>,
}

impl Card {
    /// What the card's signature covers: its identity. ML-DSA signing is randomized, so the
    /// same device re-signs its card differently in every process. Anything that must be
    /// stable (safety numbers, pairing codes) hashes these bytes, never the signature.
    pub fn signed_bytes(&self) -> Vec<u8> {
        postcard::to_stdvec(&("tint card v1", &self.name, &self.id, &self.sig_pk, &self.kem_pk, &self.ecdh_pk, &self.endpoint)).unwrap()
    }

    /// Self-consistency: the id is the hash of the signing key, and that key signed the card.
    pub fn verify(&self) -> bool {
        self.id == sha384(&[b"tint/device/v1", &self.sig_pk]) && self.keys_parse() && verify(&self.sig_pk, &self.signed_bytes(), &self.sig)
    }

    /// The KEM and ECDH keys are usable: a self-signed card with garbage keys would make every
    /// wrap to its owner fail, and with it every rekey of every group they join.
    fn keys_parse(&self) -> bool {
        EncapsulationKey::new(&ML_KEM_1024, &self.kem_pk).is_ok()
            && self.ecdh_pk.len() == 97
            && PrivateKey::generate(&ECDH_P384)
                .is_ok_and(|eph| agreement::agree(&eph, UnparsedPublicKey::new(&ECDH_P384, &self.ecdh_pk), (), |_| Ok(())).is_ok())
    }

    pub fn label(&self) -> String {
        format!("{}·{}", self.name, short(self.id))
    }

    pub fn check(&self, msg: &[u8], sig: &[u8]) -> bool {
        verify(&self.sig_pk, msg, sig)
    }
}

pub fn verify(sig_pk: &[u8], msg: &[u8], sig: &[u8]) -> bool {
    SigPublicKey::new(&ML_DSA_87, sig_pk).verify(msg, sig).is_ok()
}

// ---------- key wrapping (hybrid KEM) ----------

/// A 32-byte key sealed to one device: ML-KEM-1024 ⊕ ECDH-P384 → HKDF-SHA-384 → AES-256-GCM.
#[derive(Serialize, Deserialize, Clone, Debug)]
pub struct Wrap {
    pub kem_ct: Vec<u8>,
    pub eph: Vec<u8>,
    pub ct: Vec<u8>,
}

fn wrap_kek(ss_kem: &[u8], ss_ecdh: &[u8], w_kem_ct: &[u8], eph: &[u8], to: &Card, context: &[u8]) -> Zeroizing<Key32> {
    // SP 800-56C: Z' = Z_mlkem || Z_ecdh; bind both ciphertexts and both recipient keys.
    let ikm = Zeroizing::new([ss_kem, ss_ecdh].concat());
    let transcript = sha384(&[w_kem_ct, eph, &to.kem_pk, &to.ecdh_pk]);
    Zeroizing::new(hkdf384(&[b"tint/wrap/v1/".as_slice(), context].concat(), &ikm, &[&transcript.0]))
}

pub fn wrap_key(to: &Card, key: &Key32, context: &[u8]) -> Result<Wrap> {
    let ek = EncapsulationKey::new(&ML_KEM_1024, &to.kem_pk).map_err(|_| anyhow!("bad ML-KEM key in card for {}", to.name))?;
    let (kem_ct, ss_kem) = ek.encapsulate().map_err(|_| anyhow!("ML-KEM encapsulate"))?;
    let eph = PrivateKey::generate(&ECDH_P384).map_err(|_| anyhow!("P-384 keygen"))?;
    let eph_pub = eph.compute_public_key().map_err(|_| anyhow!("P-384 pk"))?.as_ref().to_vec();
    let ss_ecdh = agreement::agree(&eph, UnparsedPublicKey::new(&ECDH_P384, &to.ecdh_pk), anyhow!("ECDH failed for {}", to.name), |z| {
        Ok(Zeroizing::new(z.to_vec()))
    })?;
    let kem_ct = kem_ct.as_ref().to_vec();
    let kek = wrap_kek(ss_kem.as_ref(), &ss_ecdh, &kem_ct, &eph_pub, to, context);
    // Each KEK is used exactly once, so a fixed nonce is safe.
    let ct = gcm_seal(&kek, &[0u8; 12], context, key);
    Ok(Wrap { kem_ct, eph: eph_pub, ct })
}

pub fn unwrap_key(dev: &Device, w: &Wrap, context: &[u8]) -> Result<Key32> {
    let ss_kem = dev.kem.decapsulate(Ciphertext::from(w.kem_ct.as_slice())).map_err(|_| anyhow!("bad ML-KEM ciphertext"))?;
    let ss_ecdh =
        agreement::agree(&dev.ecdh, UnparsedPublicKey::new(&ECDH_P384, &w.eph), anyhow!("bad ECDH share"), |z| Ok(Zeroizing::new(z.to_vec())))?;
    let kek = wrap_kek(ss_kem.as_ref(), &ss_ecdh, &w.kem_ct, &w.eph, &dev.card, context);
    let pt = gcm_open(&kek, &[0u8; 12], context, &w.ct)?;
    pt.as_slice().try_into().map_err(|_| anyhow!("wrapped key has wrong length"))
}

// ---------- AEAD ----------

fn gcm_seal(key: &Key32, nonce: &[u8; 12], aad: &[u8], pt: &[u8]) -> Vec<u8> {
    let k = LessSafeKey::new(UnboundKey::new(&AES_256_GCM, key).expect("aes key"));
    let mut buf = pt.to_vec();
    k.seal_in_place_append_tag(Nonce::assume_unique_for_key(*nonce), Aad::from(aad), &mut buf).expect("seal");
    buf
}

fn gcm_open(key: &Key32, nonce: &[u8; 12], aad: &[u8], ct: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
    let k = LessSafeKey::new(UnboundKey::new(&AES_256_GCM, key).expect("aes key"));
    let mut buf = Zeroizing::new(ct.to_vec());
    let n = k.open_in_place(Nonce::assume_unique_for_key(*nonce), Aad::from(aad), &mut buf).map_err(|_| anyhow!("decryption failed"))?.len();
    buf.truncate(n);
    Ok(buf)
}

/// Seal under a long-lived key. A random 32-byte salt derives a one-time AES key, so
/// GCM's nonce limits never come into play however many objects one epoch key seals.
/// Output: salt(32) ‖ nonce(12) ‖ ciphertext+tag.
pub fn aead_seal(key: &Key32, aad: &[u8], pt: &[u8]) -> Vec<u8> {
    let salt: [u8; 32] = random_bytes();
    let nonce: [u8; 12] = random_bytes();
    let k = Zeroizing::new(hkdf384(&salt, key, &[b"tint/aead/v1"]));
    let mut out = Vec::with_capacity(44 + pt.len() + 16);
    out.extend_from_slice(&salt);
    out.extend_from_slice(&nonce);
    out.extend(gcm_seal(&k, &nonce, aad, pt));
    out
}

pub fn aead_open(key: &Key32, aad: &[u8], sealed: &[u8]) -> Result<Zeroizing<Vec<u8>>> {
    if sealed.len() < 44 + 16 {
        bail!("ciphertext too short");
    }
    let (salt, rest) = sealed.split_at(32);
    let (nonce, ct) = rest.split_at(12);
    let k = Zeroizing::new(hkdf384(salt, key, &[b"tint/aead/v1"]));
    gcm_open(&k, nonce.try_into().unwrap(), aad, ct)
}

// ---------- encodings & verification codes ----------

pub fn encode_b32(prefix: &str, bytes: &[u8]) -> String {
    format!("{prefix}{}", data_encoding::BASE32_NOPAD.encode(bytes).to_lowercase())
}

pub fn decode_b32(prefix: &str, s: &str) -> Result<Vec<u8>> {
    let body = s.trim().strip_prefix(prefix).with_context(|| format!("expected a string starting with `{prefix}`"))?;
    data_encoding::BASE32_NOPAD.decode(body.to_uppercase().as_bytes()).context("invalid base32")
}

/// Short authentication string for a pairing ceremony. Both sides get the same code only
/// if each holds the other's *genuine* card. The joiner commits to its card and nonce
/// before seeing the inviter's (see `sync::join`), so a machine-in-the-middle can't grind
/// keys offline to collide codes: it gets one blind 1-in-10^8 guess per ceremony.
pub fn pairing_code(a: &Card, na: &[u8; 32], b: &Card, nb: &[u8; 32]) -> String {
    let ((x, nx), (y, ny)) = if a.id <= b.id { ((a, na), (b, nb)) } else { ((b, nb), (a, na)) };
    let h = sha384(&[b"tint/pair/v1", &x.signed_bytes(), nx, &y.signed_bytes(), ny]);
    let n = u64::from_be_bytes(h.0[..8].try_into().unwrap()) % 100_000_000;
    format!("{:04}-{:04}", n / 10_000, n % 10_000)
}

/// Commitment the joiner sends first: H(card ‖ nonce).
pub fn pairing_commit(card: &Card, nonce: &[u8; 32]) -> Id {
    sha384(&[b"tint/pair-commit/v1", &card.signed_bytes(), nonce])
}

/// A safety number for a card handed over out of band (no live ceremony to bind):
/// 60 digits from SHA-384 of the card, compared in full, like Signal's safety numbers.
pub fn fingerprint(card: &Card) -> String {
    let h = sha384(&[b"tint/fingerprint/v1", &card.signed_bytes()]);
    h.0.chunks(4)
        .take(12)
        .map(|c| format!("{:05}", u32::from_be_bytes(c.try_into().unwrap()) % 100_000))
        .collect::<Vec<_>>()
        .join(" ")
}
