import html
import logging
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from app.config import settings
from app.db.database import SessionLocal
from app.db.models import PublishedPost, PostMedia, Proxy, ProxyTest
from app.services.content_service import create_editorial_item
from app.services.post_builder import build_caption
from app.services.image_service import fetch_editorial_image
from app.services.mtproto_tester import test_mtproto
from app.telegram.publisher import publish_photo

log = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone=settings.timezone)
_PROXY_LINK_RE = re.compile(r'href="(tg://proxy\\?[^"]+)"', re.IGNORECASE)
PROXY_FRESHNESS_MINUTES = 40
PROXY_PREFLIGHT_MINUTES = 15


def _proxy_identities_from_caption(caption: str | None) -> set[tuple[str, int, str]]:
    """Extract proxy identities from previously generated Telegram captions."""
    if not caption:
        return set()
    identities = set()
    for match in _PROXY_LINK_RE.findall(caption):
        try:
            query = parse_qs(urlsplit(html.unescape(match)).query)
            server = query.get("server", [""])[0].strip().lower()
            port = int(query.get("port", ["0"])[0])
            secret = query.get("secret", [""])[0].strip().lower()
            if server and 1 <= port <= 65535 and secret:
                identities.add((server, port, secret))
        except (TypeError, ValueError):
            continue
    return identities


def _minutes_before(hour: int, minute: int, offset: int) -> tuple[int, int]:
    """Return a daily wall-clock time offset, including midnight rollover."""
    total = (hour * 60 + minute - offset) % (24 * 60)
    return divmod(total, 60)


async def collect_and_test_job():
    from app.services.proxy_pipeline import refresh_proxy_pool
    try:
        result = await refresh_proxy_pool()
        log.info("Proxy refresh completed: %s", result)
    except Exception:
        log.exception("Proxy refresh job failed")


async def publish_job():
    now = datetime.now(ZoneInfo(settings.timezone))
    slot = now.strftime("%Y%m%d-%H%M")
    db = SessionLocal()
    row = None
    send_started = False
    try:
        existing = db.scalar(select(PublishedPost).where(PublishedPost.slot_key == slot))
        if existing and existing.status in {"published", "sending", "uncertain"}:
            # Never blindly retry an ambiguous Telegram send: Telegram Bot API has no idempotency key.
            if existing.status == "sending":
                existing.status = "uncertain"
                existing.error = "Previous process stopped during send; inspect channel before retrying"
                db.commit()
            return
        row = existing or PublishedPost(slot_key=slot, status="queued")
        if not existing:
            db.add(row)
            db.commit()
            db.refresh(row)

        reuse_cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        recent_posts = db.scalars(
            select(PublishedPost).where(
                PublishedPost.created_at >= reuse_cutoff,
                PublishedPost.status.in_(["draft", "published", "sending", "uncertain"]),
            )
        ).all()
        recently_used = set()
        for post in recent_posts:
            recently_used.update(_proxy_identities_from_caption(post.content))

        def find_fresh_unused():
            cutoff = datetime.now(timezone.utc) - timedelta(
                minutes=PROXY_FRESHNESS_MINUTES
            )
            candidates = db.scalars(
                select(Proxy)
                .where(Proxy.status == "mtproto_ok", Proxy.score >= 65)
                .order_by(Proxy.score.desc(), Proxy.last_tested_at.desc())
            ).all()
            fresh = []
            for candidate in candidates:
                tested_at = candidate.last_tested_at
                if tested_at is None:
                    continue
                if tested_at.tzinfo is None:
                    tested_at = tested_at.replace(tzinfo=timezone.utc)
                if tested_at < cutoff:
                    continue
                identity = (
                    candidate.server.strip().lower(),
                    candidate.port,
                    candidate.secret.strip().lower(),
                )
                if identity not in recently_used:
                    fresh.append(candidate)
            return fresh[:3]

        proxies = find_fresh_unused()
        if len(proxies) < 3:
            # The scheduled preflight normally handles this. This is a safety
            # net for missed jobs, restarts, or an unusually depleted fresh pool.
            from app.services.proxy_pipeline import refresh_proxy_pool

            refresh_result = await refresh_proxy_pool()
            log.info(
                "On-demand pre-publication refresh for slot %s: %s",
                slot,
                refresh_result,
            )
            db.expire_all()
            proxies = find_fresh_unused()

        if len(proxies) != 3:
            row.status = "draft"
            row.error = (
                f"Only {len(proxies)} fresh, recently unused proxies available; "
                "exactly 3 required after pre-publication refresh. No recent proxy was recycled."
            )
            db.commit()
            return

        # Retest immediately before publishing; one failure aborts the whole post.
        import asyncio
        checks = await asyncio.gather(
            *(test_mtproto(p.server, p.port, p.secret) for p in proxies)
        )
        for proxy, result in zip(proxies, checks):
            db.add(
                ProxyTest(
                    proxy_id=proxy.id,
                    success=result.success,
                    latency_ms=result.latency_ms,
                    error=result.error,
                )
            )
            if not result.success:
                proxy.status = "mtproto_unstable"
            else:
                proxy.last_tested_at = datetime.now(timezone.utc)
        db.commit()
        if not all(result.success for result in checks):
            row.status = "draft"
            row.error = "Pre-publication MTProto retest failed; no message sent"
            db.commit()
            return

        item = await create_editorial_item()
        image, photographer, photo_url = await fetch_editorial_image(item["image_query"])
        caption = build_caption(item, proxies, photographer, photo_url)
        row.content = caption
        if settings.stage1_safe_mode or not settings.auto_publish:
            row.status = "draft"
            row.error = "Dry run completed; SAFE_MODE or AUTO_PUBLISH prevented Telegram send"
            # Store the exact image shown in the preview so approval never refetches a different asset.
            db.merge(PostMedia(post_id=row.id, image=image, filename="proxybot.jpg"))
            db.commit()
            return
        row.status = "sending"
        row.error = None
        db.commit()
        send_started = True
        message_id = await publish_photo(image, caption)
        row.telegram_message_id = message_id
        row.status = "published"
        db.commit()
    except Exception as exc:
        log.exception("Publish job failed")
        if row is not None:
            row.status = "uncertain" if send_started else "failed"
            row.error = str(exc)[:2000]
            db.commit()
    finally:
        db.close()


def start_scheduler():
    from app.services.proxy_pipeline import refresh_proxy_pool  # noqa: F401

    scheduler.add_job(
        collect_and_test_job,
        "date",
        run_date=datetime.now(ZoneInfo(settings.timezone)) + timedelta(seconds=5),
        id="proxy-refresh-startup",
        replace_existing=True,
    )
    for item in settings.schedule_times:
        hour, minute = map(int, item.split(":"))
        preflight_hour, preflight_minute = _minutes_before(
            hour, minute, PROXY_PREFLIGHT_MINUTES
        )
        scheduler.add_job(
            collect_and_test_job,
            "cron",
            hour=preflight_hour,
            minute=preflight_minute,
            id=f"proxy-refresh-before-{item}",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=900,
        )
        scheduler.add_job(
            publish_job,
            "cron",
            hour=hour,
            minute=minute,
            id=f"publish-{item}",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )
    scheduler.add_job(
        collect_and_test_job,
        "interval",
        minutes=30,
        id="proxy-refresh",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()
