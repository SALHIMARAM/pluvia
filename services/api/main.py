from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import config
from db import Database, get_db
from security import create_token, get_current_user

app = FastAPI(title="Pluvia API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    email: str
    password: str


@app.get("/health")
def health(db: Database = Depends(get_db)):
    db.one("SELECT 1 AS ok")  # fails (500) if the database is unreachable
    return {"status": "ok"}


@app.post("/auth/login")
def login(body: LoginRequest, db: Database = Depends(get_db)):
    # The password is checked inside PostgreSQL (pgcrypto), like the seeded hashes were made.
    user = db.one(
        """SELECT id, email, role, (password_hash = crypt(:pw, password_hash)) AS ok
           FROM users WHERE lower(email) = lower(:email)""",
        pw=body.password,
        email=body.email,
    )
    if user is None or not user["ok"]:
        raise HTTPException(401, "Invalid email or password")  # same message for both cases
    return {"access_token": create_token(user), "token_type": "bearer", "role": user["role"]}


@app.get("/auth/me")
def me(user: dict = Depends(get_current_user)):
    return user


SITES_SQL = """
SELECT site_id, name, lat, lon, h_crit_cm, water_level_cm, reading_time,
       risk_level, risk_confidence, rate_of_rise, probability
FROM latest_site_status
ORDER BY site_id
"""


@app.get("/sites")
def list_sites(db: Database = Depends(get_db)):
    return db.query(SITES_SQL)
from routes_sites import router as sites_router  # noqa: E402
app.include_router(sites_router)

from routes_reports import router as reports_router  # noqa: E402
app.include_router(reports_router)
