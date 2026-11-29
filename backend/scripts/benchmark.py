"""Synthetic load check for the delivery-plan gates (docs/revamp/technical.md):
100 concurrent signed-in sessions reading Today, and 10 simultaneous voice
turns. Fictional users only. Point it at a running API:

  uv run python scripts/benchmark.py --base http://localhost:8001 --origin http://bench

With MM_MODEL_PROVIDER=fake the voice numbers measure our own pipeline
(routing, scoping, proposals); provider latency is tracked separately.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
import uuid

import httpx


async def sign_in(base: str, origin: str, i: int) -> httpx.AsyncClient:
    c = httpx.AsyncClient(base_url=base, headers={"Origin": origin}, timeout=30)
    email = f"bench-{uuid.uuid4().hex[:8]}@example.com"
    tok = (await c.post("/dev-idp/token", json={"email": email, "name": f"Bench {i}"})).json()["id_token"]
    (await c.post("/v2/session", json={"id_token": tok})).raise_for_status()
    (await c.post("/v2/me/patient-profile", json={"display_name": f"Bench {i}", "time_zone": "Asia/Kolkata"})).raise_for_status()
    items = [{"medicine_name": "Telma 40", "times": ["08:00", "21:00"]}, {"medicine_name": "Glycomet 500", "times": ["13:00"]}]
    d = (await c.post("/v2/prescriptions/drafts/manual", json={"items": items})).json()["draft"]
    (await c.post(f"/v2/prescriptions/{d['id']}/publish", headers={"Idempotency-Key": uuid.uuid4().hex},
                  json={"draft_revision": d["revision"], "items": items})).raise_for_status()
    return c


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


async def main(base: str, origin: str, sessions: int, rounds: int, voice: int) -> None:
    t0 = time.time()
    clients = await asyncio.gather(*(sign_in(base, origin, i) for i in range(sessions)))
    print(f"signed in and published {sessions} patients in {time.time() - t0:.1f}s")

    lat: list[float] = []
    errors = 0

    async def read(c):
        nonlocal errors
        for _ in range(rounds):
            s = time.perf_counter()
            r = await c.get("/v2/today")
            lat.append((time.perf_counter() - s) * 1000)
            errors += r.status_code != 200

    t0 = time.time()
    await asyncio.gather(*(read(c) for c in clients))
    dur = time.time() - t0
    print(f"Today reads: {len(lat)} requests, {len(lat) / dur:.0f} req/s, p50 {statistics.median(lat):.0f} ms,"
          f" p95 {pct(lat, 0.95):.0f} ms, errors {errors}")

    vlat: list[float] = []
    verr = 0

    async def turn(c):
        nonlocal verr
        s = time.perf_counter()
        r = await c.post("/v2/voice/turns", json={"text": "what do I take now"})
        vlat.append((time.perf_counter() - s) * 1000)
        verr += r.status_code != 200

    await asyncio.gather(*(turn(c) for c in clients[:voice]))
    print(f"Voice turns: {voice} simultaneous, p50 {statistics.median(vlat):.0f} ms, p95 {pct(vlat, 0.95):.0f} ms, errors {verr}")
    await asyncio.gather(*(c.aclose() for c in clients))
    gate_ok = pct(lat, 0.95) < 1000 and errors == 0 and verr == 0
    print("GATE", "PASS" if gate_ok else "FAIL", "(Today p95 < 1 s, no errors)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8001")
    ap.add_argument("--origin", default="http://bench")
    ap.add_argument("--sessions", type=int, default=100)
    ap.add_argument("--rounds", type=int, default=10)
    ap.add_argument("--voice", type=int, default=10)
    a = ap.parse_args()
    asyncio.run(main(a.base, a.origin, a.sessions, a.rounds, a.voice))
