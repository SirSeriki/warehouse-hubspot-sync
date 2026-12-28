import json
import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from whsync import demo
from whsync.config import Config, SyncObject, load
from whsync.convert import to_hubspot
from whsync.engine import sync
from whsync.http import ApiError
from whsync.hubspot import HubSpot
from whsync.state import State

T0 = datetime(2027, 1, 4, tzinfo=UTC)
OBJ = SyncObject("things", "2-1", "things", "id", "ext_id", "updated_at", {"label": "label"})
CONFIG = Config(30, [OBJ])


class Source:
    def __init__(self, *rows):
        self.rows, self.asked = list(rows), []

    def changed_since(self, obj, since):
        self.asked.append(since)
        kept = [r for r in self.rows if since is None or r["updated_at"] >= since]
        return sorted(kept, key=lambda r: r["updated_at"])


class Target:
    def __init__(self, bad=(), status=400):
        self.bad, self.status, self.got, self.calls = set(bad), status, {}, 0

    def upsert(self, _type, _key, records):
        self.calls += 1
        if self.bad & {k for k, _ in records}:
            raise ApiError(self.status, "no")
        self.got.update(records)


def row(key, label="x", minutes=0):
    return {"id": key, "label": label, "updated_at": T0 + timedelta(minutes=minutes)}


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ""),
        (True, "true"),
        (0, "0"),
        (Decimal("1200.50"), "1200.50"),
        (Decimal("1E+3"), "1000"),
        (date(2027, 1, 4), "2027-01-04"),
        (datetime(2027, 1, 4, 9, 30, 0, 5000), "2027-01-04T09:30:00.005Z"),
    ],
)
def test_values_become_hubspot_text(value, expected):
    assert to_hubspot(value) == expected


def test_unchanged_rows_are_not_sent_again():
    source, target, state = Source(row("1")), Target(), State(":memory:")
    sync(source, target, state, CONFIG, True)
    result = sync(source, target, state, CONFIG, True)["things"]
    assert (result.unchanged, result.sent, target.calls) == (1, 0, 1)
    assert source.asked[1] == T0 - timedelta(minutes=30)


def test_late_row_inside_the_overlap_is_caught():
    source, target, state = Source(row("1", minutes=60)), Target(), State(":memory:")
    sync(source, target, state, CONFIG, True)
    source.rows.append(row("2", minutes=40))
    sync(source, target, state, CONFIG, True)
    assert set(target.got) == {"1", "2"}


@pytest.mark.parametrize("status", [207, 400, 409])
def test_one_bad_record_does_not_stop_the_rest(status):
    source = Source(*[row(str(i)) for i in range(100)])
    target, state = Target(bad={"37"}, status=status), State(":memory:")
    result = sync(source, target, state, CONFIG, True)["things"]
    assert (result.sent, result.rejected) == (99, 1)
    assert set(state.rejected("things")) == {"37"}


def test_rejected_record_is_retried_and_then_cleared():
    source, target, state = Source(row("1")), Target(bad={"1"}), State(":memory:")
    sync(source, target, state, CONFIG, True)
    source.rows, target.bad = [], set()  # fixed on the HubSpot side, row itself unchanged
    assert sync(source, target, state, CONFIG, True)["things"].sent == 1
    assert state.rejected("things") == {}


def test_bad_change_that_is_undone_is_forgotten():
    source, target, state = Source(row("1", "good")), Target(), State(":memory:")
    sync(source, target, state, CONFIG, True)
    source.rows, target.bad = [row("1", "bad", 1)], {"1"}
    sync(source, target, state, CONFIG, True)
    source.rows, target.bad = [row("1", "good", 2)], set()
    sync(source, target, state, CONFIG, True)
    source.rows = []
    assert sync(source, target, state, CONFIG, True)["things"].sent == 0
    assert target.got["1"] == {"label": "good"}


def test_login_failure_stops_the_run_and_keeps_the_place():
    source, state = Source(row("1")), State(":memory:")
    with pytest.raises(ApiError):
        sync(source, Target(bad={"1"}, status=401), state, CONFIG, True)
    assert state.cursor("things") is None and state.rejected("things") == {}


def test_dry_run_changes_nothing():
    target, state = Target(), State(":memory:")
    assert sync(Source(row("1")), target, state, CONFIG, False)["things"].sent == 1
    assert target.calls == 0 and state.cursor("things") is None


def test_newest_row_wins_for_a_repeated_key():
    source, target = Source(row("1", "new", 5), row("1", "old", 0)), Target()
    sync(source, target, State(":memory:"), CONFIG, True)
    assert target.got["1"] == {"label": "new"}


def test_unsafe_column_name_is_refused():
    with pytest.raises(ValueError):
        SyncObject("x", "2-1", "t", "id", "k", "u", {"a": "b; DROP TABLE t"})


def test_demo():
    runs, hubspot = demo.run(load("sync.toml"))
    assert runs[0]["companies"].rejected == 1 and runs[0]["companies"].sent == 999
    assert all(r.sent == 0 for r in runs[1].values())
    assert runs[2]["companies"].sent == 1 and runs[2]["subscriptions"].sent == 1
    assert len(hubspot.records) == 2000


def test_request_shape_and_partial_failure():
    log, replies = [], [(200, {"results": []}), (207, {"errors": [{"message": "bad"}]})]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            log.append((self.path, json.loads(body)))
            status, payload = replies.pop(0)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = HubSpot("t", f"http://127.0.0.1:{server.server_port}")
    client.upsert("2-1", "ext_id", [("7", {"label": "a"})])
    with pytest.raises(ApiError):
        client.upsert("2-1", "ext_id", [("7", {"label": "a"})])
    server.shutdown()
    server.server_close()
    assert log[0][0] == "/crm/objects/2026-09/2-1/batch/upsert"
    assert log[0][1]["inputs"][0] == {
        "idProperty": "ext_id",
        "id": "7",
        "properties": {"label": "a", "ext_id": "7"},
    }
