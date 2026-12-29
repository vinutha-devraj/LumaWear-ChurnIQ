"""
backend/security.py

Authentication and Authorization for ChurnIQ Model Registry & Administration.
Enforces fail-closed, role-based access control for administrative endpoints
(e.g., POST /model/switch) without hardcoded credentials or insecure defaults.

Features:
- HS256 JWT validation using Python standard library (no extra dependencies).
- Constant-time HMAC comparison (mitigates timing attacks).
- Admin role enforcement (role == "admin").
- Fail-closed behavior: switching is disabled if auth secrets are missing or default.
- Support for API Key / Admin Bearer token via MODEL_REGISTRY_ADMIN_KEY.
"""

import os
import hmac
import json
import time
import base64
import hashlib
from typing import Optional, Dict, Any
from fastapi import Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

security_scheme = HTTPBearer(auto_error=False)

# Known insecure default secrets that MUST be rejected in secure operations
KNOWN_INSECURE_SECRETS = {
    "change-this-development-secret",
    "change-this-refresh-secret",
    "your_jwt_access_secret_min_32_chars",
    "your_jwt_refresh_secret_min_32_chars",
    "secret",
    "admin",
    "password",
    "123456",
}


def _b64url_decode(s: str) -> bytes:
    """Decode base64url string with padding."""
    rem = len(s) % 4
    if rem > 0:
        s += "=" * (4 - rem)
    return base64.urlsafe_b64decode(s.encode("ascii"))


def _b64url_encode(b: bytes) -> str:
    """Encode bytes to base64url string without padding."""
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def decode_and_verify_hs256_jwt(token: str, secret: str) -> Dict[str, Any]:
    """
    Verify and decode an HS256 JWT token using Python standard library.
    Raises ValueError on invalid token, signature mismatch, or expiration.
    """
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise ValueError("Malformed token: expected header.payload.signature")

    header_b64, payload_b64, signature_b64 = parts

    try:
        header_bytes = _b64url_decode(header_b64)
        header = json.loads(header_bytes.decode("utf-8"))
    except Exception:
        raise ValueError("Invalid token header")

    if header.get("alg") != "HS256":
        raise ValueError(f"Unsupported JWT algorithm: {header.get('alg')}")

    # Compute expected signature
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig_bytes = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    expected_sig_b64 = _b64url_encode(expected_sig_bytes)

    if not hmac.compare_digest(signature_b64, expected_sig_b64):
        raise ValueError("Signature verification failed")

    try:
        payload_bytes = _b64url_decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        raise ValueError("Invalid token payload")

    # Verify expiration
    exp = payload.get("exp")
    if exp is not None:
        try:
            if float(exp) < time.time():
                raise ValueError("Token has expired")
        except (ValueError, TypeError):
            raise ValueError("Invalid expiration claim in token")

    return payload


def get_configured_admin_secret() -> Optional[str]:
    """
    Retrieve configured admin secret from environment variables.
    Checks MODEL_REGISTRY_ADMIN_KEY, CHURN_ADMIN_TOKEN, JWT_ACCESS_SECRET, and JWT_SECRET.
    Rejects empty strings and known insecure development defaults.
    """
    for var_name in ["MODEL_REGISTRY_ADMIN_KEY", "CHURN_ADMIN_TOKEN", "JWT_ACCESS_SECRET", "JWT_SECRET"]:
        val = os.environ.get(var_name, "").strip()
        if val:
            if val.lower() in KNOWN_INSECURE_SECRETS:
                continue
            return val
    return None


def verify_admin_token(token: str) -> Dict[str, Any]:
    """
    Verify a provided token against the configured admin secret.
    Accepts:
    1. Valid HS256 JWT with role == "admin"
    2. Exact match against MODEL_REGISTRY_ADMIN_KEY / CHURN_ADMIN_TOKEN
    """
    secret = get_configured_admin_secret()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Model switching is disabled: admin authentication is not configured.",
        )

    # 1. Check exact API key match (constant time)
    if hmac.compare_digest(token.strip(), secret):
        return {"sub": "admin_api_key", "role": "admin", "auth_method": "api_key"}

    # 2. Check JWT verification
    try:
        payload = decode_and_verify_hs256_jwt(token, secret)
        role = payload.get("role")
        if role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden: administrator role required for model registry changes.",
            )
        return payload
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Forbidden: invalid administrative credentials ({e}).",
        )


async def require_admin_access(request: Request) -> Dict[str, Any]:
    """
    FastAPI dependency enforcing admin authentication.
    Fails closed if authentication is missing, invalid, or unconfigured.
    """
    # 1. Check fail-closed condition first
    secret = get_configured_admin_secret()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Model switching is disabled: admin authentication is not configured in environment.",
        )

    # 2. Extract credential from Authorization header or X-Admin-Key
    auth_header = request.headers.get("Authorization", "").strip()
    x_admin_key = request.headers.get("X-Admin-Key", "").strip()

    token: Optional[str] = None
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    elif auth_header:
        token = auth_header
    elif x_admin_key:
        token = x_admin_key

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: missing Authorization Bearer token or X-Admin-Key header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return verify_admin_token(token)
