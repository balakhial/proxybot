import secrets
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request, HTTPException
from app.config import settings

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="proxybot-admin-session")

def create_session_token(username: str) -> str:
    return _serializer.dumps({"sub": username})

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
