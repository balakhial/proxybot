import logging
from fastapi import FastAPI, Request, Form, Depends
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
Base.metadata.create_all(bind=engine)
app = FastAPI(title=settings.app_name)
templates = Jinja2Templates(directory="templates")

@app.on_event("startup")
async def startup():
    if not scheduler.running: start_scheduler()

@app.on_event("shutdown")
async def shutdown():
    if scheduler.running: scheduler.shutdown(wait=False)

@app.get("/health")
def health(): return {"status": "ok", "app": settings.app_name}

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": ""})

@app.post("/login")
def login(username: str = Form(...), password: str = Form(...)):
    import secrets
    if not (secrets.compare_digest(username, settings.admin_username) and secrets.compare_digest(password, settings.admin_password)):
        return RedirectResponse("/login?error=1", status_code=303)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("pb_user", settings.admin_username, httponly=True, samesite="strict", secure=settings.environment == "production")
    response.set_cookie("pb_token", create_session_token(settings.admin_username), httponly=True, samesite="strict", secure=settings.environment == "production", max_age=43200)
    return response

@app.post("/logout")
def logout():
    response = RedirectResponse("/login", status_code=303); response.delete_cookie("pb_user"); response.delete_cookie("pb_token"); return response

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, _: None = Depends(require_admin), db: Session = Depends(get_db)):
    stats = {"total": db.scalar(select(func.count()).select_from(Proxy)) or 0,
             "reachable": db.scalar(select(func.count()).select_from(Proxy).where(Proxy.status == "mtproto_ok")) or 0,
             "posts": db.scalar(select(func.count()).select_from(PublishedPost)) or 0}
    proxies = db.scalars(select(Proxy).order_by(Proxy.created_at.desc()).limit(30)).all()
    posts = db.scalars(select(PublishedPost).order_by(PublishedPost.created_at.desc()).limit(10)).all()
    return templates.TemplateResponse("dashboard.html", {"request": request, "stats": stats, "proxies": proxies, "posts": posts, "times": settings.schedule_times})

@app.post("/probe")
async def probe(_: None = Depends(require_admin)):
    await refresh_proxy_pool()
    return RedirectResponse("/", status_code=303)
