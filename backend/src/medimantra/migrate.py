"""Apply SQL migrations with the owner credentials and provision the
runtime roles. Idempotent: `python -m medimantra.migrate`."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from psycopg import sql

from .config import settings
from .db import owner_connect

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def _role_password(url: str) -> tuple[str, str]:
    u = urlparse(url)
    return u.username or "", u.password or ""


def provision_roles(conn) -> None:
    s = settings()
    for url in (s.api_database_url, s.worker_database_url, s.retrieval_database_url):
        name, password = _role_password(url)
        if not name.startswith("mm_"):
            raise SystemExit(f"refusing to provision unexpected role {name!r}")
        exists = conn.execute("select 1 from pg_roles where rolname = %s", (name,)).fetchone()
        verb = sql.SQL("alter") if exists else sql.SQL("create")
        conn.execute(
            sql.SQL("{} role {} with login nosuperuser nocreatedb nocreaterole nobypassrls noinherit password {}").format(
                verb, sql.Identifier(name), sql.Literal(password)
            )
        )
        conn.execute(sql.SQL("alter role {} set statement_timeout = '15s'").format(sql.Identifier(name)))
        dbname = conn.execute("select current_database()").fetchone()["current_database"]
        conn.execute(sql.SQL("grant connect on database {} to {}").format(sql.Identifier(dbname), sql.Identifier(name)))


def apply(verbose: bool = True) -> None:
    with owner_connect() as conn:
        provision_roles(conn)
        conn.execute("create table if not exists schema_migrations (name text primary key, applied_at timestamptz not null default now())")
        files = sorted(MIGRATIONS.glob("*.sql"))
        for f in files:
            # Policy and graph files are re-applied every time (idempotent);
            # table files run once.
            done = conn.execute("select 1 from schema_migrations where name = %s", (f.name,)).fetchone()
            rerun = "policies" in f.name or "graph" in f.name
            if done and not rerun:
                continue
            with conn.transaction():
                conn.execute(f.read_text())
                conn.execute("insert into schema_migrations (name) values (%s) on conflict do nothing", (f.name,))
            if verbose:
                print(f"applied {f.name}")
        from .seed import seed_reference_data

        seed_reference_data(conn)
    if verbose:
        print("migrations complete")


if __name__ == "__main__":
    if os.environ.get("MM_ENV") == "production" and "--yes" not in sys.argv:
        raise SystemExit("pass --yes to migrate production")
    apply()
