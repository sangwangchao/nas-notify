from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings

MASK_SENTINEL = "********"

_password_hasher = PasswordHasher()
_cached_master_secret: str | None = None


def reset_secret_cache() -> None:
    global _cached_master_secret
    _cached_master_secret = None


def get_master_secret() -> str:
    global _cached_master_secret
    if _cached_master_secret:
        return _cached_master_secret

    settings = get_settings()
    if settings.app_secret_key:
        _cached_master_secret = settings.app_secret_key.strip()
        return _cached_master_secret

    secret_file = settings.resolved_data_dir / ".secret_key"
    if secret_file.exists():
        content = secret_file.read_text(encoding="utf-8").strip()
        if content:
            _cached_master_secret = content
            return _cached_master_secret

    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    _cached_master_secret = generated
    return _cached_master_secret


def _derive_bytes(info: bytes, length: int = 32) -> bytes:
    master = get_master_secret().encode("utf-8")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=length,
        salt=b"nas-notify-kdf-v1",
        info=info,
    )
    return hkdf.derive(master)


def _get_fernet() -> Fernet:
    raw_key = _derive_bytes(b"fernet-config-encryption", 32)
    fernet_key = base64.urlsafe_b64encode(raw_key)
    return Fernet(fernet_key)


def _get_jwt_key() -> str:
    return base64.urlsafe_b64encode(_derive_bytes(b"jwt-auth-signing", 32)).decode("ascii")


def encrypt_str(plaintext: str | None) -> str | None:
    if plaintext is None or plaintext == "":
        return None
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_str(ciphertext: str | None) -> str | None:
    if not ciphertext:
        return None
    try:
        data = _get_fernet().decrypt(ciphertext.encode("ascii"))
        return data.decode("utf-8")
    except InvalidToken:
        return None


def encrypt_json(data: dict[str, Any]) -> str:
    raw = json.dumps(data, ensure_ascii=False)
    token = _get_fernet().encrypt(raw.encode("utf-8"))
    return token.decode("ascii")


def decrypt_json(ciphertext: str | None) -> dict[str, Any]:
    if not ciphertext:
        return {}
    raw = decrypt_str(ciphertext)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(user_id: int, username: str, role: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": now,
        "exp": now + timedelta(hours=settings.jwt_expire_hours),
    }
    return jwt.encode(payload, _get_jwt_key(), algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, _get_jwt_key(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def generate_api_token() -> tuple[str, str, str]:
    """Return (plaintext_token, prefix, sha256_hex)."""
    raw = f"nn_{secrets.token_urlsafe(32)}"
    return raw, raw[:11], hash_token(raw)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_endpoint_key() -> str:
    return secrets.token_hex(16)


def mask_secret_value(value: Any) -> str:
    if value is None or value == "":
        return ""
    s = str(value)
    if len(s) <= 6:
        return MASK_SENTINEL
    return f"{s[:2]}{MASK_SENTINEL}{s[-2:]}"


def is_masked_placeholder(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return MASK_SENTINEL in value
