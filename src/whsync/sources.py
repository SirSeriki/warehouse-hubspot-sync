"""Where rows come from. Both sources return dicts, oldest change first."""

import sqlite3
from datetime import UTC, datetime

from .config import SyncObject


def as_time(value) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class SQLiteSource:
    """Stands in for a warehouse in the demo and the tests."""

    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row

    def changed_since(self, obj: SyncObject, since: datetime | None) -> list[dict]:
        sql = f"SELECT {', '.join(obj.columns)} FROM {obj.table}"
        args = ()
        if since:
            sql += f" WHERE {obj.updated_column} >= ?"
            args = (since.isoformat(),)
        rows = self.db.execute(f"{sql} ORDER BY {obj.updated_column}", args)
        return [dict(r) for r in rows]


class BigQuerySource:
    def __init__(self, dataset: str):
        from google.cloud import bigquery  # optional: pip install ".[bigquery]"

        self.bq, self.client, self.dataset = bigquery, bigquery.Client(), dataset

    def changed_since(self, obj: SyncObject, since: datetime | None) -> list[dict]:
        columns = ", ".join(f"`{c}`" for c in obj.columns)
        sql = f"SELECT {columns} FROM `{self.dataset}.{obj.table}`"
        params = []
        if since:
            sql += f" WHERE `{obj.updated_column}` >= @since"
            params = [self.bq.ScalarQueryParameter("since", "TIMESTAMP", since)]
        sql += f" ORDER BY `{obj.updated_column}`"
        job = self.client.query(sql, job_config=self.bq.QueryJobConfig(query_parameters=params))
        return [dict(row.items()) for row in job.result()]
