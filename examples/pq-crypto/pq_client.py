"""
Singularity Layer post-quantum client snippet (Python). Copy this one file.

    pip install "cryptography>=46"

Everything here runs on YOUR machine: private keys and plaintext never leave it. Formats match the
pq-kem, pq-hybrid and pq-ml-dsa processors exactly, so keys and envelopes move freely between this
file, the JavaScript snippet and the processors.

    ML-KEM-768 private key = 64-byte seed     ML-DSA-65 private key = 32-byte seed
    X-Wing private key     = 32-byte seed     envelope              = sglpq-hybrid-v1

SLH-DSA is not in pyca/cryptography. Verify SLH-DSA signatures with the pq-slh-dsa processor (only
public data is sent), or locally with liboqs-python.
"""
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import mldsa, mlkem, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# ── ML-KEM-768 (FIPS 203) ───────────────────────────────────────────────
def kem_keygen():
    seed = os.urandom(64)
    return mlkem.MLKEM768PrivateKey.from_seed_bytes(seed).public_key().public_bytes_raw(), seed

def kem_encapsulate(public_key: bytes):
    shared, ct = mlkem.MLKEM768PublicKey.from_public_bytes(public_key).encapsulate()
    return ct, shared

def kem_decapsulate(ciphertext: bytes, seed: bytes) -> bytes:
    return mlkem.MLKEM768PrivateKey.from_seed_bytes(seed).decapsulate(ciphertext)

# ── ML-DSA-65 (FIPS 204) ────────────────────────────────────────────────
def dsa_keygen():
    seed = os.urandom(32)
    return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed).public_key().public_bytes_raw(), seed

def dsa_sign(message: bytes, seed: bytes, context: bytes | None = None) -> bytes:
    return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed).sign(message, context)

def dsa_verify(signature: bytes, message: bytes, public_key: bytes, context: bytes | None = None) -> bool:
    try:
        mldsa.MLDSA65PublicKey.from_public_bytes(public_key).verify(signature, message, context)
        return True
    except Exception:
        return False

# ── X-Wing (X25519 + ML-KEM-768), IETF CFRG draft-connolly-cfrg-xwing-kem ──
_XWING_LABEL = b"\\.//^\\"

def _shake256(data: bytes, n: int) -> bytes:
    h = hashes.Hash(hashes.SHAKE256(n))
    h.update(data)
    return h.finalize()

def _sha3_256(data: bytes) -> bytes:
    h = hashes.Hash(hashes.SHA3_256())
    h.update(data)
    return h.finalize()

def _xwing_expand(seed: bytes):
    e = _shake256(seed, 96)
    return mlkem.MLKEM768PrivateKey.from_seed_bytes(e[:64]), x25519.X25519PrivateKey.from_private_bytes(e[64:96])

def _raw(pub) -> bytes:
    return pub.public_bytes(Encoding.Raw, PublicFormat.Raw)

def xwing_keygen(seed: bytes | None = None):
    seed = seed or os.urandom(32)
    m, x = _xwing_expand(seed)
    return m.public_key().public_bytes_raw() + _raw(x.public_key()), seed

def xwing_encapsulate(public_key: bytes):
    pk_m, pk_x = public_key[:1184], public_key[1184:]
    ss_m, ct_m = mlkem.MLKEM768PublicKey.from_public_bytes(pk_m).encapsulate()
    ek = x25519.X25519PrivateKey.generate()
    ct_x = _raw(ek.public_key())
    ss_x = ek.exchange(x25519.X25519PublicKey.from_public_bytes(pk_x))
    return ct_m + ct_x, _sha3_256(ss_m + ss_x + ct_x + pk_x + _XWING_LABEL)

def xwing_decapsulate(ciphertext: bytes, seed: bytes) -> bytes:
    m, x = _xwing_expand(seed)
    ct_m, ct_x = ciphertext[:1088], ciphertext[1088:]
    ss_m = m.decapsulate(ct_m)
    ss_x = x.exchange(x25519.X25519PublicKey.from_public_bytes(ct_x))
    return _sha3_256(ss_m + ss_x + ct_x + _raw(x.public_key()) + _XWING_LABEL)

# ── Hybrid encryption envelope sglpq-hybrid-v1 ──────────────────────────
_HEADER = b"SGLPQ\x01\x01"
_INFO = b"sglpq-hybrid-v1 X-Wing HKDF-SHA256 AES-256-GCM key"

def _aes_key(ss: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=_INFO).derive(ss)

def hybrid_encrypt(public_key: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
    enc, ss = xwing_encapsulate(public_key)
    iv = os.urandom(12)
    return _HEADER + enc + iv + AESGCM(_aes_key(ss)).encrypt(iv, plaintext, _HEADER + enc + iv + aad)

def hybrid_decrypt(seed: bytes, envelope: bytes, aad: bytes = b"") -> bytes:
    if envelope[:7] != _HEADER:
        raise ValueError("not an sglpq-hybrid-v1 envelope")
    enc, iv, ct = envelope[7:1127], envelope[1127:1139], envelope[1139:]
    return AESGCM(_aes_key(xwing_decapsulate(enc, seed))).decrypt(iv, ct, _HEADER + enc + iv + aad)

# ── Calling a processor (public inputs only, e.g. verify) ───────────────
# Paid per call over x402 (Base or Solana USDC): the first request answers 402 with the price, and an
# x402 v2 client signs the payment and retries. See the docs for a full example.
PROCESSORS = "https://processors.x402compute.cc/processors"
