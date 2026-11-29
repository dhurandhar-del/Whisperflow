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


# ---------------------------------------------------------------------
# Phone + one-time code (emulator only). The design signs patients in with
# a mobile number. There is no SMS vendor yet, so the emulator returns the
# code in its response; a managed provider replaces all of this in
# production. Demo numbers map to the seeded fictional accounts.
# ---------------------------------------------------------------------

DEMO_PHONES = {
    "919876543210": ("kamala.demo@example.com", "Kamala Devi"),
    "919876543211": ("sunita.demo@example.com", "Sunita Sharma"),
    "919876543212": ("ravi.demo@example.com", "Ravi Kumar"),
    "919876543213": ("priya.demo@example.com", "Priya Kumar"),
    "919876543214": ("ramesh.demo@example.com", "Ramesh Gupta"),
    "919876543215": ("fatima.demo@example.com", "Fatima Sheikh"),
    "919876543216": ("venkat.demo@example.com", "Venkat Rao"),
    "919876543220": ("meera.rao@clinic.example.com", "Dr. Meera Rao"),
    "919876543221": ("kavita.menon@clinic.example.com", "Dr. Kavita Menon"),
    "919876543222": ("farhan.qureshi@clinic.example.com", "Dr. Farhan Qureshi"),
    "919876543223": ("neha.kapoor@clinic.example.com", "Dr. Neha Kapoor"),
}
OTP_TTL = 300
OTP_MAX_TRIES = 5


def phone_digits(raw: str) -> str:
    import re

    d = re.sub(r"\D", "", raw or "")
    if len(d) == 10 and d[0] in "6789":
        d = "91" + d
    if not re.fullmatch(r"91[6-9]\d{9}", d):
        raise APIError(422, "invalid_phone")
    return d


class PhoneStart(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class PhoneVerify(PhoneStart):
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


def _enabled() -> None:
    if settings().env == "production" or not settings().idp_emulator:
        raise APIError(404, "not_found")


@router.post("/phone/start")
def phone_start(body: PhoneStart):
    import secrets

    from ..ratelimit import client, limit

    _enabled()
    digits = phone_digits(body.phone)
    try:
        limit(f"phone:{digits}", "otp", 5, 600)
    except APIError as e:
        if e.status == 429:
            raise APIError(429, "otp_rate_limited", retryable=True, detail=e.detail) from e
        raise
    code = f"{secrets.randbelow(1_000_000):06d}"
    client().hset(f"otp:{digits}", mapping={"code": code, "tries": 0})
    client().expire(f"otp:{digits}", OTP_TTL)
    # Emulator only: there is no SMS, so the code comes back to the screen.
    return {"sent": True, "demo_code": code, "expires_in": OTP_TTL}


@router.post("/phone/verify")
def phone_verify(body: PhoneVerify):
    import hmac

    from ..ratelimit import client

    _enabled()
    digits = phone_digits(body.phone)
    key = f"otp:{digits}"
    stored = client().hgetall(key)
    if not stored:
        raise APIError(410, "otp_expired")
    code = (stored.get(b"code") or stored.get("code") or b"")
    code = code.decode() if isinstance(code, bytes) else code
    if not hmac.compare_digest(code, body.code):
        tries = client().hincrby(key, "tries", 1)
        if tries >= OTP_MAX_TRIES:
            client().delete(key)
            raise APIError(410, "otp_expired")
        raise APIError(401, "otp_invalid", detail={"tries_left": OTP_MAX_TRIES - tries})
    client().delete(key)
    email, name = DEMO_PHONES.get(digits, (f"phone-{digits}@example.com", ""))
    return {"id_token": issue(subject_for(email), email, name), "token_type": "id_token"}
