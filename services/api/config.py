import os
from pathlib import Path

from dotenv import load_dotenv

# Same .env as docker compose and the ingestion service (repo root)
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("POSTGRES_DB", "pluvia")
DB_USER = os.getenv("POSTGRES_USER", "pluvia")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "change_me")

JWT_SECRET = os.getenv("JWT_SECRET", "")
if len(JWT_SECRET) < 32:
    raise RuntimeError(
        "JWT_SECRET is missing or too short in .env. Generate one with: "
        'python -c "import secrets; print(secrets.token_hex(32))"'
    )
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

# Origins allowed to call the API from a browser (dashboard dev servers)
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
    if o.strip()
]