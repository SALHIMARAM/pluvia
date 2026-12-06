import os
from pathlib import Path

from dotenv import load_dotenv

import params

# Read the .env file at the root of the repo (same settings as docker compose)
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPIC_VALIDATED = "readings/validated"
TOPIC_RISK = "risk/events"

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("POSTGRES_DB", "pluvia")
DB_USER = os.getenv("POSTGRES_USER", "pluvia")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "change_me")

PARAMS = params.from_env()
