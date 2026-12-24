"""Credential encryption for the account vault.

Uses `cryptography.Fernet` when the package is installed, otherwise falls back to
a stdlib-only authenticated stream cipher (HMAC-SHA256 in counter mode + HMAC
tag). Either way, secrets are never written to disk in clear text.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets

from . import paths

_PREFIX_FERNET = "f1:"
_PREFIX_STD = "s1:"

try:  # optional dependency
    from cryptography.fernet import Fernet  # type: ignore

    _HAVE_FERNET = True
except Exception:  # pragma: no cover
    _HAVE_FERNET = False


def _master() -> bytes:
    """Load (or create) the local master key. Stored outside the vault file."""
    keyfile = paths.SECRET_FILE
    if keyfile.exists():
        raw = keyfile.read_bytes().strip()
    else:
        raw = base64.urlsafe_b64encode(secrets.token_bytes(32))
        keyfile.write_bytes(raw)
        try:
            os.chmod(keyfile, 0o600)
        except Exception:
            pass
    return raw


def _fernet():
    raw = _master()
    return Fernet(raw if len(base64.urlsafe_b64decode(raw)) == 32 else Fernet.generate_key())


# --------------------------------------------------------------------------- #
# stdlib fallback: HMAC-SHA256 CTR keystream + HMAC tag (encrypt-then-MAC)
# --------------------------------------------------------------------------- #
def _derive(nonce: bytes, purpose: bytes) -> bytes:
    return hmac.new(_master(), purpose + nonce, hashlib.sha256).digest()


def _keystream(key: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(key, counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def _std_encrypt(plain: bytes) -> bytes:
    nonce = secrets.token_bytes(16)
    enc_key = _derive(nonce, b"enc")
    mac_key = _derive(nonce, b"mac")
    ct = bytes(a ^ b for a, b in zip(plain, _keystream(enc_key, len(plain))))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    return nonce + tag + ct


def _std_decrypt(blob: bytes) -> bytes:
    if len(blob) < 48:
        raise ValueError("vault payload too short")
    nonce, tag, ct = blob[:16], blob[16:48], blob[48:]
    enc_key = _derive(nonce, b"enc")
    mac_key = _derive(nonce, b"mac")
    expect = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expect):
        raise ValueError("vault integrity check failed (wrong master key or tampered file)")
    return bytes(a ^ b for a, b in zip(ct, _keystream(enc_key, len(ct))))


# --------------------------------------------------------------------------- #
# public API
# --------------------------------------------------------------------------- #
def encrypt_json(obj) -> str:
    plain = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    if _HAVE_FERNET:
        try:
            token = _fernet().encrypt(plain)
            return _PREFIX_FERNET + token.decode()
        except Exception:
            pass
    return _PREFIX_STD + base64.b64encode(_std_encrypt(plain)).decode()


def decrypt_json(text: str, default=None):
    try:
        if text.startswith(_PREFIX_FERNET):
            if not _HAVE_FERNET:
                raise RuntimeError("vault was written with `cryptography` but it is not installed")
            return json.loads(_fernet().decrypt(text[len(_PREFIX_FERNET):].encode()).decode())
        if text.startswith(_PREFIX_STD):
            return json.loads(_std_decrypt(base64.b64decode(text[len(_PREFIX_STD):])).decode())
        return json.loads(text)
    except Exception:
        return default


def backend() -> str:
    return "cryptography.Fernet" if _HAVE_FERNET else "stdlib HMAC-CTR (built-in)"


def mask(value: str) -> str:
    if not value:
        return ""
    s = str(value)
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}...{s[-4:]}"
