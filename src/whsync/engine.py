from dataclasses import dataclass
from datetime import timedelta

from .config import Config, SyncObject
from .convert import fingerprint, to_hubspot
from .http import ApiError
from .sources import as_time

BATCH = 100
RECORD_PROBLEMS = {207, 400, 409}  # the data is at fault, not the connection or the login


@dataclass
class Result:
    read: int = 0
    unchanged: int = 0
    sent: int = 0
    rejected: int = 0


def sync(source, target, state, config: Config, commit: bool) -> dict[str, Result]:
    overlap = timedelta(minutes=config.overlap_minutes)
    return {o.name: sync_object(source, target, state, o, overlap, commit) for o in config.objects}


def sync_object(source, target, state, obj: SyncObject, overlap, commit: bool) -> Result:
    cursor = state.cursor(obj.name)
    rows = source.changed_since(obj, cursor - overlap if cursor else None)
    seen = state.fingerprints(obj.name)
    result = Result(read=len(rows))

    # Rejected records get another try each run. A newer row for the same key replaces them.
    pending = {key: props for key, (props, _) in state.rejected(obj.name).items()}
    for row in rows:
        key = to_hubspot(row[obj.key_column])
        if not key:
            raise ValueError(f"{obj.name}: a row has no {obj.key_column}")
        props = {prop: to_hubspot(row[column]) for prop, column in obj.fields.items()}
        if seen.get(key) == fingerprint(props):
            result.unchanged += 1
            if pending.pop(key, None) is not None and commit:
                # The warehouse went back to what HubSpot already has. Forget the bad version.
                state.save_sent(obj.name, {key: seen[key]})
        else:
            pending[key] = props

    if not commit:
        result.sent = len(pending)
        return result

    records = list(pending.items())
    for start in range(0, len(records), BATCH):
        send(target, state, obj, records[start : start + BATCH], result)
    # Saved last: if the run dies halfway, the next one reads the same rows again.
    if rows:
        state.save_cursor(obj.name, as_time(rows[-1][obj.updated_column]))
    return result


def send(target, state, obj: SyncObject, records, result: Result) -> None:
    """Send a batch. If a record is bad, halve the batch until only that one is left out."""
    try:
        target.upsert(obj.hubspot_type, obj.key_property, records)
    except ApiError as err:
        if err.status not in RECORD_PROBLEMS:
            raise
        if len(records) == 1:
            key, props = records[0]
            state.save_rejected(obj.name, key, props, str(err))
            result.rejected += 1
            return
        middle = len(records) // 2
        send(target, state, obj, records[:middle], result)
        send(target, state, obj, records[middle:], result)
        return
    state.save_sent(obj.name, {key: fingerprint(props) for key, props in records})
    result.sent += len(records)
