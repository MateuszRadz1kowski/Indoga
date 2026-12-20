import hashlib
import hmac
import os
import threading
import time
from typing import Dict, List

from fastapi import HTTPException, Request, Response

SESSION_COOKIE_NAME = "indoga_stats_session"
SESSION_TTL_SECONDS = 60 * 60 * 12  # 12 hours

_RATE_LIMIT_WINDOW = 900  # 15 minutes
_RATE_LIMIT_MAX_ATTEMPTS = 10
_failed_attempts: Dict[str, List[float]] = {}
_rate_lock = threading.Lock()


def _get_admin_password() -> str:
    return os.getenv("ADMIN_PASSWORD", "").strip()


def is_admin_configured() -> bool:
    pw = _get_admin_password()
    return bool(pw) and pw.lower() != "blank"


def _get_signing_key() -> bytes:
    secret = os.getenv("STATS_SESSION_SECRET", "").strip() or _get_admin_password()
    return hashlib.sha256(f"indoga-stats-v1:{secret}".encode("utf-8")).digest()


def _sign_token(expires_at: int) -> str:
    payload = str(expires_at)
    sig = hmac.new(_get_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str | None) -> bool:
    if not token or not is_admin_configured():
        return False
    parts = token.split(".", 1)
    if len(parts) != 2:
        return False
    payload, sig = parts
    try:
        expires_at = int(payload)
    except ValueError:
        return False
    if expires_at < int(time.time()):
        return False
    expected_sig = hmac.new(_get_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected_sig)


def verify_admin_password(candidate: str) -> bool:
    if not is_admin_configured():
        return False
    expected = _get_admin_password()
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_login_rate_limit(request: Request) -> None:
    key = _client_key(request)
    now = time.monotonic()
    with _rate_lock:
        attempts = [t for t in _failed_attempts.get(key, []) if now - t < _RATE_LIMIT_WINDOW]
        _failed_attempts[key] = attempts
        if len(attempts) >= _RATE_LIMIT_MAX_ATTEMPTS:
            raise HTTPException(status_code=429, detail="Too many login attempts. Please try again later.")


def record_failed_login(request: Request) -> None:
    key = _client_key(request)
    now = time.monotonic()
    with _rate_lock:
        attempts = [t for t in _failed_attempts.get(key, []) if now - t < _RATE_LIMIT_WINDOW]
        attempts.append(now)
        _failed_attempts[key] = attempts


def clear_failed_logins(request: Request) -> None:
    key = _client_key(request)
    with _rate_lock:
        _failed_attempts.pop(key, None)


def _is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "")
    return request.url.scheme == "https" or proto.lower() == "https"


def set_session_cookie(request: Request, response: Response) -> None:
    expires_at = int(time.time()) + SESSION_TTL_SECONDS
    token = _sign_token(expires_at)
    https = _is_https(request)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=https,
        samesite="none" if https else "lax",
        path="/",
    )


def clear_session_cookie(request: Request, response: Response) -> None:
    https = _is_https(request)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        httponly=True,
        secure=https,
        samesite="none" if https else "lax",
        path="/",
    )


def require_stats_auth(request: Request) -> None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not verify_session_token(token):
        raise HTTPException(status_code=401, detail="Unauthorized")
