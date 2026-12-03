"""Create the database and the first secret key.

    uv run python -m app.bootstrap

Prints the secret key once. It is stored hashed and cannot be shown again.
"""

from . import auth, db


def main() -> None:
    conn = db.connect()
    db.init(conn)
    existing = conn.execute("SELECT COUNT(*) AS n FROM api_keys WHERE kind = 'secret'").fetchone()["n"]
    _, raw = auth.create_key(conn, "secret", f"Secret key {existing + 1}")
    print("Secret key (shown once):")
    print(raw)


if __name__ == "__main__":
    main()
