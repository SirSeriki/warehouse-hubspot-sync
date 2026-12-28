from .http import ApiError, request

VERSION = "2026-09"


class HubSpot:
    def __init__(self, token: str, base: str = "https://api.hubapi.com"):
        self.base = base
        self.headers = {"Authorization": f"Bearer {token}"}

    def upsert(self, hubspot_type: str, key_property: str, records: list[tuple[str, dict]]):
        """Create or update up to 100 records, matched on a unique property."""
        inputs = [
            {"idProperty": key_property, "id": key, "properties": {**props, key_property: key}}
            for key, props in records
        ]
        path = f"/crm/objects/{VERSION}/{hubspot_type}/batch/upsert"
        result = request("POST", self.base + path, self.headers, {"inputs": inputs})
        # A partly failed batch is HTTP 207, with the errors in the body.
        if result.get("errors"):
            raise ApiError(207, str(result["errors"]))
