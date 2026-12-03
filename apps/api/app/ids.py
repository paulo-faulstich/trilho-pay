import secrets
from datetime import datetime, timezone

_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"


def new_id(prefix: str, length: int = 16) -> str:
    return f"{prefix}_" + "".join(secrets.choice(_ALPHABET) for _ in range(length))


_frozen: datetime | None = None


def set_clock(moment: datetime | None) -> None:
    """Pin the clock. Only the demo seed uses this, to write a believable history."""
    global _frozen
    _frozen = moment


def now() -> str:
    """UTC timestamp, ISO 8601, to the millisecond so events keep their order."""
    return (_frozen or datetime.now(timezone.utc)).isoformat(timespec="milliseconds")
