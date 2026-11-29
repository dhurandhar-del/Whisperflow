"""ID-token verification, server sessions and the request actor."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from uuid import UUID

import jwt
from fastapi import Request

from ..config import settings
from ..db import actor_tx
from ..errors import APIError
from . import emulator

COOKIE = "mm_sid"
_jwk_client: jwt.PyJWKClient | None = None


def _signing_key(token: str):
    s = settings()
    if not s.idp_jwks_url:
        if not s.idp_emulator or s.env == "production":
            raise APIError(500, "identity_not_configured")
        kid = jwt.get_unverified_header(token).get("kid")
        for k in emulator.jwks()["keys"]:
            if k["kid"] == kid:
                return jwt.PyJWK(k).key
        raise APIError(401, "invalid_token")
    global _jwk_client
    if _jwk_client is None:
        _jwk_client = jwt.PyJWKClient(s.idp_jwks_url, cache_keys=True)
    return _jwk_client.get_signing_key_from_jwt(token).key


def verify_id_token(token: str) -> dict:
    s = settings()
    try:
        claims = jwt.decode(
            token,
            _signing_key(token),
            algorithms=["RS256"],
            audience=s.idp_audience,
            issuer=s.idp_issuer,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=30,
        )
    except jwt.PyJWTError as e:
        raise APIError(401, "invalid_token") from e
    if not claims.get("email") or claims.get("email_verified") is False:
        raise APIError(401, "email_not_verified")
    return claims


def hash_token(raw: str) -> bytes:
    return hashlib.sha256(raw.encode()).digest()


def start_session(claims: dict) -> tuple[str, UUID]:
    raw = secrets.token_urlsafe(32)
    with actor_tx(None) as cur:
        cur.execute(
            "select mm.upsert_account(%s, %s, %s, %s) as id",
            (claims["iss"], claims["sub"], claims["email"], claims.get("name") or ""),
        )
        account_id = cur.fetchone()["id"]
        cur.execute(
            "select mm.create_session(%s, %s, %s)",
            (account_id, hash_token(raw), settings().session_ttl_seconds),
        )
    return raw, account_id


def end_session(raw: str) -> None:
    with actor_tx(None) as cur:
        cur.execute("select mm.revoke_session(%s)", (hash_token(raw),))


@dataclass(frozen=True)
class Actor:
    account_id: UUID
    kind: str
    email: str | None
    display_name: str
    session_id: UUID


def current_actor(request: Request) -> Actor:
    raw = request.cookies.get(COOKIE)
    if not raw or len(raw) > 200:
        raise APIError(401, "unauthenticated")
    with actor_tx(None) as cur:
        cur.execute("select * from mm.session_lookup(%s)", (hash_token(raw),))
        row = cur.fetchone()
    if not row:
        raise APIError(401, "unauthenticated")
    actor = Actor(row["account_id"], row["kind"], row["email"], row["display_name"], row["session_id"])
    request.state.actor = actor
    return actor
