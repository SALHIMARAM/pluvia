"""Database access (pure-Python driver: pg8000). Parameters are written as :name."""
from contextlib import contextmanager

import pg8000.exceptions
import pg8000.native

CONNECTION_ERRORS = (pg8000.exceptions.InterfaceError, OSError)


class Database:
    def __init__(self, settings):
        self.con = pg8000.native.Connection(
            user=settings.db_user,
            password=settings.db_password,
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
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
        """Everything inside happens completely or not at all."""
        self.con.run("START TRANSACTION")
        try:
            yield self
        except BaseException:
            self.con.run("ROLLBACK")
            raise
        else:
            self.con.run("COMMIT")

    def close(self):
        try:
            self.con.close()
        except Exception:
            pass