/**
 * Singularity Layer post-quantum client snippet (JavaScript). Copy this one file.
 *
 *   npm i @noble/post-quantum@0.7.1
 *
 * Runs in Node 20+, browsers, Deno, Bun and Cloudflare Workers. Everything below happens on YOUR
 * machine: private keys and plaintext never leave it. Use the paid processors only for the parts you
 * want to hand off (for example verifying signatures from an agent that cannot bundle these libraries).
 *
 * Formats match the processors exactly, so a key or envelope made here works there and back:
 *   ML-KEM-768 private key  = 64-byte seed      ML-DSA-65 private key = 32-byte seed
 *   X-Wing private key      = 32-byte seed      envelope              = sglpq-hybrid-v1
 */
import { ml_kem768 } from '@noble/post-quantum/ml-kem.js';
import { ml_dsa65 } from '@noble/post-quantum/ml-dsa.js';
import { slh_dsa_sha2_128s } from '@noble/post-quantum/slh-dsa.js';
import { ml_kem768_x25519 as xwing } from '@noble/post-quantum/hybrid.js';

const rand = (n) => crypto.getRandomValues(new Uint8Array(n));
const cat = (...p) => { const o = new Uint8Array(p.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of p) { o.set(x, i); i += x.length; } return o; };

// ── ML-KEM-768 (FIPS 203) ────────────────────────────────────────────────
export function kemKeygen() {
    const secretKey = rand(64);
    return { publicKey: ml_kem768.keygen(secretKey).publicKey, secretKey };
}
export const kemEncapsulate = (publicKey) => ml_kem768.encapsulate(publicKey); // { cipherText, sharedSecret }
export const kemDecapsulate = (cipherText, secretKey) => ml_kem768.decapsulate(cipherText, ml_kem768.keygen(secretKey).secretKey);

// ── ML-DSA-65 (FIPS 204) ─────────────────────────────────────────────────
export function dsaKeygen() {
    const secretKey = rand(32);
    return { publicKey: ml_dsa65.keygen(secretKey).publicKey, secretKey };
}
export const dsaSign = (message, secretKey, context) => ml_dsa65.sign(message, ml_dsa65.keygen(secretKey).secretKey, context ? { context } : {});
export const dsaVerify = (signature, message, publicKey, context) => ml_dsa65.verify(signature, message, publicKey, context ? { context } : {});

// ── SLH-DSA-SHA2-128s (FIPS 205) ─────────────────────────────────────────
export const slhKeygen = () => slh_dsa_sha2_128s.keygen();
export const slhSign = (message, secretKey) => slh_dsa_sha2_128s.sign(message, secretKey);
export const slhVerify = (signature, message, publicKey) => slh_dsa_sha2_128s.verify(signature, message, publicKey);

// ── Hybrid encryption: X-Wing (X25519 + ML-KEM-768) + HKDF-SHA256 + AES-256-GCM ──
const HEADER = new Uint8Array([0x53, 0x47, 0x4c, 0x50, 0x51, 0x01, 0x01]); // "SGLPQ" v1 suite 1
const INFO = new TextEncoder().encode('sglpq-hybrid-v1 X-Wing HKDF-SHA256 AES-256-GCM key');
async function aesKey(ss, usage) {
    const ikm = await crypto.subtle.importKey('raw', ss, 'HKDF', false, ['deriveKey']);
    return crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(0), info: INFO },
        ikm, { name: 'AES-GCM', length: 256 }, false, [usage]);
}
export const hybridKeygen = () => xwing.keygen(); // { publicKey (1216 B), secretKey (32 B seed) }
export async function hybridEncrypt(publicKey, plaintext, aad = new Uint8Array(0)) {
    const { cipherText: enc, sharedSecret } = xwing.encapsulate(publicKey);
    const iv = rand(12);
    const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: cat(HEADER, enc, iv, aad) },
        await aesKey(sharedSecret, 'encrypt'), plaintext);
    return cat(HEADER, enc, iv, new Uint8Array(ct));
}
export async function hybridDecrypt(secretKey, envelope, aad = new Uint8Array(0)) {
    if (!HEADER.every((b, i) => envelope[i] === b)) throw new Error('not an sglpq-hybrid-v1 envelope');
    const enc = envelope.subarray(7, 1127), iv = envelope.subarray(1127, 1139), ct = envelope.subarray(1139);
    const key = await aesKey(xwing.decapsulate(enc, secretKey), 'decrypt');
    return new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv, additionalData: cat(HEADER, enc, iv, aad) }, key, ct));
}

// ── Calling a processor (public inputs only, e.g. verify) ───────────────
// Paid per call over x402 (Base or Solana USDC). The first request answers 402 with the price; any
// x402 v2 client (for example @x402/fetch) signs the payment and retries. See the docs for a full example.
export const PROCESSORS = 'https://processors.x402compute.cc/processors';
export const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
