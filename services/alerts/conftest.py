"""Shared test tools. The tests use the real database (docker compose up -d) but only touch
rows they create themselves: a site called 'TEST-Alert site' and users 'test-*@alerts.test'."""
from dataclasses import replace

import pytest

from config import load_settings
from db import Database
from providers import MockProvider

# valid format, but country code 999 does not exist: these can never be a real person's number
PHONES = {"authority": "+99990000001", "subscriber": "+99990000002", "stranger": "+99990000003",
          "everywhere": "+99990000004", "elsewhere": "+99990000005", "withdrawn": "+99990000006"}
BAD_PHONE = "12ab"


@pytest.fixture
def s():
    return replace(load_settings(), sms_provider="mock")


@pytest.fixture
def db():
    d = Database(load_settings())
    yield d
    d.close()


@pytest.fixture
def provider():
    return MockProvider()


def cleanup(db):
    ids = [r["id"] for r in db.query("SELECT id FROM sites WHERE name LIKE 'TEST-%'")]
    if ids:
        db.execute("DELETE FROM alerts WHERE site_id = ANY(:ids)", ids=ids)      # sms_log goes with them
        db.execute("DELETE FROM risk_states WHERE site_id = ANY(:ids)", ids=ids)
        db.execute("DELETE FROM sites WHERE id = ANY(:ids)", ids=ids)
    db.execute("DELETE FROM users WHERE email LIKE 'test-%@alerts.test'")


@pytest.fixture
def world(db):
    """A test site and these people:
    authority   staff: always gets the SMS
    subscriber  opted in, picked this site
    everywhere  opted in, picked no site: gets every site
    elsewhere   opted in, but picked only ANOTHER site: does not get this one
    withdrawn   picked this site but opted out: does not get it
    stranger    never opted in: does not get it
    broken      opted in and picked this site, but the phone number is not valid"""
    try:      # the clean-up runs even when the set-up fails halfway
        cleanup(db)
        site = db.one("INSERT INTO sites (name, lat, lon, mounting_height_cm, h_crit_cm) "
                      "VALUES ('TEST-Alert site', 36.8, 10.2, 300, 150) RETURNING id")["id"]
        other = db.one("INSERT INTO sites (name, lat, lon, mounting_height_cm, h_crit_cm) "
                       "VALUES ('TEST-Other site', 36.9, 10.3, 300, 150) RETURNING id")["id"]

        def user(name, role, phone, opt_in=False):
            return db.one("INSERT INTO users (email, password_hash, role, phone, sms_opt_in) "
                          "VALUES (:e, 'x', :r, :p, :o) RETURNING id",
                          e=f"test-{name}@alerts.test", r=role, p=phone, o=opt_in)["id"]

        users = {
            "authority": user("authority", "authority", PHONES["authority"]),
            "subscriber": user("subscriber", "citizen", PHONES["subscriber"], opt_in=True),
            "everywhere": user("everywhere", "citizen", PHONES["everywhere"], opt_in=True),
            "elsewhere": user("elsewhere", "citizen", PHONES["elsewhere"], opt_in=True),
            "withdrawn": user("withdrawn", "citizen", PHONES["withdrawn"], opt_in=False),
            "stranger": user("stranger", "citizen", PHONES["stranger"]),
            "broken": user("broken", "citizen", BAD_PHONE, opt_in=True),
        }
        for name in ("subscriber", "broken", "withdrawn"):
            db.execute("INSERT INTO subscriptions (user_id, site_id) VALUES (:u, :s)", u=users[name], s=site)
        db.execute("INSERT INTO subscriptions (user_id, site_id) VALUES (:u, :s)", u=users["elsewhere"], s=other)
        yield {"site": site, "users": users}
    finally:
        cleanup(db)


# ---------- small helpers used by the flow tests ----------
def add_state(db, site, level, confidence, age_minutes=0.0):
    db.execute(
        "INSERT INTO risk_states (site_id, time, level, confidence) "
        "VALUES (:s, now() - interval '1 minute' * :age, :l, :c)",
        s=site, age=age_minutes, l=level, c=confidence)


def alerts_of(db, site):
    return db.query("SELECT * FROM alerts WHERE site_id = :s ORDER BY id", s=site)


def age_alert(db, alert_id, minutes):
    db.execute("UPDATE alerts SET created_at = now() - interval '1 minute' * :m WHERE id = :id", m=minutes, id=alert_id)


def acknowledge(db, alert_id):
    """What A1's  POST /alerts/{id}/ack  does."""
    db.execute("UPDATE alerts SET status = 'acknowledged', acknowledged_at = now() WHERE id = :id", id=alert_id)


def queued_phones(db, alert_id):
    return {r["phone"]: r for r in db.query("SELECT * FROM sms_log WHERE alert_id = :a", a=alert_id)}