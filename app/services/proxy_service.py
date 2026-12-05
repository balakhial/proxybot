from __future__ import annotations
import asyncio
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import Proxy, ProxyTest
from app.services.mtproto_tester import test_mtproto

async def save_candidates(db: Session, items: list[dict]) -> int:
    added = 0
    for item in items:
        exists = db.scalar(select(Proxy).where(Proxy.server == item["server"], Proxy.port == item["port"], Proxy.secret == item["secret"]))
        if exists:
            continue
        db.add(Proxy(**item)); added += 1
    db.commit()
    return added

async def test_pending(db: Session, limit: int = 100, concurrency: int = 8, repeats: int = 2) -> dict:
    # FakeTLS (ee-prefixed) is parsed and retained, but the current Telethon
    # transport cannot test it. Exclude it so unsupported rows do not consume
    # the limited test batch on every refresh.
    rows = db.scalars(
        select(Proxy)
        .where(
            Proxy.status.in_(["unverified", "tcp_reachable", "mtproto_failed", "mtproto_unstable", "candidate"]),
            ~Proxy.secret.ilike("ee%"),
        )
        .limit(limit)
    ).all()
    semaphore = asyncio.Semaphore(concurrency)
    async def run(proxy: Proxy):
        results = []
        async with semaphore:
            for _ in range(repeats):
                results.append(await test_mtproto(proxy.server, proxy.port, proxy.secret))
                await asyncio.sleep(0.35)
        return proxy, results
    outcomes = await asyncio.gather(*(run(p) for p in rows))
    good = 0
    for proxy, results in outcomes:
        successes = [r for r in results if r.success and r.latency_ms is not None]
        latencies = [r.latency_ms for r in successes]
        success_rate = len(successes) / max(1, len(results))
        avg_latency = sum(latencies) / len(latencies) if latencies else None
        # Score rewards low latency and repeatability; this is not a bandwidth benchmark.
        score = round((max(0, 100 - min(avg_latency or 1000, 1000) / 10) * 0.65 + success_rate * 100 * 0.35), 2) if latencies else 0
        proxy.status = "mtproto_ok" if success_rate == 1 else ("mtproto_unstable" if successes else "mtproto_failed")
        proxy.score = score
        proxy.last_tested_at = datetime.now(timezone.utc)
        for result in results:
            db.add(ProxyTest(proxy_id=proxy.id, success=result.success, latency_ms=result.latency_ms, error=result.error))
        good += int(proxy.status == "mtproto_ok")
    db.commit()
    return {"checked": len(rows), "mtproto_ok": good}


def select_top_proxies(db: Session, count: int = 3, min_score: float = 65) -> list[Proxy]:
    return db.scalars(select(Proxy).where(Proxy.status == "mtproto_ok", Proxy.score >= min_score).order_by(Proxy.score.desc(), Proxy.last_tested_at.desc()).limit(count)).all()
