"""Database access (pure-Python driver: pg8000). Parameters are written as :name."""
import pg8000.native

import config


class Database:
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


def get_db():
    """FastAPI dependency: one connection per request, always closed afterwards."""
    conn = Database()
    try:
        yield conn
    finally:
        conn.close()