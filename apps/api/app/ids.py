import secrets
from datetime import datetime, timezone

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


def new_id(prefix: str, length: int = 16) -> str:
    return f"{prefix}_" + "".join(secrets.choice(_ALPHABET) for _ in range(length))


def now() -> str:
    """UTC timestamp, ISO 8601, second precision is not enough to order events."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")
