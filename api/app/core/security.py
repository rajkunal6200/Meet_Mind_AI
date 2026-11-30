"""
Cryptographic security utilities for MeetMind AI.
- Password hashing using pwdlib with Argon2id.
- JWT Access token creation, signing, and verification.
- Secure refresh token generation and cryptographic hashing.
"""

from datetime import datetime, timedelta, timezone
import base64
import hashlib
import secrets
from typing import Any

from cryptography.fernet import Fernet
import jwt
from jwt.exceptions import PyJWTError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import settings

# Configure Argon2id password hasher via pwdlib
_password_hash = PasswordHash((Argon2Hasher(),))


def _get_fernet() -> Fernet:
    """Generate a deterministic 32-byte url-safe base64-encoded Fernet key from SECRET_KEY."""
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


def encrypt_token(plain_token: str | None) -> str | None:
    """
    Encrypt a third-party OAuth access or refresh token using Fernet authenticated symmetric encryption.
    Plaintext tokens are NEVER stored in the database.
    """
    if not plain_token:
        return None
    fernet = _get_fernet()
    return fernet.encrypt(plain_token.encode("utf-8")).decode("utf-8")


def decrypt_token(encrypted_token: str | None) -> str | None:
    """
    Decrypt an encrypted third-party OAuth access or refresh token.
    Returns the original plaintext token.
    """
    if not encrypted_token:
        return None
    fernet = _get_fernet()
    return fernet.decrypt(encrypted_token.encode("utf-8")).decode("utf-8")


def get_password_hash(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    return _password_hash.verify(plain_password, hashed_password)


def create_access_token(
    subject: str,
    email: str,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Generate a signed JWT access token.
    Subject is typically the user's UUID string.
    """
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    payload: dict[str, Any] = {
        "sub": subject,
        "email": email,
        "type": "access",
        "exp": int(expire.timestamp()),
        "iat": int(now.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """
    Decode and validate a JWT access token.
    Returns the decoded claims dictionary if valid, or None if expired or malformed.
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        if payload.get("type") != "access":
            return None
        return payload
    except PyJWTError:
        return None


def generate_refresh_token() -> str:
    """Generate a high-entropy cryptographically secure random refresh token."""
    return secrets.token_urlsafe(64)


def hash_token(token: str) -> str:
    """
    Compute a SHA-256 cryptographic digest of a token.
    Used so that plaintext refresh tokens are never stored in the database.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
