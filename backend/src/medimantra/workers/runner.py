"""Lease-based outbox worker. Claims with FOR UPDATE SKIP LOCKED, commits
the lease, runs the handler outside the transaction, then records the
outcome only if it still holds the lease.

Run: python -m medimantra.workers.runner"""

from __future__ import annotations

import logging
import random
import signal
import time
import uuid
from datetime import UTC, datetime

from ..db import enqueue, worker_tx
from .jobs import HANDLERS, Hold, Retry

log = logging.getLogger("medimantra.workers")
LEASE_SECONDS = 60
_stop = False


def claim(kinds: list[str] | None = None) -> dict | None:
    token = uuid.uuid4()
    with worker_tx() as cur:
        cur.execute(
            "select id from outbox where status = 'pending' and available_at <= now()"
            " and (lease_until is null or lease_until < now())"
            + (" and kind = any(%s)" if kinds else "")
            + " order by available_at limit 1 for update skip locked",
            (kinds,) if kinds else (),
        )
        row = cur.fetchone()
        if not row:
            return None
        cur.execute(
            "update outbox set lease_until = now() + make_interval(secs => %s), lease_token = %s,"
            " attempts = attempts + 1, updated_at = now() where id = %s returning *",
            (LEASE_SECONDS, token, row["id"]),
        )
        return cur.fetchone()


def finish(job: dict, status: str, error: str | None = None, delay: float = 0) -> None:
    with worker_tx() as cur:
        cur.execute(
            "update outbox set status = %s, last_error = %s, lease_until = null, lease_token = null,"
            " available_at = now() + make_interval(secs => %s), updated_at = now()"
            " where id = %s and lease_token = %s",
            (status, error, delay, job["id"], job["lease_token"]),
        )


def run_one(kinds: list[str] | None = None) -> bool:
    job = claim(kinds)
    if not job:
        return False
    handler = HANDLERS.get(job["kind"])
    try:
        if not handler:
            raise ValueError(f"unknown job kind {job['kind']}")
        handler(job["payload"])
        finish(job, "done")
    except Hold as e:
        finish(job, "held", str(e))
    except Exception as e:  # noqa: BLE001
        retryable = isinstance(e, Retry)
        if job["attempts"] >= job["max_attempts"] or not retryable:
            log.error("job %s %s moved to review: %s", job["kind"], job["id"], type(e).__name__)
            finish(job, "review", f"{type(e).__name__}: {str(e)[:200]}")
            if job["kind"] == "prescription_extract":
                from .jobs import _draft_failed

                _draft_failed(job["payload"]["draft_id"], "extraction_unavailable")
        else:
            delay = min(300, 2 ** job["attempts"]) * (0.5 + random.random())
            finish(job, "pending", f"{type(e).__name__}: {str(e)[:200]}", delay)
    return True


def drain(kinds: list[str] | None = None, limit: int = 100) -> int:
    n = 0
    while n < limit and run_one(kinds):
        n += 1
    return n


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    def stop(*_):
        global _stop
        _stop = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    last_maint = 0.0
    log.info("worker started")
    while not _stop:
        if time.time() - last_maint > 600:
            with worker_tx() as cur:
                enqueue(cur, "maintenance", f"maint:{datetime.now(UTC):%Y%m%d%H%M}", {})
            last_maint = time.time()
        if not run_one():
            time.sleep(1.0)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
