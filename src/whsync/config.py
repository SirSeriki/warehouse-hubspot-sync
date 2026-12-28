import re
import tomllib
from dataclasses import dataclass

IDENTIFIER = re.compile(r"[A-Za-z_][\w.\-]*")


@dataclass(frozen=True)
class SyncObject:
    name: str
    hubspot_type: str
    table: str
    key_column: str
    key_property: str
    updated_column: str
    fields: dict[str, str]  # HubSpot property -> warehouse column

    def __post_init__(self):
        # Table and column names can't be sent as query parameters, so they are checked here.
        for value in (self.table, self.key_column, self.updated_column, *self.fields.values()):
            if not IDENTIFIER.fullmatch(value):
                raise ValueError(f"{self.name}: {value!r} is not a valid table or column name")
        if self.key_property in self.fields:
            raise ValueError(f"{self.name}: {self.key_property} is the key, so don't map it twice")

    @property
    def columns(self) -> list[str]:
        return list(dict.fromkeys([self.key_column, self.updated_column, *self.fields.values()]))


@dataclass(frozen=True)
class Config:
    overlap_minutes: int
    objects: list[SyncObject]


def load(path: str) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    return Config(raw["overlap_minutes"], [SyncObject(**o) for o in raw["objects"]])
