import base64
import hashlib
import hmac
import secrets
import struct
from typing import Tuple

# Coordinates live in a small, publicly named region, so a short salt or key is brute-forceable.
MIN_SECRET_LEN = 16


def require_secret(value: str, name: str) -> str:
    if len(value or "") < MIN_SECRET_LEN:
        raise ValueError(f"{name} must be at least {MIN_SECRET_LEN} characters.")
    return value


def coord_hash(lat: float, lon: float, salt: str) -> str:
    """Turn a coordinate pair into a one-way salted SHA-256 ID."""
    require_secret(salt, "Coordinate hash salt")
    key = f"{round(lat, 4):.4f},{round(lon, 4):.4f}:{salt}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _derive_keys(secret: str) -> Tuple[bytes, bytes]:
    raw = secret.encode("utf-8")
    enc_key = hashlib.sha256(b"ghost-enc:" + raw).digest()
    mac_key = hashlib.sha256(b"ghost-mac:" + raw).digest()
    return enc_key, mac_key


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(enc_key + nonce + struct.pack(">I", counter)).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def encrypt_coords(lat: float, lon: float, secret: str) -> str:
    """
    Encrypt (lat, lon) with zero extra dependencies using Encrypt-then-MAC (HMAC-SHA256).
    Safe to commit inside a public repo without leaking site locations.
    """
    require_secret(secret, "COORD_SECRET")
    enc_key, mac_key = _derive_keys(secret)
    nonce = secrets.token_bytes(12)
    plaintext = struct.pack(">dd", float(lat), float(lon))
    stream = _keystream(enc_key, nonce, len(plaintext))
    ciphertext = bytes(a ^ b for a, b in zip(plaintext, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()[:16]
    token = base64.urlsafe_b64encode(nonce + ciphertext + tag).decode("ascii")
    return f"v1:{token}"


def decrypt_coords(token: str, secret: str) -> Tuple[float, float]:
    """Decrypt a coordinate token locally during Sunday triage."""
    if not token.startswith("v1:"):
        raise ValueError("Unsupported encrypted coordinate format.")
    enc_key, mac_key = _derive_keys(secret)
    raw = base64.urlsafe_b64decode(token[3:].encode("ascii"))
    if len(raw) != 12 + 16 + 16:
        raise ValueError("Corrupted encrypted coordinate payload.")
    nonce = raw[:12]
    ciphertext = raw[12:28]
    tag = raw[28:44]

    expected_tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Coordinate verification failed — check your COORD_SECRET.")

    stream = _keystream(enc_key, nonce, len(ciphertext))
    plaintext = bytes(a ^ b for a, b in zip(ciphertext, stream))
    lat, lon = struct.unpack(">dd", plaintext)
    return float(lat), float(lon)
