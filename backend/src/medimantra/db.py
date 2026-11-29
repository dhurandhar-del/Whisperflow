"""Connection pools and actor-scoped transactions.

Each role has its own pool: API requests (RLS), workers, and public
retrieval. `actor_tx` sets the actor with set_config(..., true), which is
transaction-local, then verifies a released connection carries nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

_pools: dict[str, ConnectionPool] = {}


def _check_clean(conn: psycopg.Connection) -> None:
    # Runs when a connection returns to the pool: no identity may survive.
    with conn.cursor() as cur:
        cur.execute("select coalesce(current_setting('mm.actor', true), '') as actor")
        if cur.fetchone()["actor"] != "":
            raise RuntimeError("actor context leaked across a pooled connection")
    conn.rollback()


def _pool(name: str) -> ConnectionPool:
    if name not in _pools:
        s = settings()
        url, size = {
            "api": (s.api_database_url, s.api_pool_max),
            "worker": (s.worker_database_url, 4),
            "retrieval": (s.retrieval_database_url, s.retrieval_pool_max),
        }[name]
        _pools[name] = ConnectionPool(
            url,
            min_size=1,
            max_size=size,
            kwargs={"row_factory": dict_row, "autocommit": False},
            check=ConnectionPool.check_connection,
            reset=_check_clean if name == "api" else None,
            timeout=10,
            open=True,
        )
    return _pools[name]


def close_pools() -> None:
    for p in _pools.values():
        p.close()
    _pools.clear()


@contextmanager
def actor_tx(actor: UUID | str | None) -> Iterator[psycopg.Cursor]:
    """One explicit transaction as `actor` on the RLS-bound API role."""
    with _pool("api").connection() as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "select set_config('mm.actor', %s, true), set_config('statement_timeout', '8s', true)",
                    (str(actor) if actor else "",),
                )
                yield cur


@contextmanager
def worker_tx() -> Iterator[psycopg.Cursor]:
    with _pool("worker").connection() as conn, conn.transaction():
        with conn.cursor() as cur:
            yield cur


@contextmanager
def retrieval_tx() -> Iterator[psycopg.Cursor]:
    with _pool("retrieval").connection() as conn, conn.transaction():
        with conn.cursor() as cur:
            cur.execute("set local search_path = public, ag_catalog")
            cur.execute("set local statement_timeout = '3s'")
            yield cur


def owner_connect() -> psycopg.Connection:
    return psycopg.connect(settings().owner_database_url, row_factory=dict_row, autocommit=True)


def audit(cur: psycopg.Cursor, actor, patient_id, action: str, kind: str, resource_id=None) -> None:
    cur.execute(
        "insert into audit_events (actor_account, patient_id, action, resource_kind, resource_id)"
        " values (%s, %s, %s, %s, %s)",
        (actor, patient_id, action, kind, resource_id),
    )


def enqueue(cur: psycopg.Cursor, kind: str, effect_key: str, payload: dict, patient_id=None, delay_seconds: float = 0) -> None:
    from psycopg.types.json import Jsonb

    cur.execute(
        "select mm.enqueue(%s, %s, %s, %s, %s)",
        (kind, effect_key, patient_id, Jsonb(payload), delay_seconds),
    )
