import asyncio

from app.db.database import SessionLocal
from app.services.collector import collect_public_proxies
from app.services.proxy_service import test_pending

# Startup, interval, and pre-publish jobs can become due together. Serialize
# the whole collect-and-test pipeline so they never compete for the same rows.
_refresh_lock = asyncio.Lock()


async def refresh_proxy_pool() -> dict:
    async with _refresh_lock:
        collected = await collect_public_proxies()
        db = SessionLocal()
        try:
            tested = await test_pending(
                db,
                limit=120,
                concurrency=6,
                repeats=2,
                retest_after_minutes=25,
            )
        finally:
            db.close()
        return {**collected, **tested}
