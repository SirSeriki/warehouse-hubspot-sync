"""What has already been sent, kept in SQLite between runs."""

import json
import sqlite3
from datetime import datetime


class State:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS cursors (object TEXT PRIMARY KEY, position TEXT);
            CREATE TABLE IF NOT EXISTS sent (
                object TEXT, key TEXT, fingerprint TEXT, PRIMARY KEY (object, key));
            CREATE TABLE IF NOT EXISTS rejected (
                object TEXT, key TEXT, properties TEXT, reason TEXT, PRIMARY KEY (object, key));
            """
        )

    def cursor(self, name: str) -> datetime | None:
        row = self.db.execute("SELECT position FROM cursors WHERE object = ?", (name,)).fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def fingerprints(self, name: str) -> dict[str, str]:
        rows = self.db.execute("SELECT key, fingerprint FROM sent WHERE object = ?", (name,))
        return dict(rows)

    def rejected(self, name: str) -> dict[str, tuple[dict, str]]:
        rows = self.db.execute(
            "SELECT key, properties, reason FROM rejected WHERE object = ?", (name,)
        )
        return {key: (json.loads(props), reason) for key, props, reason in rows}

    def save_sent(self, name: str, prints: dict[str, str]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO sent VALUES (?, ?, ?)",
                [(name, k, p) for k, p in prints.items()],
            )
            self.db.executemany(
                "DELETE FROM rejected WHERE object = ? AND key = ?", [(name, k) for k in prints]
            )

    def save_rejected(self, name: str, key: str, properties: dict, reason: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO rejected VALUES (?, ?, ?, ?)",
                (name, key, json.dumps(properties), reason),
            )

    def save_cursor(self, name: str, position: datetime) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO cursors VALUES (?, ?)", (name, position.isoformat())
            )
