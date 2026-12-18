"""One place for 'now' so every timestamp is naive UTC (SQLite stores naive values)."""
from datetime import datetime, timezone


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)
