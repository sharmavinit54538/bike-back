"""
Security utilities: JWT tokens, password hashing, OTP handling.
"""
import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import argon2
from argon2 import PasswordHasher
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from jose import jwt, JWTError

from app.core.config import settings


# -----------------------------------------------------------------------------
# Argon2 Password Hasher
# -----------------------------------------------------------------------------
# Using Argon2id with secure defaults
# Memory: 64MB, Iterations: 3, Parallelism: 4
_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MB
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=argon2.Type.ID,
)


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its Argon2id hash."""
    try:
        return _password_hasher.verify(hashed_password, plain_password)
    except (argon2.exceptions.VerificationError, argon2.exceptions.InvalidHashError):
        return False


# -----------------------------------------------------------------------------
# JWT Token Management
# -----------------------------------------------------------------------------
class JWTManager:
    """Manage JWT access and refresh tokens with RS256."""

    def __init__(self):
        self._private_key: Optional[rsa.RSAPrivateKey] = None
        self._public_key: Optional[rsa.RSAPublicKey] = None
        self._load_keys()

    def _load_keys(self) -> None:
        """Load RSA keys from files or generate new ones."""
        private_path = settings.jwt_private_key_path
        public_path = settings.jwt_public_key_path

        if private_path.exists() and public_path.exists():
            self._load_from_files(private_path, public_path)
        else:
            self._generate_keys(private_path, public_path)

    def _load_from_files(self, private_path: Path, public_path: Path) -> None:
        """Load existing keys from PEM files."""
        with open(private_path, "rb") as f:
            self._private_key = serialization.load_pem_private_key(
                f.read(), password=None
            )
        with open(public_path, "rb") as f:
            self._public_key = serialization.load_pem_public_key(f.read())

    def _generate_keys(self, private_path: Path, public_path: Path) -> None:
        """Generate new RSA key pair and save to files."""
        private_path.parent.mkdir(parents=True, exist_ok=True)

        self._private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        self._public_key = self._private_key.public_key()

        # Save private key
        with open(private_path, "wb") as f:
            f.write(
                self._private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )

        # Save public key
        with open(public_path, "wb") as f:
            f.write(
                self._public_key.public_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PublicFormat.SubjectPublicKeyInfo,
                )
            )

    def create_access_token(
        self,
        subject: str,
        role: str,
        additional_claims: Optional[Dict[str, Any]] = None,
        expires_delta: Optional[timedelta] = None,
    ) -> str:
        """Create a short-lived access token."""
        if expires_delta is None:
            expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

        now = datetime.now(timezone.utc)
        expire = now + expires_delta

        claims = {
            "sub": subject,
            "role": role,
            "type": "access",
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
            "jti": secrets.token_urlsafe(16),
        }
        if additional_claims:
            claims.update(additional_claims)

        return jwt.encode(claims, self._private_key, algorithm=settings.JWT_ALGORITHM)

    def create_refresh_token(
        self,
        subject: str,
        role: str,
        session_id: str,
        expires_delta: Optional[timedelta] = None,
    ) -> str:
        """Create a long-lived refresh token."""
        if expires_delta is None:
            expires_delta = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

        now = datetime.now(timezone.utc)
        expire = now + expires_delta

        claims = {
            "sub": subject,
            "role": role,
            "type": "refresh",
            "sid": session_id,
            "iat": int(now.timestamp()),
            "exp": int(expire.timestamp()),
            "jti": secrets.token_urlsafe(16),
        }

        return jwt.encode(claims, self._private_key, algorithm=settings.JWT_ALGORITHM)

    def decode_token(self, token: str) -> Dict[str, Any]:
        """Decode and validate a JWT token."""
        try:
            payload = jwt.decode(
                token,
                self._public_key,
                algorithms=[settings.JWT_ALGORITHM],
                options={"verify_aud": False},
            )
            return payload
        except JWTError as e:
            raise ValueError(f"Invalid token: {str(e)}")

    def verify_token_type(self, payload: Dict[str, Any], expected_type: str) -> bool:
        """Verify token type matches expected."""
        return payload.get("type") == expected_type


# Global JWT manager instance
jwt_manager = JWTManager()


# -----------------------------------------------------------------------------
# OTP Generation & Verification
# -----------------------------------------------------------------------------
class OTPManager:
    """Manage OTP generation, hashing, and verification."""

    def __init__(self):
        self.secret_key = settings.OTP_SECRET_KEY.encode()

    def generate_otp(self) -> str:
        """Generate a cryptographically secure 6-digit OTP."""
        # Use secrets module for cryptographic randomness
        otp = secrets.randbelow(10**settings.OTP_LENGTH)
        return f"{otp:0{settings.OTP_LENGTH}d}"

    def hash_otp(self, otp: str, challenge_id: str) -> str:
        """Create a keyed hash of the OTP using HMAC-SHA256."""
        # Include challenge_id to prevent replay across challenges
        message = f"{challenge_id}:{otp}".encode()
        return hmac.new(self.secret_key, message, hashlib.sha256).hexdigest()

    def verify_otp(self, otp: str, challenge_id: str, otp_hash: str) -> bool:
        """Verify OTP against stored hash using constant-time comparison."""
        expected_hash = self.hash_otp(otp, challenge_id)
        return hmac.compare_digest(expected_hash, otp_hash)


otp_manager = OTPManager()


# -----------------------------------------------------------------------------
# Token Utilities
# -----------------------------------------------------------------------------
def create_token_pair(
    user_id: str,
    role: str,
    session_id: str,
    additional_claims: Optional[Dict[str, Any]] = None,
) -> Tuple[str, str]:
    """Create access and refresh token pair."""
    access_token = jwt_manager.create_access_token(
        subject=user_id,
        role=role,
        additional_claims=additional_claims,
    )
    refresh_token = jwt_manager.create_refresh_token(
        subject=user_id,
        role=role,
        session_id=session_id,
    )
    return access_token, refresh_token


def decode_access_token(token: str) -> Dict[str, Any]:
    """Decode and validate access token."""
    payload = jwt_manager.decode_token(token)
    if not jwt_manager.verify_token_type(payload, "access"):
        raise ValueError("Invalid token type: expected access token")
    return payload


def decode_refresh_token(token: str) -> Dict[str, Any]:
    """Decode and validate refresh token."""
    payload = jwt_manager.decode_token(token)
    if not jwt_manager.verify_token_type(payload, "refresh"):
        raise ValueError("Invalid token type: expected refresh token")
    return payload


def get_token_expiry(payload: Dict[str, Any]) -> datetime:
    """Extract expiry datetime from token payload."""
    exp = payload.get("exp")
    if exp is None:
        raise ValueError("Token missing exp claim")
    return datetime.fromtimestamp(exp, tz=timezone.utc)


# -----------------------------------------------------------------------------
# Secure Random Utilities
# -----------------------------------------------------------------------------
def generate_secure_token(length: int = 32) -> str:
    """Generate a URL-safe secure random token."""
    return secrets.token_urlsafe(length)


def generate_session_id() -> str:
    """Generate a unique session identifier."""
    return f"ses_{secrets.token_urlsafe(16)}"


def generate_idempotency_key() -> str:
    """Generate an idempotency key for order creation."""
    return f"idem_{secrets.token_urlsafe(24)}"


def constant_time_compare(val1: str, val2: str) -> bool:
    """Constant-time string comparison."""
    return hmac.compare_digest(val1, val2)


# -----------------------------------------------------------------------------
# Password Reset Token
# -----------------------------------------------------------------------------
def create_password_reset_token(user_id: str) -> Tuple[str, str]:
    """Create a password reset token and its hash."""
    raw_token = generate_secure_token(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    return raw_token, token_hash


def verify_password_reset_token(raw_token: str, stored_hash: str) -> bool:
    """Verify a password reset token."""
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    return constant_time_compare(token_hash, stored_hash)


# -----------------------------------------------------------------------------
# Refresh Token Hashing (for storage)
# -----------------------------------------------------------------------------
def hash_refresh_token(token: str) -> str:
    """Hash refresh token for storage (SHA-256)."""
    return hashlib.sha256(token.encode()).hexdigest()


# -----------------------------------------------------------------------------
# PII Field Encryption (AES-256-GCM)
# -----------------------------------------------------------------------------
def _derive_pii_key() -> bytes:
    return hashlib.sha256(settings.PII_ENCRYPTION_KEY.encode("utf-8")).digest()


def encrypt_pii(plaintext: Optional[str]) -> Optional[str]:
    """Encrypt sensitive PII field using AES-256-GCM."""
    if not plaintext:
        return plaintext
    aesgcm = AESGCM(_derive_pii_key())
    nonce = secrets.token_bytes(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def decrypt_pii(token: Optional[str]) -> Optional[str]:
    """Decrypt sensitive PII field encrypted with encrypt_pii."""
    if not token:
        return token
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(_derive_pii_key())
    return aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")