"""Authentication, cryptographic key hashing, signed session cookies, and semver utilities.

Uses only Python's standard library (`hashlib`, `hmac`, `secrets`, `base64`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Dict, Optional, Tuple


SEMVER_RE = re.compile(r"^v?(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")


def hash_device_key(raw_key: str) -> str:
    """Computes SHA-256 hex digest of a board's X-Device-Key."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_device_key() -> str:
    """Generates a 128-bit random hex device key (32 chars) suitable for ESP32 NVS."""
    return secrets.token_hex(16)


def make_password_hash(password: str, iterations: int = 200_000) -> str:
    """Creates a PBKDF2-HMAC-SHA256 salted password hash for production .env files."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def _parse_password_hash(configured: str) -> Optional[Tuple[int, bytes, bytes]]:
    """Splits a PBKDF2 setting into (iterations, salt, digest); None if it is damaged."""
    parts = configured.split("$")
    if len(parts) != 4:
        return None
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return None
    if iterations < 10_000 or not salt or len(expected) != hashlib.sha256().digest_size:
        return None
    return iterations, salt, expected


def is_damaged_password_hash(configured: str) -> bool:
    """True for a PBKDF2 setting that no password can match, e.g. one cut at a `$` in .env."""
    return configured.startswith("pbkdf2_sha256") and _parse_password_hash(configured) is None


def verify_password(provided: str, configured: str) -> bool:
    """Constant-time password check supporting PBKDF2 hashes or plain .env values."""
    if not provided or not configured:
        return False
    if configured.startswith("pbkdf2_sha256"):
        parsed = _parse_password_hash(configured)
        if parsed is None:
            return False
        iterations, salt, expected = parsed
        actual = hashlib.pbkdf2_hmac("sha256", provided.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)

    # Compare SHA-256 digests so password length does not leak via timing
    p_digest = hashlib.sha256(provided.encode("utf-8")).digest()
    c_digest = hashlib.sha256(configured.encode("utf-8")).digest()
    return hmac.compare_digest(p_digest, c_digest)


def parse_semver(version: str) -> Optional[Tuple[int, int, int]]:
    """Parses strict MAJOR.MINOR.PATCH version string (optional leading 'v')."""
    if not isinstance(version, str):
        return None
    m = SEMVER_RE.match(version.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_newer_version(current_fw: str, candidate_fw: str) -> bool:
    """Returns True iff candidate_fw is strictly newer than current_fw."""
    cand = parse_semver(candidate_fw)
    if cand is None:
        return False
    curr = parse_semver(current_fw)
    if curr is None:
        # Unknown/dev current firmware should not be blindly overwritten unless explicitly valid
        return False
    return cand > curr


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> Optional[bytes]:
    try:
        pad = "=" * ((4 - len(text) % 4) % 4)
        return base64.urlsafe_b64decode((text + pad).encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return None


class SessionManager:
    """Stateless HMAC-SHA256 signed HttpOnly cookie sessions for dispatcher auth."""

    COOKIE_NAME = "techbit_session"

    def __init__(self, secret: str, ttl_sec: int = 43200, password_setting: str = "") -> None:
        # The password setting is part of the signing key, so a new password ends all sessions
        self._secret = hmac.new(
            (secret or secrets.token_hex(32)).encode("utf-8"),
            password_setting.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        self.ttl_sec = max(300, int(ttl_sec))
        self._lock = threading.Lock()
        self._revoked: Dict[str, int] = {}

    def _prune_revoked(self, now: int) -> None:
        expired = [k for k, exp in self._revoked.items() if exp < now]
        for k in expired:
            self._revoked.pop(k, None)

    def revoke_token(self, token: str) -> None:
        if self.verify_token(token) is None:
            return  # Not a session. The list below is limited, and made-up tokens would push real ones out of it
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = int(time.time())
        with self._lock:
            self._prune_revoked(now)
            if len(self._revoked) >= 4096:
                # Evict oldest expiry
                oldest = min(self._revoked, key=self._revoked.get)  # type: ignore[arg-type]
                self._revoked.pop(oldest, None)
            self._revoked[digest] = now + self.ttl_sec

    def is_revoked(self, token: str) -> bool:
        digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = int(time.time())
        with self._lock:
            exp = self._revoked.get(digest)
            if exp is None:
                return False
            if exp < now:
                self._revoked.pop(digest, None)
                return False
            return True

    def issue_token(self, username: str) -> str:
        payload = {
            "u": username,
            "exp": int(time.time()) + self.ttl_sec,
            "jti": secrets.token_hex(8),
        }
        body = _b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        sig = _b64u_encode(hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest())
        return f"{body}.{sig}"

    def verify_token(self, token: str) -> Optional[str]:
        # Headers are read as latin-1, so a cookie can hold characters that no token of ours has.
        # The signature check below would raise on them.
        if not token or "." not in token or not token.isascii():
            return None
        if self.is_revoked(token):
            return None
        parts = token.split(".", 1)
        if len(parts) != 2:
            return None
        body, sig = parts
        expected = _b64u_encode(
            hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(sig, expected):
            return None
        raw = _b64u_decode(body)
        if raw is None:
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        exp = data.get("exp")
        user = data.get("u")
        if not isinstance(exp, int) or not isinstance(user, str) or not user:
            return None
        if exp < int(time.time()):
            return None
        return user

    def extract_cookie(self, cookie_header: str) -> str:
        """The session token. A valid one goes first: another site of the same domain can set a cookie of this name."""
        found = [
            value.strip()
            for name, _, value in (part.partition("=") for part in cookie_header.split(";"))
            if name.strip() == self.COOKIE_NAME
        ]
        return next(filter(self.verify_token, found), found[0] if found else "")

    def format_set_cookie(self, token: str, *, secure: bool = False) -> str:
        attrs = [
            f"{self.COOKIE_NAME}={token}",
            "Path=/",
            f"Max-Age={self.ttl_sec}",
            "HttpOnly",
            "SameSite=Lax",
        ]
        if secure:
            attrs.append("Secure")
        return "; ".join(attrs)

    def format_clear_cookie(self, *, secure: bool = False) -> str:
        attrs = [
            f"{self.COOKIE_NAME}=",
            "Path=/",
            "Max-Age=0",
            "HttpOnly",
            "SameSite=Lax",
        ]
        if secure:
            attrs.append("Secure")
        return "; ".join(attrs)
