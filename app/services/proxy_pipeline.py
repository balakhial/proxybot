from app.db.database import SessionLocal
from app.services.collector import collect_public_proxies
from app.services.proxy_service import test_pending

async def refresh_proxy_pool() -> dict:
    collected = await collect_public_proxies()
    db = SessionLocal()
    try:
        tested = await test_pending(db, limit=120, concurrency=6, repeats=2)
    finally:
        db.close()
    return {**collected, **tested}
