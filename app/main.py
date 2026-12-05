import logging
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.config import settings
from app.db.database import Base, engine, get_db
from app.db.models import Proxy, PublishedPost
from app.admin.auth import require_admin, create_session_token
from app.scheduler import start_scheduler, scheduler
from app.services.proxy_pipeline import refresh_proxy_pool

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
    # Local development uses HTTP on 127.0.0.1. Secure cookies are enabled
    # automatically when the browser is actually using HTTPS.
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
            "times": settings.schedule_times,
            "checks": checks,
        },
    )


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
