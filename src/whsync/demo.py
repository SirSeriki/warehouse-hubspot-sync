"""Three runs against a made-up warehouse and a pretend HubSpot."""

import sqlite3
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .config import Config
from .engine import sync
from .http import ApiError
from .sources import SQLiteSource
from .state import State

START = datetime(2027, 1, 4, 9, tzinfo=UTC)


class FakeHubSpot:
    def __init__(self):
        self.records, self.calls = {}, 0

    def upsert(self, hubspot_type, key_property, records):
        self.calls += 1
        if any(p.get("annualrevenue") == "not a number" for _, p in records):
            raise ApiError(400, "annualrevenue must be a number")
        for key, props in records:
            self.records[hubspot_type, key] = props


def make_warehouse(path):
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE accounts (account_id, account_name, industry, revenue, is_partner, updated_at)"
    )
    db.execute("CREATE TABLE plans (plan_id, plan_name, started_on, monthly_amount, updated_at)")
    for i in range(1, 1001):
        at = (START + timedelta(seconds=i)).isoformat()
        revenue = "not a number" if i == 437 else str(i * 1000)
        account = (f"A{i}", f"Example Company {i}", "Software", revenue, "false", at)
        db.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)", account)
        plan = (f"P{i}", "Standard", "2026-06-01", str(50 + i % 5), at)
        db.execute("INSERT INTO plans VALUES (?,?,?,?,?)", plan)
    db.commit()
    return db


def run(config: Config):
    with tempfile.TemporaryDirectory() as folder:
        db = make_warehouse(Path(folder) / "warehouse.db")
        source = SQLiteSource(Path(folder) / "warehouse.db")
        state, hubspot = State(":memory:"), FakeHubSpot()
        print("Made-up data: 1,000 accounts and 1,000 plans. One account has a bad value.\n")

        def go(title):
            before = hubspot.calls
            results = sync(source, hubspot, state, config, commit=True)
            print(title)
            for name, r in results.items():
                print(
                    f"  {name:<14} read {r.read:>5}  unchanged {r.unchanged:>5}  "
                    f"sent {r.sent:>5}  rejected {r.rejected:>2}"
                )
            print(f"  HubSpot calls: {hubspot.calls - before}")
            return results

        runs = [go("Run 1: first load"), go("Run 2: nothing changed")]
        later = (START + timedelta(hours=1)).isoformat()
        db.execute(
            "UPDATE accounts SET revenue = '437000', updated_at = ? WHERE account_id = 'A437'",
            (later,),
        )
        db.execute(
            "UPDATE plans SET monthly_amount = '99', updated_at = ? WHERE plan_id = 'P5'", (later,)
        )
        db.commit()
        runs.append(go("Run 3: the bad value is fixed and one plan changes"))
        print(f"\nRecords in HubSpot: {len(hubspot.records)}. Still rejected: ", end="")
        print(sum(len(state.rejected(o.name)) for o in config.objects))
        db.close()
        source.db.close()
        return runs, hubspot
