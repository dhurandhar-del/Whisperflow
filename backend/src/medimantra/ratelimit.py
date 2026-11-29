"""Redis token buckets and the per-account voice concurrency lease.

If Redis is unavailable, costly operations are shed (fail closed) instead
of running without a distributed limit. Redis never decides authorization.
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import contextmanager
from functools import lru_cache

import redis

from .config import settings
from .errors import APIError

log = logging.getLogger("medimantra.ratelimit")

_BUCKET = """
local key, cap, window, now = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3])
local data = redis.call('HMGET', key, 'tokens', 'ts')
local tokens, ts = tonumber(data[1]), tonumber(data[2])
if tokens == nil then tokens, ts = cap, now end
tokens = math.min(cap, tokens + (now - ts) * cap / window)
local allowed = 0
if tokens >= 1 then tokens = tokens - 1; allowed = 1 end
redis.call('HSET', key, 'tokens', tokens, 'ts', now)
redis.call('PEXPIRE', key, math.ceil(window * 1000))
return {allowed, math.ceil((1 - tokens) * window / cap)}
"""

_RELEASE = """
if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end
return 0
"""


@lru_cache
def client() -> redis.Redis:
    return redis.Redis.from_url(settings().redis_url, socket_timeout=0.5, socket_connect_timeout=0.5)


def limit(account_id, operation: str, capacity: int, window_seconds: int) -> None:
    try:
        allowed, retry = client().eval(_BUCKET, 1, f"rl:{operation}:{account_id}", capacity, window_seconds, time.time())
    except redis.RedisError:
        log.warning("rate limiter unavailable; shedding %s", operation)
        raise APIError(503, "temporarily_unavailable", retryable=True, detail={"retry_after": 10})
    if not allowed:
        raise APIError(429, "rate_limited", retryable=True, detail={"retry_after": max(1, int(retry))})


@contextmanager
def voice_lease(account_id):
    """One voice turn at a time per account. TTL outlives the API deadline;
    release only if we still hold the lease (compare-and-delete)."""
    token = str(uuid.uuid4())
    key = f"lease:voice:{account_id}"
    ttl_ms = int((settings().provider_deadline_seconds * 3 + 5) * 1000)
    try:
        got = client().set(key, token, nx=True, px=ttl_ms)
    except redis.RedisError:
        raise APIError(503, "temporarily_unavailable", retryable=True, detail={"retry_after": 10})
    if not got:
        raise APIError(429, "voice_busy", retryable=True, detail={"retry_after": 3})
    try:
        yield
    finally:
        try:
            client().eval(_RELEASE, 1, key, token)
        except redis.RedisError:
            pass  # TTL expires it
