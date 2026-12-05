from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, case, or_, select
from sqlalchemy.orm import Session

from app.db.models import Proxy, ProxyTest
from app.services.mtproto_tester import test_mtproto


def calculate_proxy_score(latencies: list[float], total_attempts: int) -> float:
    """Score repeatable MTProto reachability without treating several seconds as zero."""
    if not latencies or total_attempts <= 0:
        return 0.0
    success_rate = len(latencies) / total_attempts
    avg_latency = sum(latencies) / len(latencies)
    # A 10-second reference range maps latency linearly to 0..100.
    # This keeps realistic mobile-network MTProto round trips eligible while
    # still rewarding faster and more repeatable endpoints.
    latency_score = max(0.0, 100.0 - min(avg_latency, 10_000.0) / 100.0)
    return round(latency_score * 0.65 + success_rate * 100.0 * 0.35, 2)


async def save_candidates(db: Session, items: list[dict]) -> int:
    added = 0
    for item in items:
        exists = db.scalar(
            select(Proxy).where(
                Proxy.server == item["server"],
                Proxy.port == item["port"],
                Proxy.secret == item["secret"],
            )
        )
        if exists:
            continue
        db.add(Proxy(**item))
        added += 1
    db.commit()
    return added


async def test_pending(
    db: Session,
    limit: int = 100,
    concurrency: int = 8,
    repeats: int = 2,
    retest_after_minutes: int = 25,
) -> dict:
    """Test pending proxies and periodically revalidate previously healthy ones.

    Healthy, publish-eligible proxies are prioritized once their test becomes
    stale. Without this lifecycle rule they could pass once, age out of the
    publishing freshness window, and never be tested again.
    """
    stale_before = datetime.now(timezone.utc) - timedelta(minutes=retest_after_minutes)
    eligible_stale = and_(
        Proxy.status == "mtproto_ok",
        Proxy.score >= 65,
        or_(
            Proxy.last_tested_at.is_(None),
            Proxy.last_tested_at < stale_before,
        ),
    )
    rows = db.scalars(
        select(Proxy)
        .where(
            or_(
                Proxy.status.in_(
                    [
                        "unverified",
                        "tcp_reachable",
                        "mtproto_failed",
                        "mtproto_unstable",
                        "candidate",
                    ]
                ),
                and_(
                    Proxy.status == "mtproto_ok",
                    or_(
                        Proxy.score.is_(None),
                        Proxy.score < 65,
                        Proxy.last_tested_at.is_(None),
                        Proxy.last_tested_at < stale_before,
                    ),
                ),
            ),
            ~Proxy.secret.ilike("ee%"),
        )
        # Revalidate previously eligible endpoints first, then work through
        # the remaining backlog. Old failed rows must not starve live proxies.
        .order_by(
            case((eligible_stale, 0), else_=1),
            Proxy.last_tested_at.asc().nullsfirst(),
            Proxy.id.asc(),
        )
        .limit(limit)
    ).all()
    semaphore = asyncio.Semaphore(concurrency)

    async def run(proxy: Proxy):
        results = []
        async with semaphore:
            for _ in range(repeats):
                results.append(
                    await test_mtproto(proxy.server, proxy.port, proxy.secret)
                )
                if _ + 1 < repeats:
                    await asyncio.sleep(0.35)
        return proxy, results

    outcomes = await asyncio.gather(*(run(p) for p in rows))
    good = 0
    for proxy, results in outcomes:
        successes = [
            result
            for result in results
            if result.success and result.latency_ms is not None
        ]
        latencies = [result.latency_ms for result in successes]
        success_rate = len(successes) / max(1, len(results))
        proxy.score = calculate_proxy_score(latencies, len(results))
        proxy.status = (
            "mtproto_ok"
            if success_rate == 1
            else ("mtproto_unstable" if successes else "mtproto_failed")
        )
        proxy.last_tested_at = datetime.now(timezone.utc)
        for result in results:
            db.add(
                ProxyTest(
                    proxy_id=proxy.id,
                    success=result.success,
                    latency_ms=result.latency_ms,
                    error=result.error,
                )
            )
        good += int(proxy.status == "mtproto_ok")
    db.commit()
    return {"checked": len(rows), "mtproto_ok": good}


def select_top_proxies(
    db: Session, count: int = 3, min_score: float = 65
) -> list[Proxy]:
    return db.scalars(
        select(Proxy)
        .where(Proxy.status == "mtproto_ok", Proxy.score >= min_score)
        .order_by(Proxy.score.desc(), Proxy.last_tested_at.desc())
        .limit(count)
    ).all()
