import asyncio
import logging
from datetime import datetime, timezone
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.config import settings
from app.db.database import Base, engine, get_db
from app.db.models import Proxy, PublishedPost, PostMedia, ProxyTest
from app.admin.auth import require_admin, create_session_token, create_csrf_token, verify_csrf_token
from app.scheduler import start_scheduler, scheduler, _proxy_identities_from_caption
from app.services.proxy_pipeline import refresh_proxy_pool
from app.services.mtproto_tester import test_mtproto
from app.telegram.publisher import publish_photo

logging.basicConfig(level=settings.log_level)
log = logging.getLogger(__name__)
Base.metadata.create_all(bind=engine)
app = FastAPI(title=settings.app_name)
templates = Jinja2Templates(directory="templates")


@app.on_event("startup")
async def startup():
    if not scheduler.running:
        start_scheduler()


@app.on_event("shutdown")
async def shutdown():
    if scheduler.running:
        scheduler.shutdown(wait=False)


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name}


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    error = "نام کاربری یا رمز عبور اشتباه است." if request.query_params.get("error") else ""
    return templates.TemplateResponse("login.html", {"request": request, "error": error})


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    import secrets

    if not (
        secrets.compare_digest(username, settings.admin_username)
        and secrets.compare_digest(password, settings.admin_password)
    ):
        return RedirectResponse("/login?error=1", status_code=303)

    response = RedirectResponse("/", status_code=303)
    secure_cookie = request.url.scheme == "https"
    response.set_cookie(
        "pb_user",
        settings.admin_username,
        httponly=True,
        samesite="strict",
        secure=secure_cookie,
        max_age=43200,
    )
    response.set_cookie(
        "pb_token",
        create_session_token(settings.admin_username),
        httponly=True,
        samesite="strict",
        secure=secure_cookie,
        max_age=43200,
    )
    return response


@app.post("/logout")
def logout():
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie("pb_user")
    response.delete_cookie("pb_token")
    return response


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db)):
    try:
        await require_admin(request)
    except HTTPException:
        return RedirectResponse("/login", status_code=303)

    stats = {
        "total": db.scalar(select(func.count()).select_from(Proxy)) or 0,
        "reachable": db.scalar(
            select(func.count()).select_from(Proxy).where(Proxy.status == "mtproto_ok")
        ) or 0,
        "posts": db.scalar(select(func.count()).select_from(PublishedPost)) or 0,
    }
    proxies = db.scalars(
        select(Proxy).order_by(Proxy.created_at.desc()).limit(30)
    ).all()
    posts = db.scalars(
        select(PublishedPost).order_by(PublishedPost.created_at.desc()).limit(10)
    ).all()
    media_ids = set()
    if posts:
        media_ids = set(db.scalars(
            select(PostMedia.post_id).where(PostMedia.post_id.in_([post.id for post in posts]))
        ).all())
    checks = {
        "telegram_api": bool(settings.telegram_api_id and settings.telegram_api_hash),
        "telegram_bot": bool(settings.telegram_bot_token and settings.telegram_channel_id),
        "content_ai": bool(settings.openai_api_key),
        "pexels": bool(settings.pexels_api_key),
    }
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "stats": stats,
            "proxies": proxies,
            "posts": posts,
            "media_ids": media_ids,
            "csrf_token": create_csrf_token(settings.admin_username),
            "times": settings.schedule_times,
            "checks": checks,
        },
    )


@app.get("/posts/{post_id}/media")
async def get_post_media(
    post_id: int,
    _: None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    media = db.get(PostMedia, post_id)
    if media is None or not media.image:
        raise HTTPException(status_code=404, detail="Draft image not found")
    filename = (media.filename or "").lower()
    media_type = "image/png" if filename.endswith(".png") else "image/webp" if filename.endswith(".webp") else "image/jpeg"
    return Response(
        content=media.image,
        media_type=media_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@app.post("/posts/{post_id}/approve")
async def approve_post(
    post_id: int,
    csrf_token: str = Form(...),
    _: None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not verify_csrf_token(csrf_token, settings.admin_username):
        raise HTTPException(status_code=403, detail="Invalid or expired CSRF token")

    row = db.scalar(
        select(PublishedPost)
        .where(PublishedPost.id == post_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft posts can be approved")

    media = db.get(PostMedia, post_id)
    if media is None or not media.image or len(media.image) > 8 * 1024 * 1024:
        raise HTTPException(status_code=409, detail="This draft has no valid saved image; generate a new draft")

    identities = _proxy_identities_from_caption(row.content)
    if len(identities) != 3:
        raise HTTPException(status_code=409, detail="Draft must contain exactly three distinct MTProto proxy links")

    proxies = []
    for server, port, secret in identities:
        proxy = db.scalar(
            select(Proxy).where(
                func.lower(Proxy.server) == server,
                Proxy.port == port,
                func.lower(Proxy.secret) == secret,
            )
        )
        if proxy is None or proxy.status != "mtproto_ok" or proxy.score is None or proxy.score < 65:
            raise HTTPException(status_code=409, detail="A proxy in this draft is no longer eligible; generate a new draft")
        proxies.append(proxy)

    checks = await asyncio.gather(
        *(test_mtproto(proxy.server, proxy.port, proxy.secret) for proxy in proxies)
    )
    for proxy, result in zip(proxies, checks):
        db.add(ProxyTest(
            proxy_id=proxy.id,
            success=result.success,
            latency_ms=result.latency_ms,
            error=result.error,
        ))
        if result.success:
            proxy.last_tested_at = datetime.now(timezone.utc)
        else:
            proxy.status = "mtproto_unstable"

    if not all(result.success for result in checks):
        row.error = "Manual approval retest failed; no Telegram message was sent"
        db.commit()
        return RedirectResponse("/?approve=failed", status_code=303)

    row.status = "sending"
    row.error = None
    db.commit()

    send_started = True
    try:
        message_id = await publish_photo(media.image, row.content, filename=media.filename)
        row.telegram_message_id = message_id
        row.status = "published"
        row.error = None
        db.commit()
        return RedirectResponse("/?approve=published", status_code=303)
    except Exception as exc:
        log.exception("Manual draft publication failed for post %s", post_id)
        db.rollback()
        row = db.get(PublishedPost, post_id)
        if row is not None:
            # Once the Telegram request starts, the outcome may be ambiguous. Never retry automatically.
            row.status = "uncertain" if send_started else "draft"
            row.error = str(exc)[:2000]
            db.commit()
        return RedirectResponse("/?approve=uncertain", status_code=303)


@app.post("/probe")
async def probe(_: None = Depends(require_admin)):
    try:
        result = await refresh_proxy_pool()
        log.info("Manual proxy refresh completed: %s", result)
        query = (
            f"probe=ok&added={int(result.get('added', 0))}"
            f"&checked={int(result.get('checked', 0))}"
            f"&passed={int(result.get('mtproto_ok', 0))}"
            f"&source_errors={int(result.get('source_errors', 0))}"
        )
        return RedirectResponse(f"/?{query}", status_code=303)
    except Exception:
        log.exception("Manual proxy refresh failed")
        return RedirectResponse("/?probe=error", status_code=303)
