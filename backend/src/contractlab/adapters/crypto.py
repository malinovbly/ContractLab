"""Encryption and redaction are separate from comparison normalization."""

import hashlib
import json
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet

from contractlab.domain.openapi import canonical
from contractlab.settings import settings


@lru_cache
def cipher() -> Fernet:
    return Fernet(settings().secret("master-key").encode())


def encrypt(value: Any) -> bytes:
    return cipher().encrypt(canonical(value).encode())


def decrypt(value: bytes) -> Any:
    return json.loads(cipher().decrypt(value))


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def redacted_shape(value: Any, depth: int = 0, allowed_keys: frozenset[str] = frozenset()) -> Any:
    if depth > 12:
        return "[redacted:depth]"
    if isinstance(value, dict):
        return {
            (str(k) if k in allowed_keys else f"[redacted-key-{i}]"): redacted_shape(
                v, depth + 1, allowed_keys
            )
            for i, (k, v) in enumerate(list(value.items())[:50])
        }
    if isinstance(value, list):
        return [redacted_shape(v, depth + 1, allowed_keys) for v in value[:20]]
    return "[redacted:" + type(value).__name__ + "]"
