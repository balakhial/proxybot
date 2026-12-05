import secrets
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request, HTTPException
from app.config import settings

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="proxybot-admin-session")

def create_session_token(username: str) -> str:
    return _serializer.dumps({"sub": username})

def create_csrf_token(username: str) -> str:
    return _serializer.dumps({"sub": username, "csrf": secrets.token_urlsafe(32)})

def verify_csrf_token(token: str, username: str) -> bool:
    try:
        payload = _serializer.loads(token, max_age=60 * 60)
        return payload.get("sub") == username and isinstance(payload.get("csrf"), str)
    except (BadSignature, SignatureExpired, AttributeError):
        return False

async def require_admin(request: Request):
    user = request.cookies.get("pb_user", "")
    token = request.cookies.get("pb_token", "")
    valid = False
    try:
        payload = _serializer.loads(token, max_age=60 * 60 * 12)
        valid = payload.get("sub") == settings.admin_username
    except (BadSignature, SignatureExpired, AttributeError):
        valid = False
    if not (valid and secrets.compare_digest(user, settings.admin_username)):
        raise HTTPException(status_code=401, detail="Login required")
