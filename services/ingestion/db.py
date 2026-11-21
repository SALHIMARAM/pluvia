"""All SQL used by the ingestion service (pure-Python driver: pg8000)."""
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

    def close(self):
        self.con.close()


def get_device_site(conn, device_id):
    """Return {site_id, mounting_height_cm} for a device, or None if unknown."""
    return conn.one(
        """SELECT d.site_id, s.mounting_height_cm
           FROM devices d JOIN sites s ON s.id = d.site_id
           WHERE d.device_id = :device_id""",
        device_id=device_id,
    )


def insert_reading(conn, r) -> bool:
    """Save one reading. Return False if it was a duplicate (same device and time)."""
    n = conn.execute(
        """INSERT INTO readings
             (time, device_id, site_id, water_distance_cm, water_level_cm,
              temp_c, battery_v, rain_digital, rain_analog, status_flags)
           VALUES
             (:time, :device_id, :site_id, :water_distance_cm, :water_level_cm,
              :temp_c, :battery_v, :rain_digital, :rain_analog, :status_flags)
           ON CONFLICT (device_id, time) DO NOTHING""",
        **r,
    )
    return n == 1


def touch_device(conn, device_id):
    """Remember that the device is alive (A3's sensor health endpoint reads this)."""
    conn.execute("UPDATE devices SET last_seen = now() WHERE device_id = :device_id",
                 device_id=device_id)