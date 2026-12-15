"""Password hashing, HS256 JWT tokens, and FastAPI auth dependencies."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Optional, Tuple

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from config.database import get_db
from models.user import User

PBKDF2_ITERATIONS = 260_000
PBKDF2_PREFIX = "pbkdf2_sha256"
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days

_ENV_JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
if _ENV_JWT_SECRET:
    _JWT_SECRET = _ENV_JWT_SECRET.encode("utf-8")
else:
    if os.getenv("ENVIRONMENT", "development").lower() == "production":
        print("⚠️ CRITICAL: JWT_SECRET 未設定，暫用隨機金鑰（重啟後登入狀態將失效）。")
    _JWT_SECRET = secrets.token_bytes(32)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return f"{PBKDF2_PREFIX}${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(plain_password: str, stored_password: str) -> Tuple[bool, bool]:
    """Verify password and return (is_valid, needs_rehash).

    Supports both PBKDF2 hashes and legacy plaintext rows for seamless migration.
    """
    if not stored_password:
        return False, False

    if stored_password.startswith(f"{PBKDF2_PREFIX}$"):
        parts = stored_password.split("$")
        if len(parts) != 4:
            return False, False
        _, iter_str, salt, expected_hex = parts
        try:
            iterations = int(iter_str)
        except ValueError:
            return False, False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        )
        is_valid = hmac.compare_digest(dk.hex(), expected_hex)
        return is_valid, False

    # Legacy plaintext fallback: upgrade hash on successful login
    is_valid = hmac.compare_digest(plain_password.encode(), stored_password.encode())
    return is_valid, is_valid


def hash_reset_code(code: str) -> str:
    """Hash a short-lived password reset code with HMAC-SHA256."""
    return hmac.new(_JWT_SECRET, code.encode("utf-8"), hashlib.sha256).hexdigest()


def create_access_token(
    username: str, role: str, ttl_seconds: int = TOKEN_TTL_SECONDS, *, version: int = 0
) -> str:
    """Create a signed HS256 JWT token."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "role": role,
        "ver": version,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    sig = hmac.new(_JWT_SECRET, signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict:
    """Verify and decode an HS256 JWT token."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token format")

    signing_input = f"{parts[0]}.{parts[1]}"
    expected_sig = hmac.new(_JWT_SECRET, signing_input.encode("ascii"), hashlib.sha256).digest()
    actual_sig = _b64url_decode(parts[2])
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise ValueError("Invalid token signature")

    payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Token expired")
    return payload


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """FastAPI dependency: extract and validate Bearer JWT, returning the User."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="請先登入系統（缺少驗證憑證）")

    token = authorization[7:].strip()
    try:
        payload = decode_access_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="登入憑證已過期或無效，請重新登入")

    username = payload.get("sub")
    if not username:
        raise HTTPException(status_code=401, detail="無效的登入憑證")

    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=401, detail="找不到該會員帳號")
    # Require a new login for pre-versioned seller sessions after migration.
    if user.session_version != payload.get("ver", 0) or (user.role == "admin" and "ver" not in payload):
        raise HTTPException(status_code=401, detail="密碼已變更，請重新登入")
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """FastAPI dependency: ensure the authenticated user has admin role."""
    if current_user.role != "admin":
        raise HTTPException(status_code=403, detail="權限不足：僅限管理員操作")
    return current_user
