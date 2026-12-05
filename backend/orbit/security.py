"""Security utilities: Fernet API-key encryption, secret redaction, and safe workspace paths."""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from orbit.config import get_settings

_SECRET_PATTERNS = [
    re.compile(r"(sk-[A-Za-z0-9_\-]{16,})"),
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(gsk_[A-Za-z0-9_\-]{16,})"),
    re.compile(r"(sk-or-v1-[A-Za-z0-9]{16,})"),
    re.compile(r"(ghp_[A-Za-z0-9]{20,})"),
    re.compile(r"((?:API_KEY|SECRET|TOKEN|PASSWORD)\s*[=:]\s*)([^\s\"']+)", re.IGNORECASE),
]


def _derive_fernet_key(raw_key: str) -> bytes:
    if raw_key:
        try:
            Fernet(raw_key.encode("utf-8"))
            return raw_key.encode("utf-8")
        except Exception:
            digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
            return base64.urlsafe_b64encode(digest)
    # Deterministic dev-only local key derived from workspace path so dev DB stays readable across restarts
    fallback_seed = f"orbit-dev-key::{Path.cwd().resolve()}".encode("utf-8")
    return base64.urlsafe_b64encode(hashlib.sha256(fallback_seed).digest())


class SecretCipher:
    """Encrypts and decrypts sensitive provider credentials using Fernet symmetric encryption."""

    def __init__(self, key: str | None = None) -> None:
        raw = key if key is not None else get_settings().orbit_encryption_key
        self._fernet = Fernet(_derive_fernet_key(raw))

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            return ""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        if not ciphertext:
            return ""
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt stored secret; check ORBIT_ENCRYPTION_KEY.") from exc


def redact_secrets(text: str) -> str:
    """Remove potential API keys or credential tokens from logs and reports."""
    if not text:
        return text
    redacted = text
    for idx, pattern in enumerate(_SECRET_PATTERNS):
        if idx == len(_SECRET_PATTERNS) - 1:
            redacted = pattern.sub(r"\1[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def safe_resolve_within(base_dir: Path, relative_path: str) -> Path:
    """Resolve a relative path safely inside base_dir, preventing path traversal."""
    base = base_dir.resolve()
    target = (base / relative_path).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"Path traversal blocked: {relative_path!r} escapes {base}")
    return target
