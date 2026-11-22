"""Login tokens (JWT) and the role check reused by EVERY protected endpoint."""
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config

bearer = HTTPBearer(auto_error=False)  # we raise our own 401 below
UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}


def create_token(user: dict) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "email": user["email"],
        "role": user["role"],
        "iat": now,
        "exp": now + timedelta(minutes=config.JWT_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    """401 if there is no valid token. Otherwise return {id, email, role}."""
    if creds is None:
        raise HTTPException(401, "Not authenticated", headers=UNAUTHORIZED)
    try:
        p = jwt.decode(creds.credentials, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
        return {"id": int(p["sub"]), "email": p["email"], "role": p["role"]}
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Invalid or expired token", headers=UNAUTHORIZED)


def require_roles(*roles: str):
    """Usage: user = Depends(require_roles("admin")). 401 without token, 403 with the wrong role."""

    def checker(user: dict = Depends(get_current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Forbidden: insufficient role")
        return user

    return checker