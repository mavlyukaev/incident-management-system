from contextlib import contextmanager
from datetime import datetime, UTC
import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool


class Refusal(Exception):
    def __init__(self, detail, status=422):
        self.detail, self.status = detail, status
        super().__init__(detail)


def require(ok, detail="Операция недоступна", status=403):
    if not ok:
        raise Refusal(detail, status)


def now():
    return datetime.now(UTC)


class Store:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, *params):
        return self.connection.execute(query, params)

    def one(self, query, *params):
        return self.execute(query, *params).fetchone()

    def all(self, query, *params):
        return self.execute(query, *params).fetchall()

    def value(self, query, *params):
        row = self.one(query, *params)
        return next(iter(row.values())) if row else None

    def insert(self, table, **fields):
        # Only internal table and field names, never form keys.
        names = ",".join(fields)
        placeholders = ",".join(["%s"] * len(fields))
        return self.one(f"insert into {table} ({names}) values ({placeholders}) returning *", *fields.values())

    def code(self, table, code, active=False):
        result = self.value(f"select id from {table} where code=%s" + (" and active" if active else ""), code)
        require(result, "Недоступное значение справочника", 422)
        return result


@contextmanager
def transaction(write=False):
    with pool.connection() as conn:
        s = Store(conn)
        if write:
            s.execute("select pg_advisory_xact_lock(714052)")
        else:
            s.execute("set transaction isolation level repeatable read read only")
        yield s


@contextmanager
def database():
    global pool
    with ConnectionPool("", min_size=1, max_size=12, timeout=6,
                        kwargs=dict(row_factory=dict_row, options="-c timezone=UTC")) as pool:
        with transaction() as s:
            require(s.value("""select current_user='ims_runtime' and
            obj_description('ims'::regnamespace,'pg_namespace')='IMS 009 deferred batch; event completion context'"""),
                    "Требуется схема 009 и роль ims_runtime")
            if os.getenv("IMS_MODE") == "demo":
                require(s.value("select inet_server_addr()='127.0.0.1' and inet_server_port()=55439"))
        yield
