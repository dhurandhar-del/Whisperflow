"""Local identity emulator: an OIDC-style issuer for fictional test users.

Only mounted when MM_IDP_EMULATOR=true and never in production. It signs
RS256 ID tokens and publishes a JWKS, so the API verifies tokens exactly as
it would for a managed provider.
"""

from __future__ import annotations

import time
import uuid
from functools import lru_cache

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter
from jwt.algorithms import RSAAlgorithm
from pydantic import BaseModel, EmailStr, Field

from ..config import settings
from ..errors import APIError

router = APIRouter(prefix="/dev-idp", tags=["dev identity emulator"])
KID = "mm-dev-1"


@lru_cache
def _key():
    """One signing key shared by every worker process: created once,
    atomically, at MM_IDP_EMULATOR_KEY_FILE (development only)."""
    import os
    import tempfile

    from cryptography.hazmat.primitives import serialization

    path = settings().idp_emulator_key_file
    if not os.path.exists(path):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".")
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        os.chmod(tmp, 0o600)
        try:
            os.link(tmp, path)  # fails if another process won the race
        except FileExistsError:
            pass
        finally:
            os.unlink(tmp)
    with open(path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def jwks() -> dict:
    pub = RSAAlgorithm.to_jwk(_key().public_key(), as_dict=True)
    pub.update({"kid": KID, "use": "sig", "alg": "RS256"})
    return {"keys": [pub]}


def issue(subject: str, email: str, name: str, ttl: int = 300, audience: str | None = None) -> str:
    s = settings()
    now = int(time.time())
    claims = {
        "iss": s.idp_issuer,
        "aud": audience or s.idp_audience,
        "sub": subject,
        "email": email.lower(),
        "email_verified": True,
        "name": name,
        "iat": now,
        "exp": now + ttl,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, _key(), algorithm="RS256", headers={"kid": KID})


def subject_for(email: str) -> str:
    """Stable subject per email, so the same test user (including the
    seeded simulated clinicians) signs back in to the same account."""
    return "emu-" + str(uuid.uuid5(uuid.NAMESPACE_URL, email.lower()))


class TokenRequest(BaseModel):
    email: EmailStr
    name: str = Field(default="", max_length=80)


@router.get("/.well-known/jwks.json")
def get_jwks():
    return jwks()


@router.post("/token")
def token(body: TokenRequest):
    if settings().env == "production" or not settings().idp_emulator:
        raise APIError(404, "not_found")
    subject = subject_for(body.email)
    return {"id_token": issue(subject, body.email, body.name), "token_type": "id_token"}
