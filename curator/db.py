import os
import psycopg2


def connect():
    dsn = os.environ.get("PG_DSN")
    if not dsn:
        raise RuntimeError("PG_DSN unset")
    return psycopg2.connect(dsn)
