"""All SQL used by the risk engine (pure-Python driver: pg8000)."""
from contextlib import contextmanager

import pg8000.exceptions
import pg8000.native

import config

# Errors that mean "the connection is broken", so it is worth reconnecting
CONNECTION_ERRORS = (pg8000.exceptions.InterfaceError, OSError)


class Database:
    """Small wrapper: parameters are written as :name, rows come back as dicts."""

    def __init__(self):
        self.con = pg8000.native.Connection(
            user=config.DB_USER,
            password=config.DB_PASSWORD,
            host=config.DB_HOST,
            port=config.DB_PORT,
            database=config.DB_NAME,
        )

    def query(self, sql, **params):
        rows = self.con.run(sql, **params)
        names = [c["name"] for c in (self.con.columns or [])]
        return [dict(zip(names, r)) for r in (rows or [])]

    def one(self, sql, **params):
        rows = self.query(sql, **params)
        return rows[0] if rows else None

    def execute(self, sql, **params):
        """Run a statement and return the number of rows it changed."""
        self.con.run(sql, **params)
        return self.con.row_count

    @contextmanager
    def transaction(self):
        """All statements inside the block are saved together, or none of them."""
        self.con.run("START TRANSACTION")
        try:
            yield
        except BaseException:
            try:
                self.con.run("ROLLBACK")
            except Exception:
                pass  # the connection is gone; the original error is the one that matters
            raise
        else:
            self.con.run("COMMIT")

    def close(self):
        self.con.close()


def get_site_config(conn, site_id):
    """Mounting height and thresholds of an active site, or None if unknown."""
    return conn.one(
        """SELECT s.mounting_height_cm, s.h_crit_cm,
                  t.watch_cm, t.warning_cm, t.critical_cm, t.rise_rate_watch, t.hysteresis_cm
           FROM sites s JOIN thresholds t ON t.site_id = s.id
           WHERE s.id = :site_id AND s.active""",
        site_id=site_id,
    )


def get_recent_readings(conn, site_id, since, until):
    """Readings of a site between two instants, oldest first."""
    return conn.query(
        """SELECT time, device_id, water_distance_cm, water_level_cm, temp_c, battery_v,
                  rain_digital, rain_analog, status_flags
           FROM readings
           WHERE site_id = :site_id AND time >= :since AND time <= :until
           ORDER BY time""",
        site_id=site_id, since=since, until=until,
    )


def get_latest_risk(conn, site_id):
    """Level and time of the most recent risk state of a site, or None."""
    return conn.one(
        "SELECT level, time FROM risk_states WHERE site_id = :site_id ORDER BY time DESC LIMIT 1",
        site_id=site_id,
    )


def save_evaluation(conn, reading, ev):
    """Save the new risk state and the data-quality confidence of the reading, together."""
    with conn.transaction():
        conn.execute(
            """INSERT INTO risk_states (site_id, time, level, confidence, rate_of_rise, probability, reason)
               VALUES (:site_id, :time, :level, :confidence, :rate_of_rise, NULL, :reason)""",
            site_id=reading["site_id"], time=reading["time"], level=ev.level,
            confidence=ev.confidence, rate_of_rise=ev.rate_of_rise, reason=ev.reason,
        )
        conn.execute(
            "UPDATE readings SET confidence = :confidence WHERE device_id = :device_id AND time = :time",
            confidence=ev.reading_confidence, device_id=reading["device_id"], time=reading["time"],
        )
