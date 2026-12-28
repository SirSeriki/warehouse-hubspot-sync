"""Turns warehouse values into the text HubSpot expects."""

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal


def to_hubspot(value) -> str:
    if value is None:
        return ""  # an empty string clears the property, so HubSpot matches the warehouse
    if isinstance(value, bool):  # before int, because True is also an int in Python
        return "true" if value else "false"
    if isinstance(value, datetime):
        aware = value if value.tzinfo else value.replace(tzinfo=UTC)
        return aware.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + (
            f"{aware.microsecond // 1000:03d}Z"
        )
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def fingerprint(properties: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(properties, sort_keys=True).encode()).hexdigest()
