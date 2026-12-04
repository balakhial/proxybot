from __future__ import annotations
import logging
from app.services.proxy_sources import DEFAULT_SOURCES, fetch_source, parse_mtproto
from app.services.proxy_service import save_candidates
from app.db.database import SessionLocal

log = logging.getLogger(__name__)

async def collect_public_proxies() -> dict:
    total, errors = 0, 0
    for url in DEFAULT_SOURCES:
        try:
            body = await fetch_source(url)
            candidates = parse_mtproto(body, source=url)
            db = SessionLocal()
            try:
                total += await save_candidates(db, candidates)
            finally:
                db.close()
        except Exception:
            errors += 1
            log.exception("Proxy source collection failed: %s", url)
    return {"added": total, "source_errors": errors}
